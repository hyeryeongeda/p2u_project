"""분석 실행 Celery task (sync, worker 측).

전체 흐름:
    1) drawing.engine 으로 엔진 선택 (default "precision")
    2) ml.inference.run_detection() dispatcher 가 engine.prepare_input → engine.run
       (입력 포맷 변환은 각 엔진이 자체 책임)
    3) 결과 (backend.json) 를 drawings.result + 디스크 파일에 저장

진행률 분배 (Redis 에 0~100 정수):
    0~5    : task 진입 + 입력 포맷 변환 (engine.prepare_input 안)
    5~95   : engine.run 내부 (stage 별)
    95~100 : DB 저장 + 파일 저장
"""
from __future__ import annotations

import logging
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from celery.exceptions import SoftTimeLimitExceeded, Terminated

from celery_app import celery_app
from config import settings
from database import SessionLocal
from models.drawing import Drawing, DrawingStatus
from models.notification import NotificationType
from ml.engines import UnsupportedInputFormat
from utils.exceptions import (
    DwgConversionFailed,
    DwgConverterUnavailable,
)
from utils.progress import (
    ProgressThrottler,
    clear_progress_detail_sync,
    clear_progress_sync,
    set_progress_detail_sync,
    set_progress_sync,
)

logger = logging.getLogger(__name__)

# 진행률 단계 (run_detection 외부)
PROGRESS_STARTED = 1
PROGRESS_CONVERT_DONE = 5      # 입력 포맷 → PDF 변환 완료 시점
PROGRESS_INFERENCE_END = 95    # run_detection 끝 (= progress_offset+span)
PROGRESS_DB_SAVED = 97
PROGRESS_COMPLETED = 100


# 입력 포맷 → 엔진 입력 변환은 각 engine 의 prepare_input 에서 수행
# (이전엔 _resolve_pdf 가 모두 PDF 로 통일했지만, pid 처럼 DXF 가 필요한 엔진이 생기면서 분산).


def _save_result_file(drawing_id: uuid.UUID, parsed_at: datetime, result: dict) -> Path:
    """우리 backend 표준 결과 파일 (이전 호환)."""
    settings.RESULT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "drawing_id": str(drawing_id),
        "parsed_at": parsed_at.isoformat(),
        "result": result,
    }
    import json
    path = settings.RESULT_DIR / f"{drawing_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


@celery_app.task(name="tasks.inference.run_analysis")
def run_analysis(drawing_id: str) -> None:
    """도면 분석 실행 + 단계별 진행률 갱신.

    drawing_id: str (Celery JSON 직렬화 → UUID 는 문자열).
    """
    drawing_uuid = uuid.UUID(drawing_id)
    set_progress_sync(drawing_uuid, PROGRESS_STARTED)
    set_progress_detail_sync(drawing_uuid, "preparing")

    db = SessionLocal()
    try:
        drawing = db.get(Drawing, drawing_uuid)
        if drawing is None:
            logger.warning("drawing not found: %s", drawing_id)
            return

        try:
            # ---- 더미 모드: 진행률 시뮬만, 추론 안 함 ----
            if settings.USE_DUMMY_INFERENCE:
                _run_dummy(drawing, drawing_uuid, db)
                return

            # ---- 실제 추론 ----
            work_dir = settings.UPLOAD_DIR / "_work" / str(drawing_uuid)
            work_dir.mkdir(parents=True, exist_ok=True)
            out_dir = settings.RESULT_DIR / str(drawing_uuid)
            out_dir.mkdir(parents=True, exist_ok=True)

            # OCR/SAHI 등 stage 내부 fine-grained emit 이 들어와도 Redis 쓰기는
            # 같은 % 중복 / 200ms 미만 간격을 throttler 가 흡수한다.
            throttler = ProgressThrottler(min_interval=0.2)
            _last_logged_stage = {"name": None, "pct": -1}
            _last_detail_stage = {"name": None}

            def _set(pct: int, stage: str) -> None:
                throttler.emit_sync(drawing_uuid, pct)
                if stage != _last_detail_stage["name"]:
                    set_progress_detail_sync(drawing_uuid, stage)
                    _last_detail_stage["name"] = stage
                # 로그는 stage 전환 시점 또는 10% 단위로만 — fine-grained tile 로그 폭주 방지.
                if (stage != _last_logged_stage["name"]
                        or pct - _last_logged_stage["pct"] >= 10):
                    logger.info("[%s] %d%% %s", drawing_id, pct, stage)
                    _last_logged_stage["name"] = stage
                    _last_logged_stage["pct"] = pct

            def _set_detail(stage: str, current: int, total: int) -> None:
                set_progress_detail_sync(drawing_uuid, stage, current, total)

            # 1) 추론 dispatcher — engine 이 입력 변환 + 실행 모두 담당.
            #    drawing.engine 컬럼이 None 이면 dispatcher 가 DEFAULT_ENGINE (precision) 사용.
            from ml.inference import run_detection
            from utils.symbol_remap import remap_to_frontend_classes
            result = run_detection(
                drawing.source_file, out_dir,
                engine=getattr(drawing, "engine", None),
                input_format=drawing.input_format,
                work_dir=work_dir,
                progress_cb=_set,
                detail_cb=_set_detail,
                progress_offset=PROGRESS_CONVERT_DONE,
                progress_span=PROGRESS_INFERENCE_END - PROGRESS_CONVERT_DONE,
            )

            # 2) 39-class → 10-class 필터 + edge 재배선
            set_progress_detail_sync(drawing_uuid, "exporting")
            result = remap_to_frontend_classes(result)

            # 3) DB 저장 — cancel/force-delete 가 먼저 끼어들었으면 결과를 덮어쓰지 않는다.
            try:
                db.refresh(drawing)
            except Exception:
                logger.info("drawing gone mid-inference, drop result: %s", drawing_id)
                clear_progress_sync(drawing_uuid)
                clear_progress_detail_sync(drawing_uuid)
                shutil.rmtree(work_dir, ignore_errors=True)
                return
            if drawing.status == DrawingStatus.CANCELED:
                logger.info("canceled mid-inference, drop result: %s", drawing_id)
                clear_progress_sync(drawing_uuid)
                clear_progress_detail_sync(drawing_uuid)
                shutil.rmtree(work_dir, ignore_errors=True)
                return
            drawing.result = result
            # 새 result 로 덮어쓸 때 필터링 캐시 invalidate
            # (다음 /result 호출 시 lazy 재생성).
            drawing.result_filtered = None
            drawing.status = DrawingStatus.COMPLETED
            drawing.parsed_at = datetime.now(timezone.utc)
            set_progress_detail_sync(drawing_uuid, "saving")
            db.commit()
            set_progress_sync(drawing_uuid, PROGRESS_DB_SAVED)

            # 알림: owner 에게 drawing.completed.
            # 알림 실패가 분석 자체를 뒤집지 않게 try/except 보호.
            # notification_service.create_sync 가 자체 commit 을 하므로 위 분석
            # 결과 commit 과 분리된다 (정합성 영향 없음).
            try:
                from services.notification_service import create_sync as _notify_sync
                _notify_sync(
                    db,
                    recipients=[drawing.user_id],
                    type=NotificationType.DRAWING_COMPLETED,
                    payload={
                        "drawing_id": str(drawing.id),
                        "drawing_no": drawing.drawing_no,
                        "drawing_original_filename": drawing.original_filename,
                    },
                )
            except Exception:
                logger.warning(
                    "drawing.completed notification failed (drawing_id=%s)",
                    drawing_uuid,
                    exc_info=True,
                )

            # 4) 우리 backend 표준 결과 파일
            _save_result_file(drawing_uuid, drawing.parsed_at, result)

            # 5) 오버레이 이미지 생성/저장 (DXF/DWG 포함 모든 포맷).
            #    실패해도 분석 자체는 성공으로 유지 — 오버레이는 부가 산출물.
            from services import overlay_service
            set_progress_detail_sync(drawing_uuid, "result_ready")
            overlay_service.build_and_persist_overlay_sync(drawing, db)

            set_progress_sync(drawing_uuid, PROGRESS_COMPLETED)
            set_progress_detail_sync(drawing_uuid, "completed")
            clear_progress_detail_sync(drawing_uuid)

            # 작업 디렉터리 정리 (성공 시에만 — 실패 시 디버깅 위해 남김)
            shutil.rmtree(work_dir, ignore_errors=True)

        except (Terminated, SoftTimeLimitExceeded, KeyboardInterrupt, SystemExit):
            # cancel API → celery revoke(terminate=True, SIGTERM) 경로.
            # status 가 이미 CANCELED 로 전이됐을 수 있고, force-delete 됐을 수도 있다.
            # 어느 쪽이든 worker 가 FAILED 로 덮어쓰면 UX 가 혼란스러우니 그대로 둔다.
            logger.info("analysis terminated (cancel/timeout): %s", drawing_id)
            try:
                db.rollback()
            except Exception:
                pass
            clear_progress_sync(drawing_uuid)
            clear_progress_detail_sync(drawing_uuid)
            raise
        except UnsupportedInputFormat as e:
            # 사용자 실수 — 엔진과 입력 포맷 조합이 안 맞음. FAILED 처리하되 분류 라벨링.
            logger.warning("engine/input mismatch %s: %s", drawing_id, e)
            _mark_failed(drawing, db, drawing_uuid, f"unsupported_input_format: {e}")
        except DwgConverterUnavailable:
            # 503 — 운영 인프라 문제. status FAILED + 다른 에러로 분류.
            logger.exception("dwg2dxf 미설치/실행불가: %s", drawing_id)
            _mark_failed(drawing, db, drawing_uuid, "dwg_converter_unavailable")
        except DwgConversionFailed as e:
            logger.warning("DWG 변환 실패 %s: %s", drawing_id, e)
            _mark_failed(drawing, db, drawing_uuid, f"dwg_conversion_failed: {e}")
        except Exception as e:
            logger.exception("Analysis failed: %s", drawing_id)
            _mark_failed(drawing, db, drawing_uuid, f"{type(e).__name__}: {e}")
    finally:
        db.close()


def _mark_failed(drawing: Drawing, db, drawing_uuid: uuid.UUID, reason: str) -> None:
    """worker 가 실패 처리하려는 시점에 row 가 사라졌거나(force-delete) 이미
    종료 상태로 전이됐을 수 있다. 그 경우 덮어쓰지 않는다.
    """
    # row 가 force-delete 된 경우: drawing 참조는 expired/detached. 갱신 시도 시 예외.
    try:
        db.refresh(drawing)
    except Exception:
        logger.info("drawing gone, skip FAILED mark: %s reason=%s",
                    drawing_uuid, reason)
        clear_progress_sync(drawing_uuid)
        clear_progress_detail_sync(drawing_uuid)
        return

    # cancel 로 이미 CANCELED 가 됐다면 그대로 둔다.
    if drawing.status in (DrawingStatus.CANCELED, DrawingStatus.COMPLETED):
        logger.info("drawing already terminal (%s), skip FAILED mark: %s reason=%s",
                    drawing.status.value, drawing_uuid, reason)
        clear_progress_sync(drawing_uuid)
        clear_progress_detail_sync(drawing_uuid)
        return

    drawing.status = DrawingStatus.FAILED
    db.commit()
    # 실패 시 진행률 키 정리. 중간값(예: 70) 잔존이 사용자에게 "처리 중" 으로 보이는 혼란 방지.
    clear_progress_sync(drawing_uuid)
    set_progress_detail_sync(drawing_uuid, "failed")
    clear_progress_detail_sync(drawing_uuid)
    logger.info("marked FAILED: %s reason=%s", drawing_uuid, reason)


def _run_dummy(drawing: Drawing, drawing_uuid: uuid.UUID, db) -> None:
    """USE_DUMMY_INFERENCE=True 일 때 — 진행률만 시뮬, 결과는 stub 저장."""
    PROGRESS_ML_INFERENCE = 10
    PROGRESS_ML_DONE = 80
    set_progress_detail_sync(drawing_uuid, "preparing")
    set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE)
    steps = PROGRESS_ML_DONE - PROGRESS_ML_INFERENCE
    for step in range(1, steps + 1):
        time.sleep(settings.DUMMY_INFERENCE_SLEEP)
        if step == 1:
            set_progress_detail_sync(drawing_uuid, "symbol_detect")
        elif step == steps // 2:
            set_progress_detail_sync(drawing_uuid, "graph_build")
        set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE + step)

    result = {
        "schema_version": "dummy",
        "scene": {"width": 1000, "height": 1000},
        "nodes": [
            {"id": "S_0001", "type": "symbol", "category": "VALVE",
             "symbol_type": "GATE_VALVE", "class_name": "gate_valve",
             "tag": "DUMMY", "x": 100, "y": 100,
             "width": 40, "height": 40, "rotation": 0, "confidence": 1.0},
        ],
        "edges": [],
        "_meta": {
            "model": "dummy", "device": "cpu", "line_source": "none",
            "totals": {"symbols": 1, "texts": 0, "edges": 0}, "warnings": [],
        },
    }
    try:
        db.refresh(drawing)
    except Exception:
        logger.info("drawing gone mid-dummy, drop result: %s", drawing_uuid)
        clear_progress_sync(drawing_uuid)
        clear_progress_detail_sync(drawing_uuid)
        return
    if drawing.status == DrawingStatus.CANCELED:
        logger.info("canceled mid-dummy, drop result: %s", drawing_uuid)
        clear_progress_sync(drawing_uuid)
        clear_progress_detail_sync(drawing_uuid)
        return
    drawing.result = result
    drawing.result_filtered = None
    drawing.status = DrawingStatus.COMPLETED
    drawing.parsed_at = datetime.now(timezone.utc)
    set_progress_detail_sync(drawing_uuid, "saving")
    db.commit()
    set_progress_sync(drawing_uuid, PROGRESS_DB_SAVED)
    _save_result_file(drawing_uuid, drawing.parsed_at, result)
    # 오버레이는 dummy result(1000x1000 단일 박스) 라도 동일하게 생성 → 흐름 점검 용.
    from services import overlay_service
    set_progress_detail_sync(drawing_uuid, "result_ready")
    overlay_service.build_and_persist_overlay_sync(drawing, db)
    set_progress_sync(drawing_uuid, PROGRESS_COMPLETED)
    set_progress_detail_sync(drawing_uuid, "completed")
