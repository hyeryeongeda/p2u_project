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

from config import settings
from models.drawing import Drawing, DrawingStatus
from models.user import User, UserRole
from utils.exceptions import (
    AnalysisInProgressConflict,
    DrawingNoAlreadyExists,
    FileTooLarge,
    NotFound,
    ResourceForbidden,
    UnsupportedFormat,
)

_EXT_TO_FORMAT = {
    ".pdf": "PDF",
    ".png": "PNG",
    ".jpg": "JPG",
    ".jpeg": "JPG",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".dwg": "DWG",
}


def ensure_owner_or_admin(drawing: Drawing, user: User, action: str = "access") -> None:
    if user.role == UserRole.ADMIN:
        return
    if drawing.user_id != user.id:
        msg_map = {
            "access": "You can only access your own drawings",
            "run": "You can only run analysis on your own drawings",
            "delete": "You can only delete your own drawings",
        }
        raise ResourceForbidden(msg_map.get(action, msg_map["access"]))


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
) -> Drawing:
    # 1) 확장자 검증
    original = file.filename or ""
    ext = Path(original).suffix.lower()
    if ext not in _EXT_TO_FORMAT:
        raise UnsupportedFormat(ext or "(none)")

    # 2) 파일 내용 읽고 크기 검증
    content = await file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise FileTooLarge(f"File too large (max {settings.MAX_UPLOAD_SIZE_MB}MB)")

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
        input_format=_EXT_TO_FORMAT[ext],
        size_bytes=len(content),
        pipeline_route=pipeline_route,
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
    status: DrawingStatus | None,
    pipeline_route: str | None,
    input_format: str | None,
    from_date: date | None,
    to_date: date | None,
    skip: int,
    limit: int,
) -> tuple[list[Drawing], int]:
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

    base = select(Drawing).where(and_(*conds))
    total = (await db.scalar(select(func.count()).select_from(base.subquery()))) or 0
    result = await db.scalars(
        base.order_by(Drawing.created_at.desc()).offset(skip).limit(limit)
    )
    items = list(result)
    return items, total


async def get_drawing_detail(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> Drawing:
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner_or_admin(drawing, user, action="access")
    return drawing


async def delete_drawing(
    db: AsyncSession, drawing_id: uuid.UUID, user: User
) -> None:
    drawing = await get_drawing_or_404(db, drawing_id)
    ensure_owner_or_admin(drawing, user, action="delete")

    if drawing.status == DrawingStatus.PROCESSING:
        raise AnalysisInProgressConflict()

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
