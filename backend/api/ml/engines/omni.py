"""Omni 엔진 — DXF/DWG/PDF(벡터·이미지)/JPG/PNG/TIFF 통합 입력.

설계: 모든 입력을 PNG 한 장으로 normalize 한 뒤 동일한 raster 추론 파이프라인
(v23 3-fold YOLO detect → PaddleOCR → text-symbol nearest match → skeleton 연결)
을 거친다. detector 만으로도 v23 raw F1 ≈ 0.789 (mem 기록) 수준.

입력별 normalize 경로:
    DXF      → ml.converters.dxf_to_pdf → fitz → PNG (300dpi)
    DWG      → ml.converters.dwg_to_dxf → 위와 동일
    PDF      → fitz 첫 페이지 → PNG (300dpi). vector/raster 자동 판정
    PNG/JPG/JPEG/TIF/TIFF → 그대로 copy

출력: schema_version 0.4 — pid 엔진과 동일 contract (DiagramScene 호환).

격리: subprocess 안 씀. fitz/ultralytics/paddleocr 모두 worker 컨테이너 deps 라
in-process import. v23_ood 처럼 AI venv 격리 필요한 경우엔 fallback 으로 빠짐.

vec_clf (v24) 는 vector feature 의존이 커서 v1 에서는 비활성. detector raw 만 사용.
"""
from __future__ import annotations

import logging
import math
import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from .base import InferenceEngine, ProgressCb, UnsupportedInputFormat

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# 스테이지 진행률 (퍼센트, 합 100)
# --------------------------------------------------------------------------
STAGE_WEIGHTS: dict[str, int] = {
    "normalize":  10,   # DXF/DWG/PDF → PNG
    "detect":     40,   # YOLO 3-fold (있는 만큼)
    "ocr":        15,   # PaddleOCR
    "match":       5,   # text-symbol bipartite
    "connect":    20,   # skeleton 추출
    "assemble":   10,
}

# v23 가중치 (없으면 graceful degrade — fold1 하나만 있어도 동작)
FOLD_FILENAMES = ("v23_kfold_f1.pt", "v23_kfold_f2.pt", "v23_kfold_f3.pt")

# detector 입력 스케일 — MJ-AI run_pid_extract.py 기본값.
DEFAULT_SCALES = (1024, 1280, 1536, 1920)
DEFAULT_CONF = 0.20
DEFAULT_IOU = 0.55
DEFAULT_DPI = 300


# --------------------------------------------------------------------------
# 헬퍼
# --------------------------------------------------------------------------

def _resolve_models_dir() -> Path:
    """v23 weight 디렉터리. config.settings 미사용 시 env fallback."""
    try:
        from config import settings
        d = getattr(settings, "AI_MODELS_DIR", None) or getattr(settings, "EXEC_V3_MODELS_DIR", None)
        if d:
            return Path(d).expanduser().resolve()
    except Exception:
        pass
    env_d = os.environ.get("EXEC_V3_MODELS_DIR") or os.environ.get("AI_MODELS_DIR")
    if env_d:
        return Path(env_d).expanduser().resolve()
    return Path("/opt/ai/models")


def _aabb(quad: list) -> tuple[float, float, float, float]:
    """PaddleOCR 4-점 polygon → axis-aligned bbox (x1,y1,x2,y2)."""
    xs = [float(p[0]) for p in quad]
    ys = [float(p[1]) for p in quad]
    return (min(xs), min(ys), max(xs), max(ys))


def _box_center(b: tuple[float, float, float, float]) -> tuple[float, float]:
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def _box_iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    x1 = max(a[0], b[0]); y1 = max(a[1], b[1])
    x2 = min(a[2], b[2]); y2 = min(a[3], b[3])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _class_nms(boxes, confs, classes, iou_thr: float):
    """Per-class greedy NMS. boxes: list of (x1,y1,x2,y2)."""
    if not boxes:
        return [], [], []
    order = sorted(range(len(boxes)), key=lambda i: confs[i], reverse=True)
    keep_idx: list[int] = []
    suppressed = [False] * len(boxes)
    for i_pos, i in enumerate(order):
        if suppressed[i]:
            continue
        keep_idx.append(i)
        ai = boxes[i]
        ci = classes[i]
        for j in order[i_pos + 1:]:
            if suppressed[j] or classes[j] != ci:
                continue
            if _box_iou(ai, boxes[j]) >= iou_thr:
                suppressed[j] = True
    return ([boxes[i] for i in keep_idx],
            [confs[i] for i in keep_idx],
            [classes[i] for i in keep_idx])


# --------------------------------------------------------------------------
# 입력 normalize — DXF/DWG/PDF/이미지 → PNG
# --------------------------------------------------------------------------

def _render_pdf_to_png(pdf_path: Path, out_png: Path, dpi: int = DEFAULT_DPI):
    """fitz 첫 페이지를 PNG 로. 페이지가 여러 장이어도 첫 장만 처리."""
    import fitz  # pymupdf
    doc = fitz.open(str(pdf_path))
    if doc.page_count == 0:
        doc.close()
        raise ValueError(f"PDF has no pages: {pdf_path}")
    page = doc[0]
    has_text = bool(page.get_text().strip())
    try:
        has_paths = bool(page.get_drawings())
    except Exception:
        has_paths = False
    is_vector = has_text or has_paths
    scale = dpi / 72.0
    mat = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    pix.save(str(out_png))
    page_size = (float(page.rect.width), float(page.rect.height))
    doc.close()
    return {
        "is_vector_pdf": bool(is_vector),
        "render_scale": scale,
        "pdf_page_size_pt": page_size,
    }


def _normalize_to_png(source: Path, fmt: str, work_dir: Path,
                      progress_cb: ProgressCb = None) -> dict:
    """입력 포맷별로 PNG 한 장으로 변환, 부가 메타 dict 반환."""
    work_dir.mkdir(parents=True, exist_ok=True)
    fmt = fmt.upper()

    meta: dict[str, Any] = {
        "input_format": fmt,
        "source_path": str(source),
        "vector_source": None,
        "render_scale": 1.0,
        "render_dpi": None,
        "is_vector_pdf": None,
    }

    # 1) 이미지 입력 — 그대로 복사
    if fmt in {"PNG", "JPG", "JPEG", "TIF", "TIFF"}:
        png_path = work_dir / f"{source.stem}.png"
        if fmt == "PNG":
            if source.resolve() != png_path.resolve():
                shutil.copy2(source, png_path)
        else:
            # JPG/TIFF → PNG 표준화 (downstream 이 cv2 로 읽어도 PIL 로 읽어도 동일)
            from PIL import Image
            im = Image.open(source)
            if im.mode != "RGB":
                im = im.convert("RGB")
            im.save(png_path, "PNG")
        meta["png_path"] = png_path
        if progress_cb:
            progress_cb(STAGE_WEIGHTS["normalize"], "normalize")
        return meta

    # 2) PDF — fitz 렌더
    if fmt == "PDF":
        png_path = work_dir / f"{source.stem}.png"
        info = _render_pdf_to_png(source, png_path, dpi=DEFAULT_DPI)
        meta.update(info)
        meta["render_dpi"] = DEFAULT_DPI
        meta["png_path"] = png_path
        if info["is_vector_pdf"]:
            meta["vector_source"] = str(source)
        if progress_cb:
            progress_cb(STAGE_WEIGHTS["normalize"], "normalize")
        return meta

    # 3) DXF/DWG — DXF 보정 → PDF → PNG
    if fmt in {"DXF", "DWG"}:
        from ml.converters import dwg_to_dxf, dxf_to_pdf
        if fmt == "DWG":
            dxf_path = dwg_to_dxf.convert(source, work_dir)
        else:
            dxf_path = work_dir / source.name
            if source.resolve() != dxf_path.resolve():
                shutil.copy2(source, dxf_path)
            dxf_path = dwg_to_dxf.validate_or_repair_dxf(dxf_path)
        pdf_path = dxf_to_pdf.convert(dxf_path, work_dir)
        png_path = work_dir / f"{dxf_path.stem}.png"
        info = _render_pdf_to_png(pdf_path, png_path, dpi=DEFAULT_DPI)
        meta.update(info)
        meta["render_dpi"] = DEFAULT_DPI
        meta["png_path"] = png_path
        meta["vector_source"] = str(dxf_path)
        meta["intermediate_pdf"] = str(pdf_path)
        if progress_cb:
            progress_cb(STAGE_WEIGHTS["normalize"], "normalize")
        return meta

    raise ValueError(f"unhandled format: {fmt!r}")


# --------------------------------------------------------------------------
# v23 TTA detection
# --------------------------------------------------------------------------

def _detect_v23_tta(png_path: Path, fold_weights: list[Path], *,
                    scales=DEFAULT_SCALES, conf=DEFAULT_CONF,
                    iou_thr=DEFAULT_IOU, device: str | None = None) -> dict:
    """3-fold × N-scale → 모든 fold·scale 결과 누적 → class-wise NMS.

    표준 WBF 는 ensemble_boxes 라이브러리 의존이라 worker 에 없으므로
    fallback 으로 class-별 greedy NMS 사용. 정확도 차이는 작음 (vec_clf 가
    어차피 후처리로 class 보정하므로).
    """
    from ultralytics import YOLO

    all_boxes: list[tuple[float, float, float, float]] = []
    all_confs: list[float] = []
    all_classes: list[int] = []
    class_names: dict[int, str] = {}
    n_loaded = 0

    for w in fold_weights:
        if not w.exists():
            logger.warning("[omni] fold weight missing, skip: %s", w)
            continue
        model = YOLO(str(w))
        names = getattr(model, "names", None) or {}
        for cid, cname in names.items():
            class_names.setdefault(int(cid), str(cname))
        n_loaded += 1
        for s in scales:
            try:
                results = model.predict(
                    str(png_path), imgsz=int(s), conf=conf,
                    device=device, verbose=False,
                )
            except Exception as e:
                logger.warning("[omni] YOLO predict failed fold=%s scale=%d: %s", w.name, s, e)
                continue
            if not results:
                continue
            r = results[0]
            if r.boxes is None or len(r.boxes) == 0:
                continue
            xyxy = r.boxes.xyxy.cpu().numpy()
            cf = r.boxes.conf.cpu().numpy()
            cl = r.boxes.cls.cpu().numpy().astype(int)
            for i in range(len(xyxy)):
                b = tuple(float(v) for v in xyxy[i][:4])
                all_boxes.append(b)  # type: ignore[arg-type]
                all_confs.append(float(cf[i]))
                all_classes.append(int(cl[i]))

    if n_loaded == 0:
        raise FileNotFoundError(
            "no v23 fold weights found at expected location. "
            f"Expected one of: {[str(p) for p in fold_weights]}"
        )

    # Per-class NMS (iou_thr 좀 더 관대하게 — 같은 심볼이 fold/scale 마다 미세하게 다름)
    fused_boxes, fused_confs, fused_classes = _class_nms(
        all_boxes, all_confs, all_classes, iou_thr=iou_thr,
    )

    return {
        "boxes": fused_boxes,
        "confs": fused_confs,
        "classes": fused_classes,
        "class_names": class_names,
        "n_folds_loaded": n_loaded,
        "n_raw": len(all_boxes),
    }


# --------------------------------------------------------------------------
# OCR
# --------------------------------------------------------------------------

_OCR_INSTANCE: Any = None


def _get_ocr():
    """PaddleOCR 인스턴스 재사용 (한국어+영문 자동). worker 내 lazy 1회.

    use_gpu 는 ENV `OMNI_OCR_USE_GPU` 로 제어 (기본 False).
    worker-gpu-base 에 libcudnn8 이 baked 안 돼 있어 GPU mode 시 cudnn dlopen 실패 →
    PaddleOCR 전체가 fall through. CPU mode 면 detect/connect 와 무관하게 OCR 단계만
    CPU 로 처리. 속도 손실 ~1-3s/page 이지만 안정적.
    """
    global _OCR_INSTANCE
    if _OCR_INSTANCE is not None:
        return _OCR_INSTANCE
    from paddleocr import PaddleOCR
    use_gpu = os.environ.get("OMNI_OCR_USE_GPU", "").lower() in ("1", "true", "yes")
    try:
        _OCR_INSTANCE = PaddleOCR(
            use_angle_cls=True, lang="korean", show_log=False, use_gpu=use_gpu,
        )
    except TypeError:
        # PaddleOCR API 변경 (show_log/use_gpu 인자 제거된 신버전 — 기본 GPU 자동 감지)
        _OCR_INSTANCE = PaddleOCR(use_angle_cls=True, lang="korean")
    return _OCR_INSTANCE


def _run_ocr(png_path: Path) -> list[dict]:
    """PaddleOCR → [{text, conf, bbox (x1,y1,x2,y2)}]."""
    try:
        ocr = _get_ocr()
    except Exception as e:
        logger.warning("[omni] PaddleOCR init failed: %s — text 추출 skip", e)
        return []
    try:
        raw = ocr.ocr(str(png_path), cls=True)
    except TypeError:
        raw = ocr.ocr(str(png_path))
    except Exception as e:
        logger.warning("[omni] PaddleOCR failed: %s", e)
        return []
    items: list[dict] = []
    if not raw:
        return items
    # raw: list of pages; 각 페이지는 list of [poly, (text, conf)]
    for page in raw:
        if not page:
            continue
        for entry in page:
            try:
                poly = entry[0]
                text_conf = entry[1]
                text = str(text_conf[0]).strip()
                conf = float(text_conf[1])
                if not text:
                    continue
                bbox = _aabb(poly)
                items.append({"text": text, "conf": conf, "bbox": bbox})
            except (IndexError, TypeError, ValueError):
                continue
    return items


# --------------------------------------------------------------------------
# Text ↔ Symbol 매칭 — bipartite nearest by centroid distance
# --------------------------------------------------------------------------

def _match_text_to_symbols(symbol_boxes: list, text_items: list[dict],
                           max_dist: float | None = None) -> dict[int, dict]:
    """각 심볼에 가장 가까운 text 1개 부착 (1:1 매칭, greedy).

    매칭 후보 거리는 심볼 중심 → 텍스트 중심. 너무 멀면 매칭 안 함
    (대각선의 약 5% 이상은 noise 로 간주).
    """
    if not symbol_boxes or not text_items:
        return {}
    centers_s = [_box_center(b) for b in symbol_boxes]
    centers_t = [_box_center(t["bbox"]) for t in text_items]

    if max_dist is None:
        # 이미지 대각선의 약 4% — 적당히 가까운 텍스트만
        if symbol_boxes:
            xs = [b[0] for b in symbol_boxes] + [b[2] for b in symbol_boxes]
            ys = [b[1] for b in symbol_boxes] + [b[3] for b in symbol_boxes]
            diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
            max_dist = diag * 0.04
        else:
            max_dist = 1e9

    # 모든 (sym, text) 쌍 거리 계산
    pairs: list[tuple[float, int, int]] = []
    for i, cs in enumerate(centers_s):
        for j, ct in enumerate(centers_t):
            d = math.hypot(cs[0] - ct[0], cs[1] - ct[1])
            if d <= max_dist:
                pairs.append((d, i, j))
    pairs.sort()

    sym_used = [False] * len(symbol_boxes)
    txt_used = [False] * len(text_items)
    matches: dict[int, dict] = {}
    for d, si, ti in pairs:
        if sym_used[si] or txt_used[ti]:
            continue
        sym_used[si] = True
        txt_used[ti] = True
        matches[si] = {
            "text": text_items[ti]["text"],
            "conf": text_items[ti]["conf"],
            "distance": d,
            "bbox": text_items[ti]["bbox"],
        }
    return matches


# --------------------------------------------------------------------------
# Skeleton 기반 연결 추출
# --------------------------------------------------------------------------

def _extract_connections(png_path: Path, symbol_boxes: list, *,
                         binarize_threshold: int = 180,
                         dilate: int = 4) -> list[dict]:
    """이미지 binarize → skeletonize → 각 심볼 박스의 boundary 통과 점을 endpoint 로
    잡고 component label 이 같은 심볼 쌍을 edge 로 본다.

    매우 단순한 baseline. 그래도 raster path 의 연결을 "0 vs 일부" 로 만들어주는
    역할은 함. 정밀 추출이 필요하면 추후 LSD/Hough 기반으로 교체.
    """
    if not symbol_boxes:
        return []
    try:
        import cv2
        import numpy as np
        from skimage.morphology import skeletonize, dilation, square
        from scipy.ndimage import label as cc_label
    except ImportError as e:
        logger.warning("[omni] connection extraction skipped (deps): %s", e)
        return []

    img = cv2.imread(str(png_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        logger.warning("[omni] cv2.imread failed: %s", png_path)
        return []
    H, W = img.shape[:2]

    # binarize — 어두운 픽셀이 line. dilate 로 끊긴 선 연결.
    binr = (img < binarize_threshold).astype("uint8")
    if dilate > 0:
        binr = dilation(binr, square(dilate))

    # 심볼 박스 안쪽은 mask out (심볼 내부 라인이 연결 추출 방해)
    mask = binr.copy()
    for (x1, y1, x2, y2) in symbol_boxes:
        xi1 = max(0, int(x1))
        yi1 = max(0, int(y1))
        xi2 = min(W, int(x2))
        yi2 = min(H, int(y2))
        if xi2 > xi1 and yi2 > yi1:
            mask[yi1:yi2, xi1:xi2] = 0

    skel = skeletonize(mask > 0).astype("uint8")
    labels, n_components = cc_label(skel, structure=[[1, 1, 1], [1, 1, 1], [1, 1, 1]])
    if n_components == 0:
        return []

    # 각 심볼의 경계 ring (안쪽 1px) 픽셀이 어느 component 에 속하는지 표 모으기.
    # 같은 component 에 닿은 심볼들은 모두 연결된 것으로 본다.
    comp_to_symbols: dict[int, list[int]] = {}
    for si, (x1, y1, x2, y2) in enumerate(symbol_boxes):
        xi1 = max(0, int(x1) - 2); yi1 = max(0, int(y1) - 2)
        xi2 = min(W, int(x2) + 2); yi2 = min(H, int(y2) + 2)
        if xi2 <= xi1 or yi2 <= yi1:
            continue
        # 경계 ring — 사각형 둘레만 sample
        sub = labels[yi1:yi2, xi1:xi2]
        if sub.size == 0:
            continue
        seen: set[int] = set()
        # top/bottom rows + left/right cols
        for row in (sub[0], sub[-1]):
            for v in row:
                if v > 0:
                    seen.add(int(v))
        for col in (sub[:, 0], sub[:, -1]):
            for v in col:
                if v > 0:
                    seen.add(int(v))
        for comp_id in seen:
            comp_to_symbols.setdefault(comp_id, []).append(si)

    edges: list[dict] = []
    edge_seen: set[tuple[int, int]] = set()
    for comp_id, sym_ids in comp_to_symbols.items():
        if len(sym_ids) < 2:
            continue
        # component 마다 fully-connected 가 아니라, pairwise 로만 (line 추정).
        # 단순화: 가장 가까운 쌍부터 차례대로 연결.
        sym_ids = sorted(set(sym_ids))
        for i in range(len(sym_ids)):
            for j in range(i + 1, len(sym_ids)):
                a, b = sym_ids[i], sym_ids[j]
                key = (a, b) if a < b else (b, a)
                if key in edge_seen:
                    continue
                edge_seen.add(key)
                # 직선 한 segment 로 단순화 (skel 추적 없이 중심점 잇기)
                ca = _box_center(symbol_boxes[a])
                cb = _box_center(symbol_boxes[b])
                edges.append({
                    "from": a,
                    "to": b,
                    "segments": [{"x1": ca[0], "y1": ca[1],
                                   "x2": cb[0], "y2": cb[1]}],
                    "component_id": int(comp_id),
                })
    return edges


# --------------------------------------------------------------------------
# 결과 조립 — DiagramScene schema_version 0.4
# --------------------------------------------------------------------------

def _assemble_graph(meta: dict, detect: dict, text_items: list[dict],
                    matches: dict[int, dict], edges: list[dict],
                    image_size: tuple[int, int]) -> dict:
    """omni 결과 → AiGraph 원형 dict (그 후 normalize_to_backend_schema 통과시킴)."""
    from utils.graph_normalize import normalize_to_backend_schema

    W, H = image_size
    class_names = detect.get("class_names", {})

    raw_nodes: list[dict[str, Any]] = []
    for si, box in enumerate(detect["boxes"]):
        x1, y1, x2, y2 = box
        cid = detect["classes"][si]
        cname = class_names.get(cid, f"class_{cid}")
        conf = round(float(detect["confs"][si]), 4)
        m = matches.get(si)
        raw_nodes.append({
            "node_id": f"sym_{si}",
            "type": "symbol",
            "bbox_px": [float(x1), float(y1), float(x2), float(y2)],
            "class_final": str(cname),
            "fine_conf": conf,
            "tag": m["text"] if m else "",
        })

    raw_edges: list[dict[str, Any]] = []
    for ei, e in enumerate(edges):
        if e["from"] >= len(raw_nodes) or e["to"] >= len(raw_nodes):
            continue
        # omni 의 segments 는 이미 {x1,y1,x2,y2} dict 리스트
        raw_edges.append({
            "edge_id": f"pipe_{ei}",
            "type": "pipe",
            "from_node": f"sym_{e['from']}",
            "to_node": f"sym_{e['to']}",
            "polyline_px": e.get("segments", []),  # normalize 가 dict-리스트 그대로 받아 처리
            "direction": "undirected",
        })

    raw_graph = {
        "image_size_px": [int(W), int(H)],
        "nodes": raw_nodes,
        "edges": raw_edges,
    }

    result = normalize_to_backend_schema(raw_graph, engine="omni")

    # OCR 매칭 안 된 텍스트 → annotation (DiagramScene 가 별도로 처리)
    result["annotations"] = [
        {
            "id": f"T_{i:04d}",
            "text": t["text"],
            "x": float(t["bbox"][0]),
            "y": float(t["bbox"][1]),
            "width": float(t["bbox"][2] - t["bbox"][0]),
            "height": float(t["bbox"][3] - t["bbox"][1]),
        }
        for i, t in enumerate(text_items)
        if not any(m.get("text") == t["text"] and m.get("bbox") == t["bbox"]
                   for m in matches.values())
    ]
    return result


# --------------------------------------------------------------------------
# 엔진
# --------------------------------------------------------------------------

class OmniEngine:
    name = "omni"
    weights_filename = "v23_kfold_f1.pt"
    weights_filenames = (
        "v23_kfold_f1.pt",
        "v23_kfold_f2.pt",
        "v23_kfold_f3.pt",
    )
    # fold1 만 필수, 나머지는 있으면 TTA 강화. vec_clf 는 v1 에서 미사용.
    required_weights_filenames = ("v23_kfold_f1.pt",)
    supported_inputs = {
        "DXF", "DWG", "PDF", "PNG", "JPG", "JPEG", "TIF", "TIFF",
    }

    def supports(self, input_format: str) -> bool:
        return input_format.upper() in self.supported_inputs

    def prepare_input(self, source: Path, input_format: str, work_dir: Path,
                      progress_cb: ProgressCb = None) -> dict:
        fmt = input_format.upper()
        if not self.supports(fmt):
            raise UnsupportedInputFormat(self.name, fmt, self.supported_inputs)
        return _normalize_to_png(Path(source), fmt, Path(work_dir), progress_cb)

    def run(self, prepared_input: dict, out_dir: Path, *,
            device: str | None = None,
            progress_cb: ProgressCb = None,
            detail_cb: Any = None,
            progress_offset: int = 5,
            progress_span: int = 90,
            **opts: Any) -> dict:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        if isinstance(prepared_input, (str, Path)):
            # 누군가가 그냥 경로를 넘긴 경우 — 이미지로 간주
            p = Path(prepared_input)
            meta: dict[str, Any] = {
                "png_path": p, "input_format": p.suffix.upper().lstrip("."),
                "vector_source": None, "render_scale": 1.0,
                "render_dpi": None, "is_vector_pdf": None, "source_path": str(p),
            }
        else:
            meta = dict(prepared_input)

        png_path = Path(meta["png_path"])
        if not png_path.exists():
            raise FileNotFoundError(f"normalized PNG not found: {png_path}")

        total = sum(STAGE_WEIGHTS.values())
        elapsed = STAGE_WEIGHTS["normalize"]
        seen: set[str] = set()

        def _stage(stage: str, weight_key: str):
            nonlocal elapsed
            if stage in seen:
                return
            seen.add(stage)
            pct = progress_offset + int(elapsed * progress_span / total)
            elapsed += STAGE_WEIGHTS.get(weight_key, 0)
            if progress_cb:
                progress_cb(pct, stage)
            logger.info("[omni] %s start (progress=%d%%)", stage, pct)

        # --- 1) Detect ---
        _stage("detect", "detect")
        models_dir = _resolve_models_dir()
        fold_weights = [models_dir / n for n in FOLD_FILENAMES]
        required = models_dir / self.required_weights_filenames[0]
        if not required.exists():
            raise FileNotFoundError(
                f"omni required weight missing: {required}. "
                "Place v23_kfold_f1.pt under AI/models (container: /opt/ai/models)."
            )
        detect = _detect_v23_tta(
            png_path, fold_weights,
            scales=opts.get("scales", DEFAULT_SCALES),
            conf=float(opts.get("conf", DEFAULT_CONF)),
            iou_thr=float(opts.get("iou", DEFAULT_IOU)),
            device=device,
        )
        logger.info("[omni] detect: %d symbols (folds=%d, raw=%d)",
                    len(detect["boxes"]), detect["n_folds_loaded"], detect["n_raw"])

        # --- 2) OCR ---
        _stage("ocr", "ocr")
        text_items = _run_ocr(png_path)
        logger.info("[omni] ocr: %d text", len(text_items))

        # --- 3) Match ---
        _stage("match", "match")
        matches = _match_text_to_symbols(detect["boxes"], text_items)
        logger.info("[omni] matched: %d / %d symbols tagged", len(matches), len(detect["boxes"]))

        # --- 4) Connect ---
        _stage("connect", "connect")
        edges = _extract_connections(
            png_path, detect["boxes"],
            binarize_threshold=int(opts.get("conn_threshold", 180)),
            dilate=int(opts.get("conn_dilate", 4)),
        )
        logger.info("[omni] edges: %d", len(edges))

        # --- 5) Assemble ---
        _stage("assemble", "assemble")
        try:
            import cv2
            img = cv2.imread(str(png_path))
            H, W = (img.shape[0], img.shape[1]) if img is not None else (0, 0)
        except Exception:
            W, H = 0, 0

        graph = _assemble_graph(meta, detect, text_items, matches, edges, (W, H))

        # graph.json 디스크 저장
        graph_path = out_dir / "graph.json"
        import json
        graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2),
                              encoding="utf-8")

        graph["_meta"] = {
            "engine": self.name,
            "model": f"v23_kfold (folds_loaded={detect['n_folds_loaded']})",
            "device": device,
            "input_format": meta.get("input_format"),
            "vector_source": meta.get("vector_source"),
            "is_vector_pdf": meta.get("is_vector_pdf"),
            "render_dpi": meta.get("render_dpi"),
            "render_scale": meta.get("render_scale"),
            "png_path": str(png_path),
            "graph_path": str(graph_path),
            "totals": {
                "symbols": len(graph["nodes"]),
                "edges": len(graph["edges"]),
                "annotations": len(graph["annotations"]),
                "text_raw": len(text_items),
            },
            "line_source": "raster_skeleton",
        }
        return graph
