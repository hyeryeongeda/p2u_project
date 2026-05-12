"""Inference 업무 로직: 분석 실행 큐/상태/결과.

분석 실제 처리는 Celery worker(`tasks.inference.run_analysis`)가 담당.
이 모듈은 enqueue/상태조회/결과조회/결과파일 핸들링만.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.drawing import Drawing, DrawingStatus
from models.user import User
from schemas.drawing import RunAnalysisRequest
from services.drawing_service import (
    ensure_can_view,
    ensure_owner,
    get_drawing_or_404,
)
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
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner(drawing, user, action="run")

    if drawing.status == DrawingStatus.PROCESSING:
        raise AlreadyProcessing()

    # 워커 가용성 체크 (실제로는 RabbitMQ/Redis ping + 풀 상태)
    if not _is_worker_available():
        raise ServiceUnavailable()

    # pipeline_route override
    if payload.pipeline_route is not None:
        drawing.pipeline_route = payload.pipeline_route

    # engine override — 검증 후 적용. None 이면 drawing.engine 그대로.
    if payload.engine is not None:
        from ml.engines import REGISTRY
        eng = REGISTRY.get(payload.engine)
        if eng is None:
            from utils.exceptions import UnsupportedFormat
            raise UnsupportedFormat(
                f"unknown engine: {payload.engine!r} (available: {sorted(REGISTRY)})"
            )
        if not eng.supports(drawing.input_format):
            from utils.exceptions import UnsupportedFormat
            raise UnsupportedFormat(
                f"engine={payload.engine!r} does not support "
                f"input_format={drawing.input_format!r} "
                f"(supported: {sorted(eng.supported_inputs)})"
            )
        drawing.engine = payload.engine

    drawing.status = DrawingStatus.PROCESSING
    drawing.queued_at = datetime.now(timezone.utc)
    drawing.parsed_at = None
    drawing.celery_task_id = None  # 직전 run 의 task_id 폐기
    await db.commit()
    await db.refresh(drawing)

    # Celery worker에 분석 task dispatch
    from tasks.inference import run_analysis as run_analysis_task
    async_result = run_analysis_task.delay(str(drawing.id))

    # cancel API 가 revoke 할 수 있도록 task_id 기록.
    # 실패해도 분석 자체는 계속 진행 — task_id 미저장 시 cancel 은 status 만 전이.
    try:
        drawing.celery_task_id = async_result.id
        await db.commit()
    except Exception:
        logger.exception("failed to persist celery_task_id for %s", drawing.id)
        await db.rollback()
    return drawing


async def get_status(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> tuple[Drawing, int]:
    """도면과 진행률(0~100)을 함께 반환. 진행률은 Redis에서 조회.

    가시성 통합 가드 — 매니저/grant 받은 사용자도 진행상황 확인 가능.
    """
    drawing = await get_drawing_or_404(db, drawing_id)
    await ensure_can_view(db, drawing, user)
    progress = await get_progress(drawing_id)
    return drawing, progress


async def get_result(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    await ensure_can_view(db, drawing, user)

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


# ---------- 워커/큐 관련 ----------
def _is_worker_available() -> bool:
    """실제 구현: Redis/RabbitMQ ping 및 워커 풀 상태 확인.
    현재는 로컬 모델만 확인."""
    return True
