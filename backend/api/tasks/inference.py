"""분석 실행 Celery task (sync, worker 측).

전체 흐름:
    1) 입력 포맷 라우팅 (PDF/DXF/DWG/IMAGE) → 모두 PDF 로 통일
    2) pp 의 7단계 추론 실행 (ml.inference.run_detection)
    3) 결과 (backend.json) 를 drawings.result + 디스크 파일에 저장

진행률 분배 (Redis 에 0~100 정수):
    0~5    : task 진입 + 입력 포맷 변환
    5~95   : run_detection 내부 (7 stage)
    95~100 : DB 저장 + 파일 저장
"""
from __future__ import annotations

import logging
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from celery_app import celery_app
from config import settings
from database import SessionLocal
from models.drawing import Drawing, DrawingStatus
from utils.exceptions import (
    DwgConversionFailed,
    DwgConverterUnavailable,
)
from utils.progress import clear_progress_sync, set_progress_sync

logger = logging.getLogger(__name__)

# 진행률 단계 (run_detection 외부)
PROGRESS_STARTED = 1
PROGRESS_CONVERT_DONE = 5      # 입력 포맷 → PDF 변환 완료 시점
PROGRESS_INFERENCE_END = 95    # run_detection 끝 (= progress_offset+span)
PROGRESS_DB_SAVED = 97
PROGRESS_COMPLETED = 100


def _resolve_pdf(drawing: Drawing, work_dir: Path,
                 set_progress) -> Path:
    """입력 포맷별로 PDF 경로를 돌려준다. 필요한 변환은 work_dir 안에서 수행."""
    src = Path(drawing.source_file)
    fmt = drawing.input_format

    if fmt == "PDF":
        return src

    if fmt == "DWG":
        from ml.converters import dwg_to_dxf, dxf_to_pdf
        set_progress(2, "convert_dwg")
        dxf_path = dwg_to_dxf.convert(src, work_dir)
        set_progress(4, "convert_dxf")
        return dxf_to_pdf.convert(dxf_path, work_dir)

    if fmt == "DXF":
        from ml.converters import dxf_to_pdf
        set_progress(3, "convert_dxf")
        return dxf_to_pdf.convert(src, work_dir)

    if fmt in ("PNG", "JPG", "JPEG", "TIFF"):
        from ml.converters import image_to_pdf
        set_progress(3, "wrap_image")
        return image_to_pdf.convert(src, work_dir)

    raise ValueError(f"unsupported input_format: {fmt!r}")


def _save_result_file(drawing_id: uuid.UUID, parsed_at: datetime, result: dict) -> Path:
    """우리 backend 표준 결과 파일 (이전 호환)."""
    settings.RESULT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "drawing_id": str(drawing_id),
        "parsed_at": parsed_at.isoformat(),
        "result": result,
    }
    import json
    path = settings.RESULT_DIR / f"{drawing_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


@celery_app.task(name="tasks.inference.run_analysis")
def run_analysis(drawing_id: str) -> None:
    """도면 분석 실행 + 단계별 진행률 갱신.

    drawing_id: str (Celery JSON 직렬화 → UUID 는 문자열).
    """
    drawing_uuid = uuid.UUID(drawing_id)
    set_progress_sync(drawing_uuid, PROGRESS_STARTED)

    db = SessionLocal()
    try:
        drawing = db.get(Drawing, drawing_uuid)
        if drawing is None:
            logger.warning("drawing not found: %s", drawing_id)
            return

        try:
            # ---- 더미 모드: 진행률 시뮬만, 추론 안 함 ----
            if settings.USE_DUMMY_INFERENCE:
                _run_dummy(drawing, drawing_uuid, db)
                return

            # ---- 실제 추론 ----
            work_dir = settings.UPLOAD_DIR / "_work" / str(drawing_uuid)
            work_dir.mkdir(parents=True, exist_ok=True)
            out_dir = settings.RESULT_DIR / str(drawing_uuid)
            out_dir.mkdir(parents=True, exist_ok=True)

            def _set(pct: int, stage: str) -> None:
                set_progress_sync(drawing_uuid, pct)
                logger.info("[%s] %d%% %s", drawing_id, pct, stage)

            # 1) 입력 → PDF
            pdf_path = _resolve_pdf(drawing, work_dir, _set)
            set_progress_sync(drawing_uuid, PROGRESS_CONVERT_DONE)

            # 2) 추론 (5~95% 구간을 run_detection 내부에서 갱신)
            from ml.inference import run_detection
            result = run_detection(
                pdf_path, out_dir,
                progress_cb=lambda p, s: set_progress_sync(drawing_uuid, p),
                progress_offset=PROGRESS_CONVERT_DONE,
                progress_span=PROGRESS_INFERENCE_END - PROGRESS_CONVERT_DONE,
            )

            # 3) DB 저장
            drawing.result = result
            drawing.status = DrawingStatus.COMPLETED
            drawing.parsed_at = datetime.now(timezone.utc)
            db.commit()
            set_progress_sync(drawing_uuid, PROGRESS_DB_SAVED)

            # 4) 우리 backend 표준 결과 파일
            _save_result_file(drawing_uuid, drawing.parsed_at, result)
            set_progress_sync(drawing_uuid, PROGRESS_COMPLETED)

            # 작업 디렉터리 정리 (성공 시에만 — 실패 시 디버깅 위해 남김)
            shutil.rmtree(work_dir, ignore_errors=True)

        except DwgConverterUnavailable:
            # 503 — 운영 인프라 문제. status FAILED + 다른 에러로 분류.
            logger.exception("dwg2dxf 미설치/실행불가: %s", drawing_id)
            _mark_failed(drawing, db, drawing_uuid, "dwg_converter_unavailable")
        except DwgConversionFailed as e:
            logger.warning("DWG 변환 실패 %s: %s", drawing_id, e)
            _mark_failed(drawing, db, drawing_uuid, f"dwg_conversion_failed: {e}")
        except Exception as e:
            logger.exception("Analysis failed: %s", drawing_id)
            _mark_failed(drawing, db, drawing_uuid, f"{type(e).__name__}: {e}")
    finally:
        db.close()


def _mark_failed(drawing: Drawing, db, drawing_uuid: uuid.UUID, reason: str) -> None:
    drawing.status = DrawingStatus.FAILED
    db.commit()
    # 실패 시 진행률 키 정리. 중간값(예: 70) 잔존이 사용자에게 "처리 중" 으로 보이는 혼란 방지.
    clear_progress_sync(drawing_uuid)
    logger.info("marked FAILED: %s reason=%s", drawing_uuid, reason)


def _run_dummy(drawing: Drawing, drawing_uuid: uuid.UUID, db) -> None:
    """USE_DUMMY_INFERENCE=True 일 때 — 진행률만 시뮬, 결과는 stub 저장."""
    PROGRESS_ML_INFERENCE = 10
    PROGRESS_ML_DONE = 80
    set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE)
    steps = PROGRESS_ML_DONE - PROGRESS_ML_INFERENCE
    for step in range(1, steps + 1):
        time.sleep(settings.DUMMY_INFERENCE_SLEEP)
        set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE + step)

    result = {
        "schema_version": "dummy",
        "scene": {"width": 1000, "height": 1000},
        "nodes": [
            {"id": "S_0001", "type": "valve", "x": 100, "y": 100,
             "width": 40, "height": 40, "rotation": 0, "label": "DUMMY"},
        ],
        "edges": [],
        "metadata": {
            "model": "dummy", "device": "cpu", "line_source": "none",
            "totals": {"symbols": 1, "texts": 0, "edges": 0}, "warnings": [],
        },
    }
    drawing.result = result
    drawing.status = DrawingStatus.COMPLETED
    drawing.parsed_at = datetime.now(timezone.utc)
    db.commit()
    set_progress_sync(drawing_uuid, PROGRESS_DB_SAVED)
    _save_result_file(drawing_uuid, drawing.parsed_at, result)
    set_progress_sync(drawing_uuid, PROGRESS_COMPLETED)
