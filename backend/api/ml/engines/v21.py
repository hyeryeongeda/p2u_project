"""V21 엔진 — 기존 backend/api/inference_kits/pid_extract 파이프라인 래퍼.

입력 포맷:
    PDF 직통, DWG/DXF/PNG/JPG/JPEG/TIFF 는 prepare_input 단계에서 PDF 로 변환 후 처리.

모델: $PP_WEIGHTS (default: /opt/ai/models/v21_best.pt). 13-class fine-grained
(gate_valve, control_valve, pump, vessel, flange, ...). 후처리에서 backend type
(valve/instrument/equipment/annotation/rotating/fitting) 으로 mapping.

이전 위치: ml/inference.py::run_detection (engine 분리 전 단일 함수). 본 모듈은
그 본문을 클래스 메서드로 이전한 것 — 동작 동일.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable

from .base import InferenceEngine, ProgressCb, UnsupportedInputFormat

logger = logging.getLogger(__name__)

# stage 가중치 — 합계 100 (퍼센트 단위). 진행률은 호출 측 progress_span 으로 normalize 되므로
# 합이 정확히 100 이 아니어도 동작은 하지만, 100 단위로 맞춰두면 각 값이 곧 "전체 추론 시간 중 %" 로 읽힘.
# 호출: tasks/inference.py 가 progress_offset=5, progress_span=90 으로 호출 → 5~95% 구간에 매핑.
STAGE_WEIGHTS: dict[str, int] = {
    "render":            5,    # PDF → 300dpi PNG
    "detect_boundary":   3,    # ROI 검출
    "detect_two_stage": 34,    # YOLO + SAHI
    "ocr_paddle":       30,    # PaddleOCR 타일 (실측 시 30% 이상)
    "associate_text":    5,    # symbol-text NN
    "extract_lines":     8,    # PDF vector 또는 Hough
    "build_graph":      15,    # union-find + edges
}


class V21Engine:
    name = "v21"
    weights_filename = "v21_best.pt"
    supported_inputs = {"PDF", "DWG", "DXF", "PNG", "JPG", "JPEG", "TIF", "TIFF"}

    def supports(self, input_format: str) -> bool:
        return input_format.upper() in self.supported_inputs

    def prepare_input(self, source: Path, input_format: str, work_dir: Path,
                      progress_cb: ProgressCb = None) -> Path:
        """입력 포맷별로 PDF 경로를 돌려준다. 필요한 변환은 work_dir 안에서 수행.

        progress_cb 는 변환 단계에서만 사용 (0~5% 구간). offset/span 은 호출 측 책임.
        """
        fmt = input_format.upper()
        if not self.supports(fmt):
            raise UnsupportedInputFormat(self.name, fmt, self.supported_inputs)

        if fmt == "PDF":
            return source

        if fmt == "DWG":
            from ml.converters import dwg_to_dxf, dxf_to_pdf
            if progress_cb:
                progress_cb(2, "convert_dwg")
            dxf_path = dwg_to_dxf.convert(source, work_dir)
            if progress_cb:
                progress_cb(4, "convert_dxf")
            return dxf_to_pdf.convert(dxf_path, work_dir)

        if fmt == "DXF":
            from ml.converters import dxf_to_pdf
            if progress_cb:
                progress_cb(3, "convert_dxf")
            return dxf_to_pdf.convert(source, work_dir)

        # 이미지 포맷
        from ml.converters import image_to_pdf
        if progress_cb:
            progress_cb(3, "wrap_image")
        return image_to_pdf.convert(source, work_dir)

    def run(self, prepared_input: Path, out_dir: Path, *,
            device: str | None = None,
            progress_cb: ProgressCb = None,
            detail_cb: Any = None,
            progress_offset: int = 5,
            progress_span: int = 90,
            weights: Path | None = None,
            **opts: Any) -> dict:
        """PDF → backend.json dict.

        Args:
            prepared_input: PDF 경로 (prepare_input 결과).
            out_dir: ai.json/backend.json/lines.json 산출 디렉터리.
            weights: YOLO weight 경로. None 이면 settings.PP_WEIGHTS.
            device: "cuda:0"/"cpu". None 이면 runtime.get().device.
            progress_cb, progress_offset, progress_span: 외부 task 가 5% 까지 갔다고 가정.
        """
        from config import settings
        from ml import model_loader, runtime

        pdf = Path(prepared_input)
        out_dir = Path(out_dir)
        if not pdf.exists():
            raise FileNotFoundError(f"PDF not found: {pdf}")

        weights = weights or model_loader.ensure_loaded()
        rt = runtime.get()
        device = device or rt.device

        # pp 함수들 import — PYTHONPATH 에 pid_extract/src 가 있어야 함
        try:
            from pipeline_extract import (  # type: ignore
                render_pdf, detect_drawing_boundary, filter_by_roi,
                detect_two_stage, run_ocr, associate_text,
                extract_lines_pdf, extract_lines, build_graph, write_outputs,
            )
        except ImportError as e:
            raise RuntimeError(
                f"pp pipeline_extract not importable (PYTHONPATH 설정 확인): {e}"
            ) from e

        elapsed = 0
        total = sum(STAGE_WEIGHTS.values())  # 100 (퍼센트 단위)
        # progress 계산은 total 로 normalize 되므로 합이 progress_span 과 달라도 동작.
        # total 이 0 이거나 음수면 division-by-zero / 음수 진행률 → 그건 진짜 버그.
        assert total > 0, "STAGE_WEIGHTS 가 비어있거나 음수 합"

        def _emit(pct: int, stage: str) -> None:
            if progress_cb:
                progress_cb(pct, stage)

        def _stage(name: str, fn: Callable[[], Any]) -> Any:
            nonlocal elapsed
            pct = progress_offset + int(elapsed * progress_span / total)
            _emit(pct, name)
            if detail_cb:
                detail_cb(name, elapsed, total)
            logger.info("[%s] start (progress=%d%%)", name, pct)
            result = fn()
            elapsed += STAGE_WEIGHTS[name]
            return result

        def _inner_cb(name: str) -> Callable[[float], None]:
            """stage 내부 fraction(0~1) 을 global percent 로 변환해 emit.

            base_pct     = stage 시작 시점의 global pct (현재 elapsed 기준)
            width        = stage 가 차지하는 global pct 폭
            base_elapsed = stage 시작 시점 elapsed — detail 0~100 좌표 계산 기준.
            """
            base_elapsed = elapsed
            base_pct = progress_offset + int(elapsed * progress_span / total)
            width = STAGE_WEIGHTS[name] * progress_span / total

            def _cb(fraction: float) -> None:
                f = max(0.0, min(1.0, fraction))
                cur = base_pct + int(f * width)
                _emit(cur, name)
                if detail_cb:
                    detail_cb(name, base_elapsed + int(f * STAGE_WEIGHTS[name]), total)
            return _cb

        # 1. render
        img, (W, H) = _stage("render", lambda: render_pdf(pdf, dpi=300))

        # 2. boundary
        roi = _stage("detect_boundary", lambda: detect_drawing_boundary(img))

        # 3. detection (YOLO + SAHI)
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

        # 4. OCR — 타일 단위 진행률 (inner_cb 로 매 타일 fraction emit)
        ocr_inner = _inner_cb("ocr_paddle")
        def _ocr():
            texts = run_ocr(img, lang="korean", progress_cb=ocr_inner)
            return filter_by_roi(texts, roi)
        texts = _stage("ocr_paddle", _ocr)

        # 5. symbol-text association
        _stage("associate_text", lambda: associate_text(syms, texts, k=4))

        # 6. lines (vector or Hough fallback)
        def _lines():
            pdf_lines = extract_lines_pdf(pdf, dpi=300, symbols=syms)
            if len(pdf_lines) >= 200:
                return pdf_lines, "pdf_vector"
            logger.info("pdf vector lines=%d (<200) → Hough fallback", len(pdf_lines))
            return extract_lines(img, syms), "hough"
        lines, line_src = _stage("extract_lines", _lines)

        # 7. graph build
        def _graph():
            return build_graph(syms, lines, snap_dist=24.0)
        edges, warns = _stage("build_graph", _graph)

        # write
        write_outputs(
            out_dir, source_file=pdf.name, scene=(W, H),
            symbols=syms, texts=texts, edges=edges,
            warnings=warns, roi=roi,
        )

        backend_json_path = out_dir / "backend.json"
        if not backend_json_path.exists():
            raise RuntimeError(f"pp wrote no backend.json: {out_dir}")
        backend = json.loads(backend_json_path.read_text(encoding="utf-8"))

        # reference (D1/D2/D3 backend.json) 와 정확히 일치시키기:
        # 1) edge 마다 direction="undirected" — pp 는 방향 추정 미구현 (PORTING.md §알려진 한계).
        for e in backend.get("edges", []):
            e.setdefault("direction", "undirected")

        # 2) 운영/디버깅용 메타는 `_meta` 키로 prefix.
        backend["_meta"] = {
            "engine": self.name,
            "model": Path(str(weights)).stem,           # "v21_best"
            "device": device,
            "line_source": line_src,                    # "pdf_vector" | "hough"
            # overlay 좌표 정합용: 검출에 사용된 PDF 경로.
            # 원본이 DXF/DWG/이미지인 경우 이 PDF 로 재렌더해야 좌표계가 일치.
            # work_dir 정리 전에 overlay 가 생성되면 정상 동작; 이후 force 재생성 시 fallback.
            "source_pdf": str(pdf),
            "totals": {
                "symbols": len(syms),
                "texts": len(texts),
                "edges": len(edges),
            },
            "warnings": warns,
        }
        return backend
