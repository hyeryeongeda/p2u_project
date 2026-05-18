"""Celery worker boot — runtime detection + model probe.

Celery 가 worker 프로세스를 fork 한 직후 1회 실행. Web/Flower 컨테이너에는
worker 가 없으므로 시그널이 안 발화 → 모델 로딩도 안 됨 (의도된 분리).
"""
from __future__ import annotations

import logging
import os

from celery.signals import worker_process_init

logger = logging.getLogger(__name__)


@worker_process_init.connect
def _boot_worker(**_) -> None:
    """worker 프로세스 1회 부팅. runtime 감지 → model probe."""
    # FastAPI 가 같은 모듈을 import 할 수 있어 sentinel 환경변수로 가드.
    if os.environ.get("PID_WORKER_BOOTED") == "1":
        return
    os.environ["PID_WORKER_BOOTED"] = "1"

    try:
        from ml import runtime
        rt = runtime.init()
    except Exception:
        logger.exception("runtime init failed (continuing without)")
        rt = None

    try:
        from config import settings
        from ml import model_loader
        device = rt.device if rt else "cpu"
        # 5개 엔진 (precision/baseline/robust/strict/omni) 은 각자 자기 weight 를
        # 첫 task 호출 시 로드한다. 옛 PP_WEIGHTS 는 cpu-fallback 의 단일 worker 가
        # 폴백 추론에 쓰는 경로일 때만 의미 있으므로, 파일이 실제 존재할 때만 probe.
        if settings.PP_WEIGHTS and settings.PP_WEIGHTS.exists():
            model_loader.load(settings.PP_WEIGHTS, device)
    except Exception:
        logger.exception("model probe failed at boot (will retry on first task)")

    # DWG 변환기 가용성 한 번 로깅 (실패해도 raise 안 함 — DWG 분석 시점에 검증)
    try:
        from ml.converters import dwg_to_dxf
        logger.info("dwg2dxf available: %s", dwg_to_dxf.is_available())
    except Exception:
        logger.exception("dwg2dxf availability check failed")
