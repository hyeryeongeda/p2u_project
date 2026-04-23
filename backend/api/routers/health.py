"""Health check endpoints."""
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from ml.model_loader import model_loader
from utils.responses import ok

router = APIRouter()


@router.get("/health", summary="헬스체크")
async def health():
    return ok({"status": "ok"})


@router.get("/health/ready", summary="준비 상태 (모델 로딩 여부)")
async def ready():
    is_ready = (
        model_loader.is_ready()
        if hasattr(model_loader, "is_ready")
        else getattr(model_loader, "is_loaded", True)
    )
    if not is_ready:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": "MODEL_NOT_READY",
                "message": "ML model is not loaded yet",
                "status_code": 503,
            },
        )
    version = getattr(model_loader, "version", None)
    return ok({"status": "ready", "model_version": version})
