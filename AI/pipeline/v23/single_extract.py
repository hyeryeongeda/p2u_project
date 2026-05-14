#!/usr/bin/env python
"""single_extract — v23 end-to-end pipeline 의 함수 모음.

⚠ 본 모듈은 함수 정의 컨테이너 (legacy 형태 보존). 운영 entry 는 m1~m7 모듈 +
  m7_orchestrator.run_pipeline() 이 호출. main() 은 보존되어 있지만 직접 실행 X.

원본: ~/MJ-AI/run_pid_extract.py — end-to-end P&ID extraction (symbols + connections + text).

함수 매핑 (m_X 모듈이 wrap 호출):
  m1_render     → prepare_image, render_dxf, render_pdf
  m2_detect     → detect_symbols (+ wbf, _map_classes_from_fold0, _load_vec_clf 내부)
  m3_connection → extract_connections_dxf / extract_connections_skeleton
  m4_text       → assign_tags_dxf
  m5_viz        → draw_result

입력별 흐름:
  DXF  -> matplotlib/fitz 렌더링 -> v23 TTA 검출 -> vec clf -> DXF BFS 연결
  PDF  -> fitz 렌더링            -> v23 TTA 검출 -> skeleton 연결
  PNG  -> 직접 사용              -> v23 TTA 검출 -> skeleton 연결
         (--dxf 동반 시 vec clf + DXF BFS 연결로 업그레이드)
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import math
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

# 본 디렉토리 helper 모듈 import (이식 정리됨).
import os
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# weight 경로 — backend AI/models/ 에 평탄 배치 (EXEC_V3_MODELS_DIR override 가능).
_AI_ROOT = _HERE.parent.parent  # AI/
_MODELS_DIR = Path(os.environ.get("EXEC_V3_MODELS_DIR", str(_AI_ROOT / "models")))
FOLD_WEIGHTS = [
    _MODELS_DIR / "v23_kfold_f1.pt",
    _MODELS_DIR / "v23_kfold_f2.pt",
    _MODELS_DIR / "v23_kfold_f3.pt",
]
VEC_CLF_WEIGHTS = _MODELS_DIR / "vec_clf_phase3.pt"  # feature_dim=11

EXCLUDE_BLOCKS = {"Template_A1", "WM_A1"}
SNAP_TOL = 1.5
TAG_PATTERN = re.compile(r"^([A-Z]{1,4})-?(\d{1,4})([A-Z]?)$")


# ==============================================================================
# STEP 1 -- 이미지 준비
# ==============================================================================

def render_dxf(dxf_path: Path, target_long: int = 2400):
    """DXF -> RGB numpy array + world_bbox (fx0, fy0, fx1, fy1)."""
    import ezdxf
    from ezdxf import bbox as dxf_bbox
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from ezdxf.addons.drawing.config import Configuration, BackgroundPolicy, ColorPolicy
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import fitz

    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    inserts = [e for e in msp
               if e.dxftype() == "INSERT"
               and e.dxf.name not in EXCLUDE_BLOCKS
               and not e.dxf.name.startswith("*")]
    ext = dxf_bbox.extents(inserts, fast=True)
    ix0, iy0 = ext.extmin.x, ext.extmin.y
    ix1, iy1 = ext.extmax.x, ext.extmax.y
    mx = (ix1 - ix0) * 0.05 + 5
    my = (iy1 - iy0) * 0.05 + 5
    fx0, fy0, fx1, fy1 = ix0 - mx, iy0 - my, ix1 + mx, iy1 + my

    world_w, world_h = fx1 - fx0, fy1 - fy0
    if world_w >= world_h:
        img_w = target_long
        img_h = int(target_long * world_h / world_w)
    else:
        img_h = target_long
        img_w = int(target_long * world_w / world_h)

    dpi = 150
    fig = plt.figure(figsize=(img_w / dpi, img_h / dpi), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    cfg = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.MONOCHROME_LIGHT_BG,
        lineweight_scaling=1.0,
        min_lineweight=0.25,
    )
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(
        msp, finalize=True
    )
    ax.set_xlim(fx0, fx1)
    ax.set_ylim(fy0, fy1)

    buf = io.BytesIO()
    fig.savefig(buf, format="pdf")
    plt.close(fig)
    buf.seek(0)
    pdoc = fitz.open(stream=buf.read(), filetype="pdf")
    page = pdoc[0]
    zoom = img_w / page.rect.width
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    pdoc.close()
    return arr, (fx0, fy0, fx1, fy1)


def render_pdf(pdf_path: Path, dpi: int = 300):
    """PDF -> RGB numpy array."""
    import fitz
    doc = fitz.open(str(pdf_path))
    page = doc[0]
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)
    if pix.n == 4:
        arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2RGB)
    doc.close()
    return arr


def prepare_image(input_path: Path, dxf_path: Path | None, out_dir: Path):
    """
    Returns:
        png_path   : 저장된 PNG 경로
        world_bbox : (fx0, fy0, fx1, fy1) or None
        img_hw     : (H, W)
    """
    suffix = input_path.suffix.lower()
    png_path = out_dir / "input_render.png"
    world_bbox = None

    if suffix == ".dxf":
        # DXF 직접 입력 → DXF 렌더
        print("[render] DXF -> PNG")
        arr, world_bbox = render_dxf(input_path)
        Image.fromarray(arr).save(png_path)
    elif dxf_path:
        # PDF/PNG + DXF 동반 → DXF 렌더 사용 (좌표계 일치 보장)
        # PDF 자체 렌더를 쓰면 pixel↔world 변환이 불일치하므로 DXF 렌더로 통일
        print(f"[render] {suffix.upper()} + DXF -> DXF 렌더 사용 (좌표계 일치)")
        arr, world_bbox = render_dxf(dxf_path)
        Image.fromarray(arr).save(png_path)
    elif suffix == ".pdf":
        # PDF만 있을 때 → fitz 렌더, skeleton 연결
        print("[render] PDF -> PNG (fitz 300 DPI, DXF 없음 → skeleton 모드)")
        arr = render_pdf(input_path)
        Image.fromarray(arr).save(png_path)
    elif suffix == ".png":
        # PNG만 있을 때 → 직접 사용, skeleton 연결
        import shutil
        print("[render] PNG 직접 사용 (DXF 없음 → skeleton 모드)")
        shutil.copy(input_path, png_path)
        arr = np.array(Image.open(png_path).convert("RGB"))
    else:
        raise ValueError(f"지원하지 않는 입력 형식: {suffix}  (dxf / pdf / png 만 가능)")

    H, W = arr.shape[:2]
    print(f"[render] 이미지 크기: {W}x{H},  world_bbox: {world_bbox}")
    return png_path, world_bbox, (H, W)


# ==============================================================================
# STEP 2 -- 심볼 검출 (v23 TTA 4-scale, 3-fold WBF)
# ==============================================================================

def iou_xyxy(a, b):
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[2], b[2])
    y2 = min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter == 0.0:
        return 0.0
    ua = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def wbf(detector_outputs, iou_thr=0.55):
    """Weighted Box Fusion across multiple detector outputs."""
    all_dets = []
    for di, dets in enumerate(detector_outputs):
        for bbox_xyxy, score in dets:
            all_dets.append({"bbox": list(bbox_xyxy), "score": float(score), "det": di})
    all_dets.sort(key=lambda d: -d["score"])

    fused = []
    for d in all_dets:
        merged = False
        for f in fused:
            if iou_xyxy(d["bbox"], f["bbox"]) >= iou_thr:
                w = d["score"] / (f["score_sum"] + d["score"])
                for k in range(4):
                    f["bbox"][k] = f["bbox"][k] * (1 - w) + d["bbox"][k] * w
                f["score_sum"] += d["score"]
                f["voters"].add(d["det"])
                merged = True
                break
        if not merged:
            fused.append({
                "bbox": list(d["bbox"]),
                "score_sum": d["score"],
                "voters": {d["det"]},
            })

    n = len(detector_outputs)
    return [{"bbox": f["bbox"], "score": f["score_sum"] / n,
             "n_voters": len(f["voters"])} for f in fused]


def _map_classes_from_fold0(png_path: Path, conf: float, fused: list, iou_thr: float):
    """fold0 imgsz=1280 단일 추론으로 각 fused bbox에 class 부여."""
    from ultralytics import YOLO
    w = FOLD_WEIGHTS[0]
    if not w.exists():
        return {}, "unknown"
    m = YOLO(str(w))
    results = m.predict(source=str(png_path), conf=conf, imgsz=1280,
                        verbose=False, save=False)
    raw = []
    for box in results[0].boxes:
        xyxy = box.xyxy[0].cpu().numpy().tolist()
        cls_id = int(box.cls[0].cpu().item())
        raw.append((xyxy, m.names[cls_id]))
    del m

    mapping = {}
    for fi, f in enumerate(fused):
        best_iou, best_cls = 0.0, "unknown"
        for xyxy, cls_name in raw:
            iou = iou_xyxy(xyxy, f["bbox"])
            if iou > best_iou:
                best_iou, best_cls = iou, cls_name
        if best_iou >= iou_thr * 0.5:
            mapping[fi] = best_cls
    return mapping


def _load_vec_clf(device: str):
    import torch
    from vec_clf import VectorClassifier  # 이식: train_vector_clf → vec_clf
    if not VEC_CLF_WEIGHTS.exists():
        print(f"[warn] vec clf weights 없음: {VEC_CLF_WEIGHTS}")
        return None, None, None
    ckpt = torch.load(str(VEC_CLF_WEIGHTS), map_location=device)
    classes_clf = ckpt["classes"]
    max_len = ckpt["max_len"]
    feat_dim = ckpt["feature_dim"]
    clf = VectorClassifier(len(classes_clf), max_len, feat_dim).to(device)
    clf.load_state_dict(ckpt["model_state"])
    clf.eval()
    print(f"[clf] vec classifier: {len(classes_clf)}클래스, max_len={max_len}")
    return clf, classes_clf, max_len


def detect_symbols(png_path: Path, dxf_path: Path | None, world_bbox,
                   img_hw, conf: float, device: str, require_voters: int,
                   scales=(1024, 1280, 1536, 1920), wbf_iou=0.55):
    """
    3-fold x 4-scale TTA -> WBF -> (optional) vec clf.
    Returns list of dicts: {id, bbox, cls, conf, det_cls}.
    """
    from ultralytics import YOLO

    # -- multi-fold multi-scale 추론 --
    all_preds = []
    n_loaded = 0
    for fold_idx, wpath in enumerate(FOLD_WEIGHTS):
        if not wpath.exists():
            print(f"  [skip] fold {fold_idx+1} weights 없음: {wpath}")
            continue
        model = YOLO(str(wpath))
        n_loaded += 1
        for imgsz in scales:
            results = model.predict(source=str(png_path), conf=conf,
                                    imgsz=imgsz, verbose=False, save=False)
            dets = []
            for box in results[0].boxes:
                xyxy = box.xyxy[0].cpu().numpy().tolist()
                s = float(box.conf[0].cpu().item())
                dets.append((xyxy, s))
            all_preds.append(dets)
        del model

    if not all_preds:
        raise RuntimeError("로드 가능한 fold 모델이 없습니다.")

    print(f"[detect] {n_loaded}개 fold x {len(scales)}scale = {len(all_preds)}개 추론 완료")

    fused = wbf(all_preds, iou_thr=wbf_iou)
    fused = [f for f in fused if f["n_voters"] >= require_voters]
    print(f"[detect] WBF 후 {len(fused)}개 bbox (voters>={require_voters})")

    # class 매핑
    best_cls_map = _map_classes_from_fold0(png_path, conf, fused, wbf_iou)

    # -- vec clf (DXF 있을 때) --
    clf, classes_clf, max_len_clf = None, None, None
    msp_ents = None
    render_info = None

    if dxf_path and dxf_path.exists():
        clf, classes_clf, max_len_clf = _load_vec_clf(device)

    if clf is not None:
        import ezdxf as _ezdxf
        try:
            doc_dxf = _ezdxf.readfile(str(dxf_path))
            msp_ents = list(doc_dxf.modelspace())
            if world_bbox:
                render_info = {
                    "world_bbox_xyxy": world_bbox,
                    "image_size_px": (img_hw[1], img_hw[0]),
                }
        except Exception as e:
            print(f"  [warn] DXF 로드 실패, vec clf 비활성화: {e}")
            clf = None

    import torch
    from primitives import tokenize  # 이식: build_vector_dataset → primitives
    from utils_v24_combined import pixel_bbox_to_world, extract_prims_in_world_bbox  # 이식

    preds = []
    clf_used = 0
    for i, f in enumerate(fused):
        det_cls = best_cls_map.get(i, "unknown")
        pred_cls = det_cls

        if clf is not None and msp_ents is not None and render_info is not None:
            try:
                wb = pixel_bbox_to_world(f["bbox"], render_info)
                prims = extract_prims_in_world_bbox(msp_ents, wb)
                if prims:
                    tok = tokenize(prims, wb, max_len_clf)
                    with torch.no_grad():
                        x = torch.from_numpy(tok[None]).to(device)
                        logit = clf(x)
                        pred_cls = classes_clf[int(logit.argmax(-1).item())]
                    clf_used += 1
            except Exception:
                pass

        preds.append({
            "id": i,
            "bbox": [round(v, 1) for v in f["bbox"]],
            "cls": pred_cls,
            "det_cls": det_cls,
            "conf": round(f["score"], 4),
            "n_voters": f["n_voters"],
        })

    mode_str = f"vec clf {clf_used}개" if clf is not None else "detector class만"
    print(f"[detect] 최종 {len(preds)}개 심볼 ({mode_str})")
    return preds


# ==============================================================================
# STEP 3 -- 연결관계 추출
# ==============================================================================

def _snap(p):
    return (round(p[0] / SNAP_TOL) * SNAP_TOL,
            round(p[1] / SNAP_TOL) * SNAP_TOL)


def _in_bbox(p, box, pad=3.0):
    return (box[0] - pad <= p[0] <= box[2] + pad and
            box[1] - pad <= p[1] <= box[3] + pad)


def extract_connections_dxf(dxf_path: Path, preds: list, world_bbox, img_hw,
                             max_hops: int = 50):
    """DXF BFS 연결 추출. pixel bbox -> world 좌표 변환 후 사용."""
    import ezdxf

    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    H, W = img_hw
    fx0, fy0, fx1, fy1 = world_bbox

    def px2world(px_bbox):
        x1, y1, x2, y2 = px_bbox
        wx1 = fx0 + (x1 / W) * (fx1 - fx0)
        wx2 = fx0 + (x2 / W) * (fx1 - fx0)
        wy1 = fy1 - (y2 / H) * (fy1 - fy0)
        wy2 = fy1 - (y1 / H) * (fy1 - fy0)
        return (min(wx1, wx2), min(wy1, wy2), max(wx1, wx2), max(wy1, wy2))

    symbols_w = []
    for p in preds:
        wb = px2world(p["bbox"])
        symbols_w.append({"id": p["id"], "cls": p["cls"],
                           "world_bbox": wb, "pixel_bbox": p["bbox"]})

    # LINE/LWPOLYLINE -> adjacency graph
    adj: dict = collections.defaultdict(set)
    for e in msp:
        if e.dxftype() == "LINE":
            segs = [((e.dxf.start.x, e.dxf.start.y),
                     (e.dxf.end.x, e.dxf.end.y))]
        elif e.dxftype() == "LWPOLYLINE":
            pts = list(e.get_points())
            segs = [((pts[i][0], pts[i][1]), (pts[i+1][0], pts[i+1][1]))
                    for i in range(len(pts) - 1)]
            if e.closed and len(pts) >= 2:
                segs.append(((pts[-1][0], pts[-1][1]),
                              (pts[0][0], pts[0][1])))
        else:
            continue
        for p0, p1 in segs:
            n0, n1 = _snap(p0), _snap(p1)
            if n0 != n1:
                adj[n0].add(n1)
                adj[n1].add(n0)

    sym_to_nodes = {
        s["id"]: {n for n in adj if _in_bbox(n, s["world_bbox"])}
        for s in symbols_w
    }

    edges = []
    for s0 in symbols_w:
        nodes0 = sym_to_nodes[s0["id"]]
        if not nodes0:
            continue
        seen = set(nodes0)
        frontier = list(nodes0)
        hops = 0
        reached: dict[int, int] = {}
        while frontier and hops < max_hops:
            nxt = []
            for n in frontier:
                for m in adj.get(n, ()):
                    target = next(
                        (s["id"] for s in symbols_w
                         if s["id"] != s0["id"] and m in sym_to_nodes[s["id"]]),
                        None,
                    )
                    if target is not None:
                        if target not in reached:
                            reached[target] = hops + 1
                        seen.add(m)
                        continue
                    if m not in seen:
                        seen.add(m)
                        nxt.append(m)
            frontier = nxt
            hops += 1
        for tid, plen in reached.items():
            if tid > s0["id"]:
                edges.append({"from": s0["id"], "to": tid,
                               "hops": plen, "method": "dxf_bfs"})

    print(f"[conn-dxf] {len(edges)}개 연결 (BFS, DXF)")
    return edges


def extract_connections_skeleton(png_path: Path, preds: list,
                                  threshold: int = 180, dilate_radius: int = 4):
    """skeleton 연결 추출 (PDF/PNG only). YOLO predicted bbox 사용."""
    from skimage.morphology import skeletonize
    from scipy import ndimage

    img = Image.open(png_path).convert("L")
    arr = np.asarray(img)
    H, W = arr.shape

    symbols = [{"id": p["id"], "cls": p["cls"],
                "bbox": tuple(int(v) for v in p["bbox"])} for p in preds]

    masked = arr.copy()
    for s in symbols:
        x1, y1, x2, y2 = s["bbox"]
        masked[max(0, y1):min(H, y2), max(0, x1):min(W, x2)] = 255

    binary = masked < threshold
    skel = skeletonize(binary)
    labeled, _ = ndimage.label(skel, structure=np.ones((3, 3), dtype=bool))

    sym_to_comps = []
    for s in symbols:
        x1, y1, x2, y2 = s["bbox"]
        x1d = max(0, x1 - dilate_radius)
        y1d = max(0, y1 - dilate_radius)
        x2d = min(W, x2 + dilate_radius)
        y2d = min(H, y2 + dilate_radius)
        comps = set(np.unique(labeled[y1d:y2d, x1d:x2d])) - {0}
        sym_to_comps.append(comps)

    comp_to_syms: dict[int, set[int]] = collections.defaultdict(set)
    for i, comps in enumerate(sym_to_comps):
        for c in comps:
            comp_to_syms[c].add(i)

    edges = []
    seen_pairs: set[tuple] = set()
    for c, idxs in comp_to_syms.items():
        if len(idxs) < 2:
            continue
        sorted_idxs = sorted(idxs)
        for a in range(len(sorted_idxs)):
            for b in range(a + 1, len(sorted_idxs)):
                ia = symbols[sorted_idxs[a]]["id"]
                ib = symbols[sorted_idxs[b]]["id"]
                pair = (min(ia, ib), max(ia, ib))
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    edges.append({"from": pair[0], "to": pair[1],
                                  "method": "skeleton"})

    print(f"[conn-skel] {len(edges)}개 연결 (skeleton, thr={threshold})")
    return edges


# ==============================================================================
# STEP 4 -- 텍스트 태그 할당 (DXF TEXT/MTEXT, pattern + nearest)
# ==============================================================================

def assign_tags_dxf(dxf_path: Path, preds: list, world_bbox, img_hw,
                    tag_radius: float = 30.0):
    """DXF TEXT/MTEXT에서 태그를 추출해 심볼에 할당."""
    import ezdxf

    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    H, W = img_hw
    fx0, fy0, fx1, fy1 = world_bbox

    def px2world_pt(px, py):
        wx = fx0 + (px / W) * (fx1 - fx0)
        wy = fy1 - (py / H) * (fy1 - fy0)
        return wx, wy

    sym_centers_w = []
    for p in preds:
        x1, y1, x2, y2 = p["bbox"]
        sym_centers_w.append(px2world_pt((x1 + x2) / 2, (y1 + y2) / 2))

    texts = []
    for e in msp:
        if e.dxftype() not in ("TEXT", "MTEXT"):
            continue
        try:
            txt = e.plain_text() if hasattr(e, "plain_text") else e.dxf.text
            if not txt:
                continue
            tx, ty = e.dxf.insert.x, e.dxf.insert.y
            texts.append({"text": txt.strip(), "xy": (tx, ty)})
        except Exception:
            continue

    tags: dict[int, dict] = {}
    for t in texts:
        best_i, best_d = None, tag_radius
        for i, (cx, cy) in enumerate(sym_centers_w):
            d = math.hypot(t["xy"][0] - cx, t["xy"][1] - cy)
            if d < best_d:
                best_d, best_i = d, i
        if best_i is None:
            continue
        existing = tags.get(best_i, {}).get("text", "")
        is_tag = bool(TAG_PATTERN.match(t["text"]))
        if not existing or (is_tag and not TAG_PATTERN.match(existing)):
            tags[best_i] = {"text": t["text"], "dist": best_d}

    print(f"[text-dxf] {len(tags)}/{len(preds)}개 심볼에 태그 할당")
    return {i: v["text"] for i, v in tags.items()}


# ==============================================================================
# 시각화
# ==============================================================================

def draw_result(png_path: Path, preds: list, edges: list,
                tags: dict, out_path: Path):
    img = cv2.imread(str(png_path))
    if img is None:
        print(f"  [warn] 이미지 읽기 실패: {png_path}")
        return
    SYM_COLOR = (60, 200, 60)
    EDGE_COLOR = (220, 120, 40)
    TXT_COLOR = (0, 0, 180)

    sym_centers: dict[int, tuple] = {}
    for p in preds:
        x1, y1, x2, y2 = (int(v) for v in p["bbox"])
        cv2.rectangle(img, (x1, y1), (x2, y2), SYM_COLOR, 2)
        label = tags.get(p["id"]) or p["cls"]
        cv2.putText(img, label, (x1, max(0, y1 - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, TXT_COLOR, 1, cv2.LINE_AA)
        sym_centers[p["id"]] = ((x1 + x2) // 2, (y1 + y2) // 2)

    for e in edges:
        a = sym_centers.get(e["from"])
        b = sym_centers.get(e["to"])
        if a and b:
            cv2.line(img, a, b, EDGE_COLOR, 1, cv2.LINE_AA)

    cv2.imwrite(str(out_path), img)
    print(f"[viz] overlay 저장: {out_path}")


# ==============================================================================
# MAIN
# ==============================================================================

def main():
    ap = argparse.ArgumentParser(
        description="P&ID end-to-end 추출 (DXF/PDF/PNG -> 심볼 + 연결 + 텍스트)"
    )
    ap.add_argument("--input", type=Path, required=True,
                    help="입력 파일 (*.dxf / *.pdf / *.png)")
    ap.add_argument("--dxf", type=Path, default=None,
                    help="동반 DXF (PDF/PNG 입력 시 vec clf + DXF 연결 활성화)")
    ap.add_argument("--out", type=Path, required=True,
                    help="출력 디렉터리")
    ap.add_argument("--conf", type=float, default=0.20,
                    help="YOLO conf threshold (기본 0.20)")
    ap.add_argument("--voters", type=int, default=2,
                    help="WBF 최소 voters (기본 2)")
    ap.add_argument("--scales", type=str, default="1024,1280,1536,1920",
                    help="TTA scale 목록 (쉼표 구분)")
    ap.add_argument("--wbf-iou", type=float, default=0.55)
    ap.add_argument("--conn-threshold", type=int, default=180,
                    help="skeleton 연결 이진화 threshold (PDF/PNG 모드)")
    ap.add_argument("--conn-dilate", type=int, default=4,
                    help="skeleton dilate radius (PDF/PNG 모드)")
    ap.add_argument("--device", type=str, default="cuda:0")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    scales = [int(s) for s in args.scales.split(",")]

    # 동반 DXF 자동 탐색
    dxf_path = args.dxf
    if dxf_path is None and args.input.suffix.lower() == ".dxf":
        dxf_path = args.input
    if dxf_path is None:
        companion = args.input.with_suffix(".dxf")
        if companion.exists():
            print(f"[auto] 동반 DXF 발견: {companion}")
            dxf_path = companion

    # STEP 1: 이미지 준비
    png_path, world_bbox, img_hw = prepare_image(args.input, dxf_path, args.out)

    # STEP 2: 심볼 검출
    preds = detect_symbols(
        png_path, dxf_path, world_bbox, img_hw,
        conf=args.conf, device=args.device,
        require_voters=args.voters,
        scales=scales, wbf_iou=args.wbf_iou,
    )

    # STEP 3: 연결관계 추출
    if dxf_path and world_bbox:
        edges = extract_connections_dxf(dxf_path, preds, world_bbox, img_hw)
    else:
        print("[conn] DXF 없음 -> skeleton 연결 추출")
        edges = extract_connections_skeleton(
            png_path, preds,
            threshold=args.conn_threshold,
            dilate_radius=args.conn_dilate,
        )

    # STEP 4: 텍스트 태그 할당
    tags: dict[int, str] = {}
    if dxf_path and world_bbox:
        tags = assign_tags_dxf(dxf_path, preds, world_bbox, img_hw)

    # 출력
    graph = {
        "source": args.input.name,
        "mode": "dxf_native" if (dxf_path and world_bbox) else "raster_skeleton",
        "n_symbols": len(preds),
        "n_edges": len(edges),
        "symbols": [{**p, "tag": tags.get(p["id"])} for p in preds],
        "edges": edges,
    }
    graph_path = args.out / "graph.json"
    graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2))

    draw_result(png_path, preds, edges, tags, args.out / "overlay.png")

    print("\n" + "=" * 55)
    print(f"  입력 :  {args.input.name}")
    print(f"  모드 :  {graph['mode']}")
    print(f"  심볼 :  {len(preds)}개")
    print(f"  연결 :  {len(edges)}개 edges")
    print(f"  태그 :  {len(tags)}/{len(preds)}개 할당")
    print(f"  출력 :  {args.out}/")
    print("=" * 55)


if __name__ == "__main__":
    main()
