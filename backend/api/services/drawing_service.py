"""Drawing 업무 로직: 업로드, 목록, 상세, 삭제 (async)."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import date, datetime, time, timezone
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from config import settings
from models.drawing import Drawing, DrawingStatus
from models.user import User
from utils.exceptions import (
    AnalysisInProgressConflict,
    CorruptUpload,
    DrawingNoAlreadyExists,
    FileTooLarge,
    NotCancellable,
    NotFound,
    ResourceForbidden,
    UnsupportedFormat,
)

def _validate_pdf_bytes(content: bytes) -> None:
    """업로드된 PDF 바이트가 온전한지 검사.

    - %PDF- 헤더 없음 → PDF 가 아닌 파일
    - %%EOF 마커 없음 → 업로드 중 잘렸거나 생성 실패
    Acrobat/RFC 32000 기준: %%EOF 는 파일 끝 1 KiB 이내에 있어야 함.
    """
    if not content.startswith(b"%PDF-"):
        raise CorruptUpload("uploaded file is not a valid PDF (missing %PDF- header)")
    if b"%%EOF" not in content[-1024:]:
        raise CorruptUpload(
            "uploaded PDF is truncated or corrupt (%%EOF marker not found near end of file)"
        )


_EXT_TO_FORMAT = {
    ".pdf": "PDF",
    ".png": "PNG",
    ".jpg": "JPG",
    ".jpeg": "JPG",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".dxf": "DXF",
    ".dwg": "DWG",
}


def ensure_owner(drawing: Drawing, user: User, action: str = "access") -> None:
    """소유자만 통과. 분석 실행/삭제 등 owner 전용 작업에 사용.

    ADMIN 우회는 제거됨 (ADMIN 은 도면 영역 미관여 정책).
    NOTE: 단순 조회는 ensure_can_view 사용 (매니저/grant 도 통과).
    """
    if drawing.user_id != user.id:
        msg_map = {
            "access": "You can only access your own drawings",
            "run": "You can only run analysis on your own drawings",
            "delete": "You can only delete your own drawings",
        }
        raise ResourceForbidden(msg_map.get(action, msg_map["access"]))


# 하위 호환 alias — 기존 호출자가 한 곳이라도 남아있으면 참조 깨짐 방지.
# 신규 코드는 ensure_owner 사용 권장.
ensure_owner_or_admin = ensure_owner


async def ensure_can_view(
    db: AsyncSession, drawing: Drawing, user: User
) -> None:
    """가시성 통합 가드: owner/admin/manager-of-owner-dept/grantee.

    permission_service.can_view_drawing 의 라우터 친화적 래퍼.
    """
    # local import 로 service 패키지 순환 의존 회피
    from services import permission_service

    if await permission_service.can_view_drawing(db, user, drawing):
        return
    raise ResourceForbidden("You do not have permission to view this drawing")


async def get_drawing_or_404(db: AsyncSession, drawing_id: uuid.UUID) -> Drawing:
    drawing = await db.get(Drawing, drawing_id)
    if drawing is None:
        raise NotFound("Drawing not found")
    return drawing


async def _generate_drawing_no(db: AsyncSession) -> str:
    """drawing_no 미입력 시 자동 생성: DWG-{YYYY}-{NNNN}."""
    year = datetime.now(timezone.utc).year
    prefix = f"DWG-{year}-"
    last = await db.scalar(
        select(Drawing.drawing_no)
        .where(Drawing.drawing_no.like(f"{prefix}%"))
        .order_by(Drawing.drawing_no.desc())
        .limit(1)
    )
    next_seq = 1
    if last:
        try:
            next_seq = int(last.split("-")[-1]) + 1
        except (ValueError, IndexError):
            next_seq = 1
    return f"{prefix}{next_seq:04d}"


async def upload_drawing(
    db: AsyncSession,
    user: User,
    file: UploadFile,
    drawing_no: str | None,
    pipeline_route: str | None,
    engine: str | None = None,
    original_filename: str | None = None,
) -> Drawing:
    # 1) 확장자 검증
    original = file.filename or ""
    display_filename = (original_filename or original or "").strip()
    if display_filename:
        display_filename = Path(display_filename).name[:255]
    ext = Path(original).suffix.lower()
    if ext not in _EXT_TO_FORMAT:
        raise UnsupportedFormat(ext or "(none)")

    # 1.5) engine 결정/검증 — DXF/DWG 는 명시가 없으면 vector PID 엔진으로 저장.
    input_format = _EXT_TO_FORMAT[ext]
    if engine is not None:
        engine = engine.strip() or None
    from ml.engines import DEFAULT_ENGINE, REGISTRY, resolve_engine_name
    try:
        effective_engine = resolve_engine_name(engine, input_format)
    except ValueError:
        raise UnsupportedFormat(
            f"unknown engine: {engine!r} (available: {sorted(REGISTRY)})"
        )
    eng = REGISTRY.get(effective_engine)
    if eng is None:
        raise UnsupportedFormat(
            f"unknown engine: {effective_engine!r} (available: {sorted(REGISTRY)})"
        )
    if not eng.supports(input_format):
        raise UnsupportedFormat(
            f"engine={effective_engine!r} does not support input_format={input_format!r} "
            f"(supported: {sorted(eng.supported_inputs)})"
        )
    # Raster/PDF/image 기본값(v21)은 기존 API 응답 호환을 위해 NULL 로 둔다.
    # DXF/DWG 는 어떤 파이프라인을 탔는지 명확히 보이도록 pid 를 저장한다.
    if engine is None and effective_engine != DEFAULT_ENGINE:
        engine = effective_engine

    # 2) 파일 내용 읽고 크기 검증
    content = await file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise FileTooLarge(f"File too large (max {settings.MAX_UPLOAD_SIZE_MB}MB)")

    # 2.5) PDF 무결성 검사 — 잘린 파일이 저장되는 것을 조기에 차단
    if ext == ".pdf":
        _validate_pdf_bytes(content)

    # 3) drawing_no 결정 및 중복 검사
    if drawing_no:
        drawing_no = drawing_no.strip()
        exists = await db.scalar(
            select(Drawing.id).where(Drawing.drawing_no == drawing_no)
        )
        if exists:
            raise DrawingNoAlreadyExists(drawing_no)
    else:
        drawing_no = await _generate_drawing_no(db)

    # 4) 파일 저장 (blocking I/O는 threadpool로)
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    new_id = uuid.uuid4()
    stored_filename = f"{new_id}{ext}"
    file_path = settings.UPLOAD_DIR / stored_filename
    await asyncio.to_thread(file_path.write_bytes, content)

    # 5) DB insert
    drawing = Drawing(
        id=new_id,
        user_id=user.id,
        drawing_no=drawing_no,
        source_file=str(file_path),
        original_filename=display_filename or None,
        input_format=input_format,
        size_bytes=len(content),
        pipeline_route=pipeline_route,
        engine=engine,
        status=DrawingStatus.UPLOADED,
    )
    db.add(drawing)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        # race: 다른 요청이 같은 drawing_no로 먼저 insert한 경우
        if await db.scalar(
            select(Drawing.id).where(Drawing.drawing_no == drawing_no)
        ):
            # 저장한 파일 정리
            try:
                await asyncio.to_thread(file_path.unlink)
            except FileNotFoundError:
                pass
            raise DrawingNoAlreadyExists(drawing_no)
        raise
    await db.refresh(drawing)
    return drawing


async def list_my_drawings(
    db: AsyncSession,
    user: User,
    *,
    scope: str = "mine",
    status: DrawingStatus | None,
    pipeline_route: str | None,
    input_format: str | None,
    from_date: date | None,
    to_date: date | None,
    skip: int,
    limit: int,
) -> tuple[list[Drawing], int]:
    """도면 목록.

    scope:
      - 'mine'    : 본인 소유 도면만 (기존 동작)
      - 'visible' : 가시성 규칙으로 보이는 모든 도면 (소유 + 매니저권 + grant)
    """
    from services import permission_service

    if scope == "visible":
        vis = await permission_service.visible_drawing_filter(db, user)
        conds = [] if vis is None else [vis]
    else:
        conds = [Drawing.user_id == user.id]

    if status is not None:
        conds.append(Drawing.status == status)
    if pipeline_route is not None:
        conds.append(Drawing.pipeline_route == pipeline_route)
    if input_format is not None:
        conds.append(Drawing.input_format == input_format.upper())
    if from_date is not None:
        conds.append(
            Drawing.created_at >= datetime.combine(from_date, time.min, timezone.utc)
        )
    if to_date is not None:
        conds.append(
            Drawing.created_at <= datetime.combine(to_date, time.max, timezone.utc)
        )

    base = select(Drawing)
    if conds:
        base = base.where(and_(*conds))
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.options(selectinload(Drawing.owner))
        .order_by(Drawing.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    items = list(result)
    return items, total


async def get_drawing_detail(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    await ensure_can_view(db, drawing, user)
    return drawing


async def update_drawing_title(
    db: AsyncSession, drawing_id: uuid.UUID, user: User, title: str
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner(drawing, user, action="update")

    clean_title = title.strip()
    suffix = Path(drawing.original_filename or drawing.source_file).suffix
    drawing.original_filename = f"{clean_title}{suffix}" if suffix else clean_title

    await db.commit()
    await db.refresh(drawing)
    return drawing


async def delete_drawing(
    db: AsyncSession,
    drawing_id: uuid.UUID,
    user: User,
    *,
    force: bool = False,
) -> None:
    """도면 hard delete.

    - force=False(기본): PROCESSING 이면 409 (`AnalysisInProgressConflict`).
    - force=True       : PROCESSING 이어도 worker 작업을 revoke 한 뒤 삭제.

    CANCELED/COMPLETED/FAILED/UPLOADED 는 force 여부와 무관하게 삭제 가능.
    """
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner(drawing, user, action="delete")

    if drawing.status == DrawingStatus.PROCESSING:
        if not force:
            raise AnalysisInProgressConflict()
        # force=True 경로: worker 작업을 먼저 끊는다. revoke 가 실패해도 진행 —
        # row 삭제 후 worker 가 뒤늦게 commit 을 시도하면 SQLAlchemy 가 not-found 로
        # 무시한다 (worker 측 `db.get` 가드 참고).
        _revoke_celery_task(drawing.celery_task_id)

    # 파일 먼저 삭제 시도 (blocking I/O는 threadpool로)
    # 1) 원본 도면 파일
    try:
        await asyncio.to_thread(os.remove, drawing.source_file)
    except FileNotFoundError:
        pass

    # 2) 결과 JSON 파일 (있으면)
    result_path = settings.RESULT_DIR / f"{drawing.id}.json"
    try:
        await asyncio.to_thread(os.remove, result_path)
    except FileNotFoundError:
        pass

    await db.delete(drawing)
    await db.commit()


# ---------- Cancel ----------
# UPLOADED 는 아직 worker 에 안 들어갔지만, FE 가 "큐 직전" 상태에서도 취소하고 싶을 수 있어
# 함께 허용한다. COMPLETED/FAILED/CANCELED 는 종료 상태이므로 거부.
_CANCELLABLE_STATUSES = {DrawingStatus.UPLOADED, DrawingStatus.PROCESSING}


def _revoke_celery_task(task_id: str | None) -> None:
    """Celery 작업 revoke. broker 미가용/실패해도 호출자 흐름은 계속 진행.

    task_id 가 없으면 (구버전 row, dispatch 실패 등) no-op.
    SIGTERM 으로 강제 종료 — 우리 worker 는 sync 함수라 graceful 취소 신호를
    체크하는 지점이 없기 때문.
    """
    if not task_id:
        return
    try:
        from celery_app import celery_app
        celery_app.control.revoke(task_id, terminate=True, signal="SIGTERM")
    except Exception:  # pragma: no cover - broker 일시 장애
        import logging
        logging.getLogger(__name__).exception(
            "celery revoke failed for task_id=%s", task_id
        )


async def cancel_drawing(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> Drawing:
    """분석 작업 취소. row 는 남기고 status 를 CANCELED 로 전이.

    - UPLOADED/PROCESSING 만 취소 가능 (그 외 409 NOT_CANCELLABLE).
    - PROCESSING 이면 Celery task revoke 시도 (실패해도 status 전이는 진행).
    - 진행률(progress) 키도 정리 — UI 잔존 표시 방지.
    """
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner(drawing, user, action="delete")  # 취소는 owner 전용

    if drawing.status not in _CANCELLABLE_STATUSES:
        raise NotCancellable(drawing.status.value)

    if drawing.status == DrawingStatus.PROCESSING:
        _revoke_celery_task(drawing.celery_task_id)

    drawing.status = DrawingStatus.CANCELED
    # 취소 시 result 캐시 무효화 — PROCESSING 도중에 끊긴 경우 result/result_filtered
    # 가 부분 또는 잘못된 상태일 수 있음. 재실행 후 fresh 계산 보장.
    drawing.result = None
    drawing.result_filtered = None
    await db.commit()
    await db.refresh(drawing)

    # 진행률 잔존 방지 (best-effort)
    try:
        from utils.progress import clear_progress
        await clear_progress(drawing.id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "clear_progress failed for %s", drawing.id
        )

    return drawing
