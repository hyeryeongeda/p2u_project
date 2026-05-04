"""Drawing endpoints (async)."""
import uuid
from datetime import date
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from dependencies.auth import get_current_user
from models.drawing import DrawingStatus
from models.user import User
from schemas.drawing import (
    DrawingDetailResponse,
    DrawingListItem,
    DrawingResultResponse,
    DrawingStatusResponse,
    DrawingUploadResponse,
    RunAnalysisRequest,
    RunAnalysisResponse,
)
from schemas.grant import GrantCreateRequest, GrantListItem, GrantResponse
from services import access_grant_service, drawing_service, inference_service
from utils.exceptions import NotFound
from utils.responses import no_content, ok

router = APIRouter()


# ---------- 업로드 ----------
@router.post("/upload", summary="도면 업로드")
async def upload(
    file: UploadFile = File(...),
    drawing_no: str | None = Form(default=None, max_length=50),
    pipeline_route: str | None = Form(default=None, max_length=10),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing = await drawing_service.upload_drawing(
        db, current_user, file, drawing_no, pipeline_route
    )
    data = DrawingUploadResponse.model_validate(drawing).model_dump(mode="json")
    return ok(data, message="File uploaded", status_code=status.HTTP_201_CREATED)


# ---------- 분석 실행 ----------
@router.post("/{drawing_id}/run", summary="분석 실행 (큐 적재)")
async def run_analysis(
    drawing_id: uuid.UUID,
    payload: RunAnalysisRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing = await inference_service.enqueue_analysis(
        db,
        drawing_id,
        current_user,
        payload or RunAnalysisRequest(),
    )
    data = RunAnalysisResponse.model_validate(drawing).model_dump(mode="json")
    return ok(data, message="Analysis queued", status_code=status.HTTP_202_ACCEPTED)


# ---------- 상태 ----------
@router.get("/{drawing_id}/status", summary="진행 상태 조회")
async def analysis_status(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing, progress = await inference_service.get_status(db, drawing_id, current_user)
    data = DrawingStatusResponse.model_validate(drawing).model_dump(mode="json")
    data["progress"] = progress
    return ok(data)


# ---------- 결과 ----------
@router.get("/{drawing_id}/result", summary="분석 결과 조회")
async def analysis_result(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing = await inference_service.get_result(db, drawing_id, current_user)
    data = DrawingResultResponse.model_validate(drawing).model_dump(mode="json")
    return ok(data)


# ---------- 결과 JSON 파일 다운로드 ----------
@router.get("/{drawing_id}/result/download", summary="분석 결과 JSON 파일 다운로드")
async def download_result(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # 권한/완료 여부 검증 (가시성 + status==COMPLETED)
    drawing = await inference_service.get_result(db, drawing_id, current_user)
    # 파일이 없으면 DB의 result 값으로 즉시 생성 (self-healing)
    try:
        path = await inference_service.ensure_result_file(drawing)
    except FileNotFoundError as e:
        raise NotFound(str(e))
    return FileResponse(
        path,
        media_type="application/json",
        filename=f"{drawing.drawing_no}.json",
    )


# ---------- 목록 ----------
@router.get("", summary="도면 목록")
async def list_drawings(
    scope: str = Query(
        default="mine",
        pattern="^(mine|visible)$",
        description="mine: 본인 소유만 / visible: 가시 권한 있는 모든 도면",
    ),
    status: DrawingStatus | None = None,
    pipeline_route: str | None = None,
    input_format: str | None = None,
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await drawing_service.list_my_drawings(
        db,
        current_user,
        scope=scope,
        status=status,
        pipeline_route=pipeline_route,
        input_format=input_format,
        from_date=from_date,
        to_date=to_date,
        skip=skip,
        limit=limit,
    )
    return ok(
        {
            "items": [
                DrawingListItem.model_validate(d).model_dump(mode="json")
                for d in items
            ],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )


# ---------- 상세 ----------
@router.get("/{drawing_id}", summary="도면 상세 (메타)")
async def get_drawing(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing = await drawing_service.get_drawing_detail(db, drawing_id, current_user)
    data = DrawingDetailResponse.model_validate(drawing).model_dump(mode="json")
    return ok(data)


# ---------- 파일 다운로드 (명세 외 보너스: 있으면 유용) ----------
@router.get("/{drawing_id}/file", summary="도면 원본 파일 다운로드")
async def download_file(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing = await drawing_service.get_drawing_detail(db, drawing_id, current_user)
    path = Path(drawing.source_file)
    if not path.exists():
        raise NotFound("File no longer exists on disk")
    return FileResponse(
        path,
        filename=f"{drawing.drawing_no}{path.suffix}",
    )


# ---------- 삭제 ----------
@router.delete("/{drawing_id}", summary="도면 삭제 (hard delete)")
async def delete_drawing(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await drawing_service.delete_drawing(db, drawing_id, current_user)
    return no_content()


# ---------- 도면 권한 부여(grant) ----------
@router.post(
    "/{drawing_id}/grants",
    summary="도면 공유 요청 (owner/admin)",
    status_code=status.HTTP_201_CREATED,
)
async def request_grant(
    drawing_id: uuid.UUID,
    payload: GrantCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    grant = await access_grant_service.request_grant(
        db,
        current_user,
        drawing_id,
        grantee_user_id=payload.grantee_user_id,
        explicit_expires_at=payload.expires_at,
        duration_days=payload.duration_days,
    )
    data = GrantResponse.model_validate(grant).model_dump(mode="json")
    msg = (
        "Grant auto-approved"
        if grant.status.value == "APPROVED"
        else "Grant request created"
    )
    return ok(data, message=msg, status_code=status.HTTP_201_CREATED)


@router.get("/{drawing_id}/grants", summary="도면별 grant 목록 (owner/admin)")
async def list_drawing_grants(
    drawing_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items, total = await access_grant_service.list_for_drawing(
        db, current_user, drawing_id, skip=skip, limit=limit
    )
    return ok(
        {
            "items": [
                GrantListItem.model_validate(g).model_dump(mode="json") for g in items
            ],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    )
