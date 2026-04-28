"""Inference 업무 로직: 분석 실행 큐/상태/결과 (async).

명세상 RabbitMQ + GPU 워커 풀 사용을 전제로 함. 현재 구현은:
- publish_inference_task: 실제 큐 연동 자리 (현재는 FastAPI BackgroundTasks로 대체)
- run_analysis_inline: 동기 fallback (개발/단일 서버용)
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import AsyncSessionLocal
from ml.inference import run_detection
from ml.model_loader import model_loader
from models.drawing import Drawing, DrawingStatus
from models.user import User
from schemas.drawing import RunAnalysisRequest
from services.drawing_service import ensure_owner_or_admin, get_drawing_or_404
from utils.progress import get_progress
from utils.exceptions import (
    AlreadyProcessing,
    ResultNotReady,
    ServiceUnavailable,
)

logger = logging.getLogger(__name__)


async def enqueue_analysis(
    db: AsyncSession,
    drawing_id: uuid.UUID,
    user: User,
    payload: RunAnalysisRequest,
    background_tasks: BackgroundTasks,
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner_or_admin(drawing, user, action="run")

    if drawing.status == DrawingStatus.PROCESSING:
        raise AlreadyProcessing()

    # 워커 가용성 체크 (실제로는 RabbitMQ/Redis ping + 풀 상태)
    if not _is_worker_available():
        raise ServiceUnavailable()

    # pipeline_route override
    if payload.pipeline_route is not None:
        drawing.pipeline_route = payload.pipeline_route

    drawing.status = DrawingStatus.PROCESSING
    drawing.queued_at = datetime.now(timezone.utc)
    drawing.parsed_at = None
    await db.commit()
    await db.refresh(drawing)

    # 큐에 작업 발행 (현재: 백그라운드 태스크)
    background_tasks.add_task(_run_in_background, drawing.id)
    return drawing


async def get_status(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> tuple[Drawing, int]:
    """도면과 진행률(0~100)을 함께 반환. 진행률은 Redis에서 조회."""
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner_or_admin(drawing, user, action="access")
    progress = await get_progress(drawing_id)
    return drawing, progress


async def get_result(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner_or_admin(drawing, user, action="access")

    if drawing.status != DrawingStatus.COMPLETED:
        raise ResultNotReady(drawing.status.value)
    return drawing


# ---------- 결과 파일 ----------
def result_file_path(drawing_id: uuid.UUID | str) -> Path:
    """drawing_id 기준 결과 JSON 의 절대경로."""
    return settings.RESULT_DIR / f"{drawing_id}.json"


async def _save_result_file(
    drawing_id: uuid.UUID,
    parsed_at: datetime,
    result: dict,
) -> None:
    """결과 JSON 을 디스크에 저장. blocking I/O 는 threadpool로."""
    payload = {
        "drawing_id": str(drawing_id),
        "parsed_at": parsed_at.isoformat(),
        "result": result,
    }
    settings.RESULT_DIR.mkdir(parents=True, exist_ok=True)
    path = result_file_path(drawing_id)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    await asyncio.to_thread(path.write_text, text, encoding="utf-8")


async def ensure_result_file(drawing: Drawing) -> Path:
    """결과 파일이 없으면 DB의 result 값으로 즉시 생성. 항상 파일 경로 반환.

    self-healing 용: 디스크 저장 로직 추가 이전에 분석된 도면이나
    파일이 사라진 경우에도 다운로드 엔드포인트가 동작하게 한다.
    호출자는 drawing.status == COMPLETED 를 미리 확인했다고 가정한다.
    """
    path = result_file_path(drawing.id)
    if path.exists():
        return path
    if drawing.result is None or drawing.parsed_at is None:
        # 정상적으론 status==COMPLETED 면 둘 다 채워져 있음. 안전망.
        raise FileNotFoundError(
            f"Drawing {drawing.id} has no result/parsed_at to materialize"
        )
    await _save_result_file(drawing.id, drawing.parsed_at, drawing.result)
    return path


# ---------- 워커/큐 관련 (추후 교체) ----------
def _is_worker_available() -> bool:
    """실제 구현: Redis/RabbitMQ ping 및 워커 풀 상태 확인.
    현재는 로컬 모델만 확인."""
    return True


async def _run_in_background(drawing_id: uuid.UUID) -> None:
    """백그라운드에서 실제 분석 실행. 새 async DB 세션 사용."""
    async with AsyncSessionLocal() as db:
        drawing = await db.get(Drawing, drawing_id)
        if drawing is None:
            logger.warning("drawing not found during background run: %s", drawing_id)
            return

        try:
            source = Path(drawing.source_file)
            # CPU-bound ML 호출은 threadpool로
            inf = await asyncio.to_thread(
                run_detection,
                source,
                confidence_threshold=settings.ML_CONFIDENCE_THRESHOLD,
                iou_threshold=settings.ML_IOU_THRESHOLD,
                output_dir=settings.RESULT_DIR,
            )

            # 명세 결과 포맷으로 변환
            detections = (
                inf.get("detections", []) if isinstance(inf, dict)
                else getattr(inf, "detections", [])
            )
            result = _format_result(detections)
            drawing.result = result
            drawing.status = DrawingStatus.COMPLETED
            drawing.parsed_at = datetime.now(timezone.utc)
            await db.commit()

            # 결과 JSON을 디스크에도 저장 (drawing_id 가 키)
            await _save_result_file(drawing_id, drawing.parsed_at, result)
        except Exception:
            logger.exception("Analysis failed for drawing %s", drawing_id)
            drawing.status = DrawingStatus.FAILED
            await db.commit()


def _format_result(raw_detections: list[dict]) -> dict:
    """raw YOLO-style detections → 명세 포맷 {summary, equipment, connections}.

    실제로는 P&ID 해석 파이프라인이 여기서 equipment/connection 추출을 해야 함.
    지금은 단순 매핑(connections는 빈 리스트).
    """
    equipment = []
    for i, det in enumerate(raw_detections, start=1):
        equipment.append(
            {
                "id": f"E{i}",
                "type": det.get("class", "Unknown"),
                "tag": None,
                "bbox": det.get("bbox", []),
                "confidence": det.get("confidence", 0.0),
            }
        )
    connections: list[dict] = []
    conf_avg = (
        round(sum(d.get("confidence", 0.0) for d in raw_detections) / len(raw_detections), 4)
        if raw_detections
        else 0.0
    )
    return {
        "summary": {
            "equipment_count": len(equipment),
            "connection_count": len(connections),
            "confidence_avg": conf_avg,
            "model_version": getattr(model_loader, "version", None),
        },
        "equipment": equipment,
        "connections": connections,
    }
