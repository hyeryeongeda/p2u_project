"""Celery application instance.

엔진별 worker container 분리 (2026-05-16):
    - 각 엔진마다 worker container 가 자기 전용 큐에서 task 만 소비.
    - Task 1개 (`run_analysis`) 가 routing key 로 5개 큐에 분배.
    - dispatcher 는 inference_service.py 가 engine 이름 → 큐 매핑.

큐 매핑:
    engine_precision   ← worker-gpu-precision
    engine_baseline    ← worker-gpu-baseline
    engine_robust      ← worker-gpu-robust
    engine_strict      ← worker-gpu-strict
    engine_omni        ← worker-gpu-omni

옛 단일 worker 운영 시: 모든 큐를 한 worker 가 listen 하도록 docker-compose.yml 의
worker 가 -Q engine_precision,engine_baseline,engine_robust,engine_strict,engine_omni 로
변경하면 동일 동작.
"""
from celery import Celery
from kombu import Queue

from config import settings

# 엔진명 → 큐명 매핑. inference_service 가 dispatch 시 사용.
# 옛 이름 (v21/pid/v22/v23/yh) alias 는 두지 않음 — queue_for_engine 의 유일한
# 호출자 (inference_service.enqueue_analysis) 는 resolve_engine_name 이 먼저
# REGISTRY 미등록 이름을 ValueError 로 reject 하므로 도달 불가능. 옛 값이 DB
# row 에 남아있을 가능성은 alembic j8a9b0c1d2e3 migration 으로 일괄 정규화.
ENGINE_QUEUES: dict[str, str] = {
    "precision": "engine_precision",
    "baseline":  "engine_baseline",
    "robust":    "engine_robust",
    "strict":    "engine_strict",
    "omni":      "engine_omni",
}


celery_app = Celery(
    "pid_worker",
    broker=settings.RABBITMQ_URL,
    backend=settings.REDIS_URL,
    include=["tasks.example", "tasks.inference", "tasks.health", "tasks.overlay"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Seoul",
    enable_utc=True,
    task_track_started=True,
    result_expires=3600,

    # 엔진별 큐 정의 — 각 worker container 가 자기 큐만 listen.
    task_queues=(
        Queue("engine_precision"),
        Queue("engine_baseline"),
        Queue("engine_robust"),
        Queue("engine_strict"),
        Queue("engine_omni"),
        Queue("celery"),    # 일반 큐 (health, example, overlay)
    ),
    task_default_queue="celery",
    task_default_exchange="celery",
    task_default_routing_key="celery",

    # tasks.inference.run_analysis 는 호출 시점에 큐를 명시 (apply_async queue=...).
    # 따라서 task_routes 는 엔진과 무관한 task 들만.
    task_routes={
        "tasks.health.*":   {"queue": "celery"},
        "tasks.example.*":  {"queue": "celery"},
        "tasks.overlay.*":  {"queue": "celery"},
    },
)


DEFAULT_ENGINE_QUEUE = "engine_precision"


def queue_for_engine(engine_name: str | None) -> str:
    """엔진명 → Celery 큐명.

    - 미지정(None/빈문자) → DEFAULT_ENGINE_QUEUE (precision).
    - 알 수 없는 엔진명 → ValueError raise + 로그.
      (이전엔 omni 로 silent fallback 했는데, omni worker 가 없거나 오타면
       task 가 PROCESSING 상태로 영구 hang 하는 사고가 있었음.)
    """
    if not engine_name:
        return DEFAULT_ENGINE_QUEUE
    q = ENGINE_QUEUES.get(engine_name)
    if q is None:
        import logging
        logging.getLogger(__name__).error(
            "queue_for_engine: unknown engine '%s' — valid=%s",
            engine_name, sorted(ENGINE_QUEUES.keys()),
        )
        raise ValueError(
            f"unknown engine '{engine_name}'. valid: {sorted(ENGINE_QUEUES.keys())}"
        )
    return q
