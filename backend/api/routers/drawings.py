"""Drawing endpoints (async)."""
import uuid
from datetime import date, datetime
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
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
    DrawingResultMetaResponse,
    DrawingResultResponse,
    DrawingStatusResponse,
    DrawingUpdateRequest,
    DrawingUploadResponse,
    EngineInfo,
    RunAnalysisRequest,
    RunAnalysisResponse,
)
from schemas.grant import GrantCreateRequest, GrantListItem, GrantResponse
from schemas.department import DepartmentBriefResponse
from schemas.user import UserSearchItem
from services import (
    access_grant_service,
    drawing_service,
    inference_service,
    overlay_service,
)
from utils.exceptions import NotFound
from utils.responses import no_content, ok

router = APIRouter()


# ---------- 엔진 메타 (호환성 매트릭스) ----------
@router.get("/engines", summary="추론 엔진 목록 / input_format 호환 매트릭스")
async def list_inference_engines():
    """프론트가 업로드 화면에서 input_format 별로 선택 가능한 engine 을 노출하기 위함.

    `default=true` 인 엔진이 사용자가 선택 안 했을 때의 fallback.
    """
    from ml.engines import list_engines
    items = [EngineInfo(**e).model_dump(mode="json") for e in list_engines()]
    return ok({"items": items, "total": len(items)})


@router.patch("/{drawing_id}", summary="도면 이름 수정")
async def update_drawing(
    drawing_id: uuid.UUID,
    payload: DrawingUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing = await drawing_service.update_drawing_title(
        db,
        drawing_id,
        current_user,
        payload.title,
    )
    data = DrawingDetailResponse.model_validate(drawing).model_dump(mode="json")
    return ok(data, message="Drawing updated")


# ---------- 업로드 ----------
@router.post("/upload", summary="도면 업로드")
async def upload(
    file: UploadFile = File(...),
    drawing_no: str | None = Form(default=None, max_length=50),
    original_filename: str | None = Form(default=None, max_length=255),
    pipeline_route: str | None = Form(default=None, max_length=10),
    engine: str | None = Form(default=None, max_length=20,
                              description="추론 엔진 id (e.g. v21/pid). 미지정 시 dispatcher default."),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    drawing = await drawing_service.upload_drawing(
        db, current_user, file, drawing_no, pipeline_route, engine, original_filename,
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
    drawing, progress, detail = await inference_service.get_status(db, drawing_id, current_user)
    data = DrawingStatusResponse.model_validate(drawing).model_dump(mode="json")
    data["progress"] = progress
    data["progress_detail"] = detail
    return ok(data)


# ---------- 결과 (필터링: 프론트 10-class only) ----------
@router.get(
    "/{drawing_id}/result",
    summary="분석 결과 조회 (프론트 10-class 필터링)",
)
async def analysis_result(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """프론트가 표시하는 10-class 심볼만 남기고 비허용 심볼을 제거한 결과.

    비허용 심볼을 통과하는 연결은 BFS 로 재배선해 양 끝 10-class 노드 사이를
    직접 잇는다 (예: ``tank ─ other ─ valve → tank ─ valve``).
    원본 전체 결과가 필요하면 ``/result/raw`` 사용.

    필터링 결과는 ``drawings.result_filtered`` 에 캐시 — 첫 호출만 계산하고
    이후는 컬럼 값을 그대로 반환 (새 분석 시 자동 invalidate).
    """
    drawing, filtered = await inference_service.get_filtered_result_payload(
        db, drawing_id, current_user,
    )
    data = DrawingResultResponse.model_validate(drawing).model_dump(mode="json")
    data["result"] = filtered
    return ok(data)


# ---------- 결과 (원본: 엔진이 검출한 모든 심볼) ----------
@router.get(
    "/{drawing_id}/result/raw",
    summary="분석 결과 조회 (필터링 없이 엔진 원본)",
)
async def analysis_result_raw(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """엔진이 검출한 모든 심볼/연결을 그대로 반환 (10-class 필터 미적용).

    프론트가 자체 분류/디버깅용으로 비허용 클래스도 보고 싶을 때 사용.
    """
    drawing = await inference_service.get_result(db, drawing_id, current_user)
    data = DrawingResultResponse.model_validate(drawing).model_dump(mode="json")
    return ok(data)


# ---------- 결과 메타만 ----------
@router.get("/{drawing_id}/result/meta", summary="분석 결과 메타만 조회 (페이로드 절약)")
async def analysis_result_meta(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """nodes/edges 본문 제외, `result._meta` 만 반환.

    여러 도면의 모델/엔진/통계만 빠르게 비교하거나, 큰 도면 (수만 nodes/edges) 에서
    상세 진입 전 메타만 미리 본 뒤 detail call 결정할 때 사용.
    """
    drawing = await inference_service.get_result(db, drawing_id, current_user)
    meta = (drawing.result or {}).get("_meta") if drawing.result else None
    payload = DrawingResultMetaResponse(
        id=drawing.id,
        drawing_no=drawing.drawing_no,
        engine=drawing.engine,
        status=drawing.status,
        parsed_at=drawing.parsed_at,
        meta=meta,
    ).model_dump(mode="json")
    return ok(payload)


# ---------- 결과 오버레이 이미지 ----------
@router.get(
    "/{drawing_id}/result/overlay",
    summary="분석 결과 오버레이 이미지 (원본 + nodes/edges JPG)",
)
async def result_overlay(
    drawing_id: uuid.UUID,
    line_width: int = Query(3, ge=1, le=20, description="박스/라인 두께(px)"),
    font_size: int = Query(14, ge=6, le=64, description="라벨 폰트 크기(px)"),
    labels: bool = Query(True, description="심볼 라벨 텍스트 표시 여부"),
    force: bool = Query(False, description="캐시 무시 재생성"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """원본 도면 위에 분석 결과(nodes/edges) 를 오버레이한 JPG 를 반환.

    - 지원 포맷: PDF (벡터/이미지) / PNG / JPG / JPEG / TIF / TIFF / DXF / DWG.
      raster 포맷은 web 컨테이너가 직접 렌더 (fitz/Pillow).
      DXF/DWG 는 분석 직후 worker 가 미리 캐시; 캐시 미스/force 시 Celery
      `tasks.overlay.build` 로 worker 에 위임해 생성.
    - 분석 미완료(COMPLETED 아님) 면 404 (RESULT_NOT_READY).
    - 결과는 DB(BYTEA) + 디스크에 dual-write 캐시 (`{drawing_id}_overlay.jpg`);
      `force=true` 로 재생성.
    - worker 부재/타임아웃 등으로 DXF/DWG 생성을 못 하면 415 (OVERLAY_UNAVAILABLE).
    """
    drawing, path = await overlay_service.generate_overlay(
        db,
        drawing_id,
        current_user,
        line_width=line_width,
        font_size=font_size,
        labels=labels,
        force=force,
    )
    return FileResponse(
        path,
        media_type="image/jpeg",
        filename=f"{drawing.drawing_no}_overlay.jpg",
    )


# ---------- 결과 JSON 파일 다운로드 (필터링) ----------
@router.get(
    "/{drawing_id}/result/download",
    summary="분석 결과 JSON 파일 다운로드 (10-class 필터링)",
)
async def download_result(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """필터링된(10-class 화이트리스트) 결과 JSON 을 직렬화해 반환.

    ``drawings.result_filtered`` 캐시 사용 (첫 호출 시 lazy 생성).
    /result 응답과 동일한 데이터. 원본 전체 JSON 은 ``/result/raw/download`` 사용.
    """
    import json
    from fastapi.responses import Response

    drawing, filtered = await inference_service.get_filtered_result_payload(
        db, drawing_id, current_user,
    )
    if filtered is None or drawing.parsed_at is None:
        raise NotFound(
            f"Drawing {drawing.id} has no result/parsed_at to materialize"
        )
    payload = {
        "drawing_id": str(drawing.id),
        "parsed_at": drawing.parsed_at.isoformat(),
        "result": filtered,
    }
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        content=body,
        media_type="application/json",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{drawing.drawing_no}.json"'
            ),
        },
    )


# ---------- 결과 JSON 파일 다운로드 (원본) ----------
@router.get(
    "/{drawing_id}/result/raw/download",
    summary="분석 결과 JSON 파일 다운로드 (필터링 없이 엔진 원본)",
)
async def download_result_raw(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """필터링 없이 엔진 원본 결과 JSON 을 그대로 반환.

    가능하면 디스크에 저장된 원본 파일을 streaming. 없으면 DB 의 result 값으로
    즉시 self-heal 후 반환 (/result/raw 와 동일 데이터, 파일 형태).
    """
    drawing = await inference_service.get_result(db, drawing_id, current_user)
    try:
        path = await inference_service.ensure_result_file(drawing)
    except FileNotFoundError as e:
        raise NotFound(str(e))
    return FileResponse(
        path,
        media_type="application/json",
        filename=f"{drawing.drawing_no}_raw.json",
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
                DrawingListItem.model_validate(d).model_copy(
                    update={"owner_name": d.owner.name if d.owner else None}
                ).model_dump(mode="json")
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
    _MEDIA_TYPES = {
        ".pdf":  "application/pdf",
        ".png":  "image/png",
        ".jpg":  "image/jpeg",
        ".jpeg": "image/jpeg",
        ".tif":  "image/tiff",
        ".tiff": "image/tiff",
        ".dxf":  "application/dxf",
        ".dwg":  "application/acad",
    }
    media_type = _MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(
        path,
        media_type=media_type,
        filename=f"{drawing.drawing_no}{path.suffix}",
        headers={"Content-Length": str(path.stat().st_size)},
    )


# ---------- 취소 ----------
@router.post(
    "/{drawing_id}/cancel",
    summary="분석 취소 (status=CANCELED 로 전이, row 유지)",
)
async def cancel_analysis(
    drawing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """진행 중 분석 작업을 취소.

    - UPLOADED/PROCESSING 만 취소 가능. 그 외 상태는 409 (`NOT_CANCELLABLE`).
    - PROCESSING 인 경우 Celery worker 작업을 revoke(SIGTERM) 한 뒤 status 전이.
    - row 는 남기므로 이후 별도로 `DELETE /drawings/{id}` 로 정리하거나 그대로 둘 수 있음.
    """
    drawing = await drawing_service.cancel_drawing(db, drawing_id, current_user)
    data = DrawingStatusResponse.model_validate(drawing).model_dump(mode="json")
    data["progress"] = 0
    return ok(data, message="Analysis canceled")


# ---------- 삭제 ----------
@router.delete("/{drawing_id}", summary="도면 삭제 (hard delete)")
async def delete_drawing(
    drawing_id: uuid.UUID,
    force: bool = Query(
        False,
        description="True 이면 PROCESSING 도면도 worker 작업을 revoke 한 뒤 삭제",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await drawing_service.delete_drawing(db, drawing_id, current_user, force=force)
    return no_content()


# ---------- 도면 권한 부여(grant) ----------
@router.post(
    "/{drawing_id}/grants",
    summary="도면 공유 요청 (owner)",
    status_code=status.HTTP_201_CREATED,
)
async def request_grant(
    drawing_id: uuid.UUID,
    payload: GrantCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """공유 요청. owner 부서 정책의 share_mode 에 따라 분기.

    응답: 항상 grants 배열.
      - INDIVIDUAL : 1건 (grantee_user_id 가 받음)
      - TEAM       : N건 (owner 부서 ACTIVE 멤버 전원, 본인/이미 active grant 보유자 제외)
        대상이 0명이면 빈 배열.
    """
    grants = await access_grant_service.request_grant(
        db,
        current_user,
        drawing_id,
        grantee_user_id=payload.grantee_user_id,
        explicit_expires_at=payload.expires_at,
        duration_days=payload.duration_days,
    )
    items = [GrantResponse.model_validate(g).model_dump(mode="json") for g in grants]
    auto_approved_count = sum(1 for g in grants if g.status.value == "APPROVED")
    if not grants:
        msg = "No eligible grantees found"
    elif auto_approved_count == len(grants):
        msg = (
            f"{len(grants)} grant(s) auto-approved"
            if len(grants) > 1
            else "Grant auto-approved"
        )
    else:
        msg = (
            f"{len(grants)} grant request(s) created"
            if len(grants) > 1
            else "Grant request created"
        )
    return ok(
        {"items": items, "total": len(items)},
        message=msg,
        status_code=status.HTTP_201_CREATED,
    )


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


@router.get(
    "/{drawing_id}/grants/preview",
    summary="TEAM 공유 미리보기 (owner)",
)
async def preview_team_grant(
    drawing_id: uuid.UUID,
    expires_at: datetime | None = Query(
        default=None,
        description="명시적 만료 시각. 정책 위반 시 422.",
    ),
    duration_days: int | None = Query(
        default=None, ge=1, le=36500,
        description="만료까지 일수. expires_at 과 동시 지정 불가.",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """TEAM 모드 일괄 부여 미리보기.

    응답:
      - items: grant 가 생성될 사용자 목록 (UserSearchItem)
      - total: 위 목록 길이
      - share_mode: owner 부서의 공유 모드 ("INDIVIDUAL" | "TEAM")
        TEAM 이 아니면 items 는 빈 배열 (정책상 일괄 부여 대상 아님).
        프론트는 이 값으로 UI 분기.

    expires_at 결정 cascade (실제 공유 시와 완전 동일):
      1) explicit_expires_at 주어짐         → 그 시각
      2) duration_days 주어짐               → now + duration_days
      3) 둘 다 없음 + 부서 정책에
         default_grant_duration_days 설정   → now + default 값
      4) 위 모두 없음                       → 영구 (None)

    정책 검증 (위반 시 422):
      - candidate <= now + 5분             → GRANT_EXPIRES_TOO_SOON
      - candidate > now + max_grant_duration_days
                                            → GRANT_DURATION_EXCEEDED
      - candidate is None + 정책이 max 만 설정
                                            → GRANT_PERMANENT_DISALLOWED

    이메일은 같은 부서끼리라 항상 평문 (마스킹 없음).
    """
    if expires_at is not None and duration_days is not None:
        raise HTTPException(
            status_code=422,
            detail="Specify either expires_at or duration_days, not both",
        )

    targets, share_mode = await access_grant_service.preview_team_grant_targets(
        db,
        current_user,
        drawing_id,
        explicit_expires_at=expires_at,
        duration_days=duration_days,
    )
    items = [
        UserSearchItem(
            id=u.id,
            login_id=u.login_id,
            login_id_masked=False,
            name=u.name,
            department=(
                DepartmentBriefResponse.model_validate(u.department)
                if u.department is not None
                else None
            ),
        ).model_dump(mode="json")
        for u in targets
    ]
    return ok(
        {
            "items": items,
            "total": len(items),
            "share_mode": share_mode.value,
        }
    )
