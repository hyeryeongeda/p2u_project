"""Health check endpoints.

/health         단순 alive 체크 (load balancer 용)
/health/ready   ML 추론 준비 상태 (web 컨테이너 입장 — 로컬에서 확인 가능한 것만)

NOTE: web 컨테이너에는 torch/ultralytics 등 ML 패키지가 안 깔려 있음.
      여기서는 weight 파일 경로 존재만 확인. 진짜 모델 로드 상태는 worker 가
      Redis 에 publish 하거나 Celery `inspect().ping()` 으로 별도 확인 (추후 PR).
"""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from config import settings
from utils.responses import ok

router = APIRouter()


@router.get("/health", summary="헬스체크")
async def health():
    return ok({"status": "ok"})


def _weight_status() -> dict:
    """worker 가 mount 한 weight 파일 가용성. web 컨테이너는 mount 안 했어도
    docker-compose 에서 backend/models 가 전체 공유되므로 path 만 체크."""
    p = settings.PP_WEIGHTS
    if not p.exists():
        return {"available": False, "path": str(p), "reason": "file_missing"}
    return {
        "available": True,
        "path": str(p),
        "name": p.name,
        "size_mb": round(p.stat().st_size / (1024 * 1024), 1),
    }


def _converter_status() -> dict:
    """DWG → DXF 변환기 가용성. PATH 에 있는지만 확인 (실제 동작은 worker 가)."""
    bin_name = settings.LIBREDWG_BIN
    found = shutil.which(bin_name) or (
        bin_name if Path(bin_name).is_absolute() and Path(bin_name).is_file() else None
    )
    return {
        "available": found is not None,
        "binary": found or bin_name,
    }


@router.get("/health/ready", summary="준비 상태 (모델/변환기 가용성)")
async def ready():
    weight = _weight_status()
    if not weight["available"]:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": "MODEL_NOT_READY",
                "message": f"weight not found: {weight['path']}",
                "status_code": 503,
                "details": [{"weight": weight}],
            },
        )

    converter = _converter_status()
    return ok(
        {
            "status": "ready",
            "weight": weight,
            "dwg_converter": converter,
        },
        # DWG 변환기 부재는 ready 자체를 막지 않음 — DWG 가 아닌 입력은 정상 처리.
    )
