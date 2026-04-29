"""분석 실행 Celery task (sync).

도면 ML 추론 + 결과 저장 + 진행률 갱신을 워커에서 처리.
FastAPI 라우터는 `enqueue_analysis`에서 이 task를 dispatch만 하고 즉시 응답.
"""
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from celery_app import celery_app
from config import settings
from database import SessionLocal
from ml.inference import run_detection
from models.drawing import Drawing, DrawingStatus
from services.inference_service import _format_result, save_result_file_sync
from utils.progress import clear_progress_sync, set_progress_sync

logger = logging.getLogger(__name__)

# 진행률 단계 상수
PROGRESS_STARTED = 5         # task 진입
PROGRESS_ML_INFERENCE = 10   # ML 호출 직전
PROGRESS_ML_DONE = 80        # ML 완료
PROGRESS_DB_SAVED = 95       # DB·결과 포맷 완료
PROGRESS_COMPLETED = 100     # 결과 파일 저장 완료


@celery_app.task(name="tasks.inference.run_analysis")
def run_analysis(drawing_id: str) -> None:
    """도면 분석 실행 + 단계별 진행률 갱신.

    drawing_id: str (Celery는 JSON 직렬화라 UUID는 문자열로 전달).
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
            set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE)

            # USE_DUMMY_INFERENCE=True 일 때만 진행률 시뮬레이션. 진짜 ML 붙으면
            # run_detection 내부에서 progress_cb 등으로 10~80 구간을 직접 갱신.
            if settings.USE_DUMMY_INFERENCE:
                steps = PROGRESS_ML_DONE - PROGRESS_ML_INFERENCE  # 70
                for step in range(1, steps + 1):
                    time.sleep(settings.DUMMY_INFERENCE_SLEEP)
                    pct = PROGRESS_ML_INFERENCE + step
                    set_progress_sync(drawing_uuid, pct)

            inf = run_detection(
                Path(drawing.source_file),
                confidence_threshold=settings.ML_CONFIDENCE_THRESHOLD,
                iou_threshold=settings.ML_IOU_THRESHOLD,
                output_dir=settings.RESULT_DIR,
            )
            set_progress_sync(drawing_uuid, PROGRESS_ML_DONE)

            detections = (
                inf.get("detections", []) if isinstance(inf, dict)
                else getattr(inf, "detections", [])
            )
            result = _format_result(detections)
            drawing.result = result
            drawing.status = DrawingStatus.COMPLETED
            drawing.parsed_at = datetime.now(timezone.utc)
            db.commit()
            set_progress_sync(drawing_uuid, PROGRESS_DB_SAVED)

            save_result_file_sync(drawing_uuid, drawing.parsed_at, result)
            set_progress_sync(drawing_uuid, PROGRESS_COMPLETED)
        except Exception:
            logger.exception("Analysis failed: %s", drawing_id)
            drawing.status = DrawingStatus.FAILED
            db.commit()
            # 실패 시 진행률 키 정리. 중간값(예: 80)이 남아 사용자에게
            # "처리 중"으로 보이는 혼란 방지.
            clear_progress_sync(drawing_uuid)
    finally:
        db.close()
