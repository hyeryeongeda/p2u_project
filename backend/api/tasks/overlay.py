"""On-demand 오버레이 생성 Celery task (worker 측).

web 컨테이너엔 ezdxf/matplotlib/LibreDWG 가 없으므로 DXF/DWG 원본의 캐시 미스
(또는 force=true) 호출이 들어오면 이 task 가 worker 에서 실행돼 DB+파일캐시를
채워준다. 분석 직후 자동 생성은 `tasks/inference.py` 가 직접
`overlay_service.build_and_persist_overlay_sync` 호출 — 별도 경로.
"""
from __future__ import annotations

import uuid

from celery_app import celery_app


@celery_app.task(name="tasks.overlay.build")
def build_overlay(
    drawing_id: str,
    *,
    line_width: int = 3,
    font_size: int = 14,
    draw_labels: bool = True,
    force: bool = False,
) -> str:
    """drawing_id 에 대해 오버레이를 만들어 DB+파일 dual-write. 성공 시 drawing_id 반환.

    실패는 raise — Celery result backend 로 전파되어 dispatcher 가 인지.
    """
    from database import SessionLocal
    from models.drawing import Drawing
    from services.overlay_service import build_overlay_for_drawing_sync
    from utils.exceptions import NotFound

    drawing_uuid = uuid.UUID(drawing_id)
    db = SessionLocal()
    try:
        drawing = db.get(Drawing, drawing_uuid)
        if drawing is None:
            raise NotFound(f"drawing not found: {drawing_id}")
        build_overlay_for_drawing_sync(
            drawing, db,
            line_width=line_width,
            font_size=font_size,
            draw_labels=draw_labels,
            force=force,
        )
        return drawing_id
    finally:
        db.close()
