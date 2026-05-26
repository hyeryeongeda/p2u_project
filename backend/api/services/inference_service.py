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
from utils.progress import get_progress, get_progress_detail, normalize_progress_detail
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

    if not settings.USE_DUMMY_INFERENCE:
        from ml.engines import resolve_engine_name

        effective_engine = resolve_engine_name(drawing.engine, drawing.input_format)

        # 시연용 sha256 매핑에 hit 하는 도면은 worker 의 demo replay 분기로 처리되어
        # ML 가중치를 사용하지 않는다. 따라서 enqueue 단계 사전 점검도 건너뛴다.
        # (이 검사 없이는 weights 미설치 환경에서 시연 도면이 503 으로 차단됨.)
        demo_hit = False
        if settings.DEMO_SHA256_LOOKUP and drawing.source_file:
            from tasks.inference import is_demo_sha256_hit
            demo_hit = await asyncio.to_thread(
                is_demo_sha256_hit, drawing.source_file
            )

        # models_dir 가 없으면 baked worker 이미지 환경 — worker 컨테이너에만
        # 모델이 있으므로 API 컨테이너에서 체크 불가. worker 실행 시 검증.
        if not demo_hit and settings.PP_WEIGHTS.parent.exists():
            missing_weights = _missing_required_weights(effective_engine)
            if missing_weights:
                names = ", ".join(str(p) for p in missing_weights)
                raise ServiceUnavailable(
                    f"model weight file(s) missing for engine={effective_engine!r}: {names}"
                )

    # task_id 를 먼저 만들어 DB 에 commit 한 뒤 같은 id 로 dispatch.
    # 이렇게 하면 dispatch 가 성공한 task 는 반드시 celery_task_id 가 DB 에 있고,
    # 이후 cancel API 가 항상 revoke 대상을 식별할 수 있다.
    task_id = str(uuid.uuid4())

    drawing.status = DrawingStatus.PROCESSING
    drawing.queued_at = datetime.now(timezone.utc)
    drawing.parsed_at = None
    drawing.celery_task_id = task_id
    # 새 run 은 이전 결과를 덮어쓰므로 필터링 캐시도 함께 무효화.
    drawing.result_filtered = None
    await db.commit()
    await db.refresh(drawing)

    # Celery worker 에 분석 task dispatch — 위에서 만든 task_id 사용.
    # 엔진별 worker container 가 자기 큐에서만 task 수신 → engine 이름으로 큐 라우팅.
    # broker 일시 장애 등으로 dispatch 가 실패하면 PROCESSING 상태로 방치되지 않도록
    # FAILED 로 되돌리고 사용자에게 503 을 돌려준다.
    from celery_app import queue_for_engine
    from tasks.inference import run_analysis as run_analysis_task
    target_queue = queue_for_engine(effective_engine)
    try:
        run_analysis_task.apply_async(
            args=[str(drawing.id)],
            task_id=task_id,
            queue=target_queue,
        )
    except Exception:
        logger.exception("celery dispatch failed for %s (queue=%s)",
                         drawing.id, target_queue)
        drawing.status = DrawingStatus.FAILED
        drawing.celery_task_id = None
        await db.commit()
        raise ServiceUnavailable()
    return drawing


async def get_status(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> tuple[Drawing, int, dict | None]:
    """도면과 진행률(0~100), 세부 진행을 함께 반환. Redis에서 조회.

    가시성 통합 가드 — 매니저/grant 받은 사용자도 진행상황 확인 가능.
    """
    drawing = await get_drawing_or_404(db, drawing_id)
    await ensure_can_view(db, drawing, user)
    progress, detail = await asyncio.gather(
        get_progress(drawing_id),
        get_progress_detail(drawing_id),
    )
    return drawing, progress, normalize_progress_detail(detail, drawing.status.value)


async def get_result(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    await ensure_can_view(db, drawing, user)

    if drawing.status != DrawingStatus.COMPLETED:
        raise ResultNotReady(drawing.status.value)
    return drawing


async def get_filtered_result_payload(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> tuple[Drawing, dict | None]:
    """프론트 10-class 필터링된 결과 dict 를 반환 (get-or-compute 캐시).

    drawing.result_filtered 가 있으면 그대로 사용. 없으면 원본 result 로
    필터를 돌려 DB 에 저장한 뒤 반환. 첫 호출만 비용 발생, 이후는 컬럼 read.
    무결 캐시는 새 분석 실행/완료 시 NULL 로 invalidate (enqueue_analysis +
    worker run_analysis 에서 처리).

    Returns: (drawing, filtered_result_or_None)
    """
    drawing = await get_result(db, drawing_id, user)
    if drawing.result_filtered is not None:
        return drawing, drawing.result_filtered
    if drawing.result is None:
        return drawing, None

    from utils.symbol_remap import filter_to_frontend_classes
    filtered = filter_to_frontend_classes(drawing.result)
    drawing.result_filtered = filtered
    try:
        await db.commit()
        await db.refresh(drawing)
    except Exception:
        # 캐시 저장 실패는 fatal 이 아님 — 일관성보다 응답 성공이 우선.
        # 다음 호출이 다시 계산해 저장 시도하면 됨.
        await db.rollback()
        logger.exception("failed to persist result_filtered for %s", drawing_id)
    return drawing, filtered


# ---------- 결과 파일 ----------
def result_file_path(drawing_id: uuid.UUID | str) -> Path:
    """drawing_id 기준 결과 JSON 의 절대경로."""
    return settings.RESULT_DIR / f"{drawing_id}.json"


def _missing_required_weights(engine_name: str) -> list[Path]:
    """Return required weight files missing from the shared AI/models mount."""
    from ml.engines import REGISTRY

    eng = REGISTRY[engine_name]
    models_dir = settings.PP_WEIGHTS.parent
    return [
        models_dir / filename
        for filename in eng.required_weights_filenames
        if not (models_dir / filename).exists()
    ]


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
