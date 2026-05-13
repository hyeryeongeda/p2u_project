"""Health check endpoints.

/health         단순 alive 체크 (load balancer 용)
/health/ready   ML 추론 준비 상태

- weights: api 컨테이너에도 AI/models 가 read-only mount 되어 있어 파일
           존재/크기는 직접 stat 가능. 엔진 레지스트리 순회로 다중 노출.
- dwg_converter: api 컨테이너엔 LibreDWG 미설치 (Dockerfile.web 의도된 분리).
                 Celery `tasks.health.probe` 로 worker 에 위임해 실제 가용성 회신.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from config import settings
from utils.responses import ok

router = APIRouter()


@router.get("/health", summary="헬스체크")
async def health():
    return ok({"status": "ok"})


def _weights_status() -> dict:
    """엔진 레지스트리의 각 엔진별 weight 파일 가용성.

    모델 디렉터리는 settings.PP_WEIGHTS 의 부모. 각 엔진의 weights_filenames 를
    그 아래에서 파일별로 stat. 필수 weight 가 모두 있는 엔진이 하나라도 있으면 ready=True.
    """
    from ml.engines import REGISTRY, DEFAULT_ENGINE

    models_dir = settings.PP_WEIGHTS.parent
    items: list[dict] = []
    any_available = False
    for eng in REGISTRY.values():
        required = set(eng.required_weights_filenames)
        files: list[dict] = []
        for filename in eng.weights_filenames:
            p = models_dir / filename
            exists = p.exists()
            file_info: dict = {
                "name": filename,
                "path": str(p),
                "required": filename in required,
                "available": exists,
            }
            if exists:
                file_info["size_mb"] = round(p.stat().st_size / (1024 * 1024), 1)
            else:
                file_info["reason"] = "file_missing"
            files.append(file_info)

        required_available = all(
            file_info["available"]
            for file_info in files
            if file_info["required"]
        )
        any_available = any_available or required_available
        info: dict = {
            "engine": eng.name,
            "weights": eng.weights_filename,
            "weight_files": files,
            "available": required_available,
            "default": eng.name == DEFAULT_ENGINE,
        }
        items.append(info)

    return {"available": any_available, "models_dir": str(models_dir), "engines": items}


def _converter_status_sync(
    ping_timeout: float = 1.0, probe_timeout: float = 1.5,
) -> dict:
    """worker 에 Celery 로 dwg2dxf 가용성 질의. 짧은 timeout 으로 health 응답 지연 방지.

    실패 케이스:
        - broker 다운 → OperationalError
        - worker 없음 → ping 빈 응답
        - worker 응답 지연 → CeleryTimeoutError
    어느 경우든 available=False + reason 으로 반환 (ready 자체는 막지 않음).
    """
    try:
        from celery.exceptions import TimeoutError as CeleryTimeoutError
        from kombu.exceptions import OperationalError

        from celery_app import celery_app
    except Exception as e:  # noqa: BLE001 — import 실패는 환경 문제
        return {"available": False, "binary": settings.LIBREDWG_BIN,
                "reason": f"celery_import_failed: {e!r}"}

    try:
        replies = celery_app.control.ping(timeout=ping_timeout)
        if not replies:
            return {"available": False, "binary": settings.LIBREDWG_BIN,
                    "reason": "no_worker_online"}

        async_result = celery_app.send_task("tasks.health.probe")
        try:
            info = async_result.get(timeout=probe_timeout, disable_sync_subtasks=False)
        finally:
            async_result.forget()
    except OperationalError as e:
        return {"available": False, "binary": settings.LIBREDWG_BIN,
                "reason": f"broker_unreachable: {e!r}"}
    except CeleryTimeoutError:
        return {"available": False, "binary": settings.LIBREDWG_BIN,
                "reason": f"worker_probe_timeout_{probe_timeout}s"}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "binary": settings.LIBREDWG_BIN,
                "reason": f"probe_failed: {e!r}"}

    conv = dict(info.get("dwg_converter") or {})
    conv["checked_via"] = f"celery@{info.get('worker', '?')}"
    return conv


@router.get("/health/ready", summary="준비 상태 (모델/변환기 가용성)")
async def ready():
    weights = _weights_status()
    if not weights["available"]:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": "MODEL_NOT_READY",
                "message": f"no engine weight available under {weights['models_dir']}",
                "status_code": 503,
                "details": [{"weights": weights}],
            },
        )

    converter = await asyncio.to_thread(_converter_status_sync)
    return ok(
        {
            "status": "ready",
            "weights": weights,
            "dwg_converter": converter,
        },
        # DWG 변환기 부재는 ready 자체를 막지 않음 — DWG 가 아닌 입력은 정상 처리.
    )
