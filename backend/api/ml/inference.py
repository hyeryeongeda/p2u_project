"""ML 추론 — pp(=pid_extract) 의 7단계 파이프라인을 in-process 로 조립.

pp/src/pipeline_extract.py 의 main() 본문을 그대로 따라가되,
- 진행률 콜백 (`progress_cb`) 을 stage 사이에 끼움
- runtime 감지값으로 device/slice/imgsz 자동 결정
- 산출물 (ai.json/backend.json) 을 backend `drawings.result` 스키마로 적응

pp 코드는 건드리지 않음 → 새 weight/pp 버전 받았을 때 통째 교체 가능.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

# stage 가중치 — 진행률 5~95 구간을 7단계로 분배. 5% 시작 / 95% DB 저장 직전 / 100% 완료.
# 실측 후 보정 (4/7 OCR 가 실제 30% 이상 차지하는 경향).
STAGE_WEIGHTS: dict[str, int] = {
    "render":            5,    # PDF → 300dpi PNG
    "detect_boundary":   3,    # ROI 검출
    "detect_two_stage": 32,    # YOLO + SAHI
    "ocr_paddle":       28,    # PaddleOCR 타일
    "associate_text":    5,    # symbol-text NN
    "extract_lines":     8,    # PDF vector 또는 Hough
    "build_graph":      14,    # union-find + edges
    # write 5% 는 stage_offset 끝에서 처리
}

ProgressCb = Optional[Callable[[int, str], None]]


def _emit(progress_cb: ProgressCb, base: int, stage: str) -> None:
    if progress_cb:
        progress_cb(base, stage)


def run_detection(
    pdf_path: str | Path,
    out_dir: str | Path,
    *,
    weights: Path | None = None,
    device: str | None = None,
    progress_cb: ProgressCb = None,
    progress_offset: int = 5,
    progress_span: int = 90,
) -> dict[str, Any]:
    """PDF 한 장을 분석해 backend.json 형태의 결과 dict 반환.

    Args:
        pdf_path: 입력 PDF 경로 (DWG/DXF/이미지 → 변환 후 호출).
        out_dir: pp 산출물 (ai.json, backend.json, lines.json) 저장 디렉터리.
        weights: YOLO weight 경로. None 이면 settings.PP_WEIGHTS.
        device: "cuda:0" / "cpu". None 이면 runtime 감지값.
        progress_cb: (percent: int, stage: str) -> None — 단계마다 호출됨.
        progress_offset: 외부 task 가 이미 5%(파일변환 등) 까지 갔다고 가정 → 이 값부터 시작.
        progress_span: 5~95 구간이 기본. 실제로 95%(=offset+span) 에서 멈춤.

    Returns:
        backend.json (dict) — `{schema_version, scene, nodes, edges}`.

    Raises:
        FileNotFoundError: PDF 없음
        RuntimeError: pp 모듈 import 실패 / weight 미준비
    """
    from config import settings
    from ml import model_loader, runtime

    pdf = Path(pdf_path)
    out_dir = Path(out_dir)
    if not pdf.exists():
        raise FileNotFoundError(f"PDF not found: {pdf}")

    weights = weights or model_loader.ensure_loaded()
    rt = runtime.get()
    device = device or rt.device

    # pp 함수들 import — PYTHONPATH 에 pid_extract/src 가 있어야 함
    try:
        from pipeline_extract import (
            render_pdf, detect_drawing_boundary, filter_by_roi,
            detect_two_stage, run_ocr, associate_text,
            extract_lines_pdf, extract_lines, build_graph, write_outputs,
        )
    except ImportError as e:
        raise RuntimeError(
            f"pp pipeline_extract not importable (PYTHONPATH 설정 확인): {e}"
        ) from e

    # 누적 진행률 트래커
    elapsed = 0
    total = sum(STAGE_WEIGHTS.values())  # 95
    assert total <= progress_span, "STAGE_WEIGHTS 합이 progress_span 을 초과"

    def _stage(name: str, fn: Callable[[], Any]) -> Any:
        nonlocal elapsed
        pct = progress_offset + int(elapsed * progress_span / total)
        _emit(progress_cb, pct, name)
        logger.info("[%s] start (progress=%d%%)", name, pct)
        result = fn()
        elapsed += STAGE_WEIGHTS[name]
        return result

    # ----- 1. render -----
    img, (W, H) = _stage("render", lambda: render_pdf(pdf, dpi=300))

    # ----- 2. boundary -----
    roi = _stage("detect_boundary", lambda: detect_drawing_boundary(img))

    # ----- 3. detection (YOLO + SAHI) -----
    def _detect():
        syms = detect_two_stage(
            img, weights,
            large_imgsz=rt.large_imgsz,
            small_slice=rt.small_slice,
            small_overlap=0.30,
            base_conf=rt.base_conf,
            device=device,
        )
        syms = filter_by_roi(syms, roi)
        for i, s in enumerate(syms):
            s["id"] = f"S_{i:04d}"
        return syms
    syms = _stage("detect_two_stage", _detect)

    # ----- 4. OCR -----
    def _ocr():
        # use_gpu 는 pp 함수 내부에서 자동 fallback (probe 실패 시 CPU 재초기화).
        # 그래도 runtime 추천이 cpu 면 lang 만 정하고 흐름 일관.
        texts = run_ocr(img, lang="korean")
        return filter_by_roi(texts, roi)
    texts = _stage("ocr_paddle", _ocr)

    # ----- 5. symbol-text association -----
    _stage("associate_text", lambda: associate_text(syms, texts, k=4))

    # ----- 6. lines (vector or Hough fallback) -----
    def _lines():
        pdf_lines = extract_lines_pdf(pdf, dpi=300, symbols=syms)
        if len(pdf_lines) >= 200:
            return pdf_lines, "pdf_vector"
        logger.info("pdf vector lines=%d (<200) → Hough fallback", len(pdf_lines))
        return extract_lines(img, syms), "hough"
    lines, line_src = _stage("extract_lines", _lines)

    # ----- 7. graph build -----
    def _graph():
        return build_graph(syms, lines, snap_dist=24.0)
    edges, warns = _stage("build_graph", _graph)

    # ----- write -----
    write_outputs(
        out_dir, source_file=pdf.name, scene=(W, H),
        symbols=syms, texts=texts, edges=edges,
        warnings=warns, roi=roi,
    )

    # backend.json 을 dict 로 로드해 반환 — caller(task) 가 drawings.result 에 그대로 넣음.
    backend_json_path = out_dir / "backend.json"
    if not backend_json_path.exists():
        raise RuntimeError(f"pp wrote no backend.json: {out_dir}")
    backend = json.loads(backend_json_path.read_text(encoding="utf-8"))

    # reference (D1/D2/D3 backend.json) 와 정확히 일치시키기:
    # 1) edge 마다 direction="undirected" — pp 는 방향 추정 미구현이라 모두 같음 (PORTING.md §알려진 한계).
    for e in backend.get("edges", []):
        e.setdefault("direction", "undirected")

    # 2) 운영/디버깅용 메타는 `_meta` 키로 prefix.
    #    frontend 의 reference schema (schema_version/scene/nodes/edges 4 키) 와 충돌 안 함 — `_` prefix 는 internal 관례.
    backend["_meta"] = {
        "model": Path(str(weights)).stem,           # "v21_best"
        "device": device,
        "line_source": line_src,                    # "pdf_vector" | "hough"
        "totals": {
            "symbols": len(syms),
            "texts": len(texts),
            "edges": len(edges),
        },
        "warnings": warns,
    }
    return backend
