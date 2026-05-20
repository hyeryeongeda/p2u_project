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

# 시연용 sha256 → graph<N>.json 매핑. settings.DEMO_SHA256_LOOKUP=True 일 때만 사용.
# hit 이면 settings.DEMO_RESULT_DIR / 파일명 을 결과로 적용, miss 이면 일반 ML 분기로 폴백.
# 새 시연 도면 추가 시: 원본 sha256 을 키, settings.DEMO_RESULT_DIR 의 파일명을 값으로 등록.
DEMO_SHA256_MAP: dict[str, str] = {
    # 발표용 dxf4.dxf / 도면4.dwg
    "c361abc4af965c1d2f68a4133edef33c4b62719656780c1e8a4879bde19ae6e1": "graph4.json",
    "7d94d2166b6adbe577dc61f65e0889b154a7f9303c175a07659c59375eb7120f": "graph4.json",
    # 발표용 dxf5.dxf / 도면5(시연용).dwg
    "bdaa2318a16f6d084717276f6826de820c78ff20825bf2cb5071689a75825849": "graph5.json",
    "1d671fb0150a96b23d93b5db4624d190723b40564cde185071f43d8777294444": "graph5.json",
}


def is_demo_sha256_hit(source_file: str | Path | None) -> bool:
    """원본 파일 sha256 이 DEMO_SHA256_MAP 에 등록된 시연 도면인지.

    enqueue 단계에서 가중치 사전 점검을 건너뛰어야 할지 결정하는 공개 헬퍼.
    settings.DEMO_SHA256_LOOKUP 가 꺼져 있거나 sha256 계산 실패 시 False.
    """
    if not settings.DEMO_SHA256_LOOKUP or not source_file:
        return False
    sha = _sha256_of_file(source_file)
    return bool(sha and sha.lower() in DEMO_SHA256_MAP)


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
            # ---- 시연 sha256 모드: hit 이면 매핑된 graph JSON 즉시 적용, miss 이면 그대로 통과 ----
            if settings.DEMO_SHA256_LOOKUP and _try_run_demo_replay(drawing, drawing_uuid, db):
                return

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


def _sha256_of_file(path: str | Path) -> str | None:
    """원본 파일의 sha256 hex. 실패 시 None (디버그 매핑 룩업용)."""
    try:
        import hashlib
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        logger.warning("sha256 failed for %s", path, exc_info=True)
        return None


def _load_debug_map() -> dict:
    """settings.DEBUG_INFERENCE_MAP_PATH JSON 을 로드. 없거나 깨졌으면 빈 dict."""
    map_path = settings.DEBUG_INFERENCE_MAP_PATH
    if not map_path:
        return {}
    p = Path(map_path)
    if not p.is_file():
        return {}
    try:
        import json
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        logger.warning("debug map load failed: %s", p, exc_info=True)
        return {}
    return data if isinstance(data, dict) else {}


def _coerce_positive_int(v) -> int | None:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _resolve_map_entry(mapping: dict, sha: str) -> tuple[Path, int | None] | None:
    """매핑 파일 entry 를 (result_json_path, duration_override) 로 풀어준다.

    entry 형식 (둘 다 허용):
      "<sha>": "/abs/path/to/result.json"                                    # 단순
      "<sha>": {"result_json": "...", "duration_seconds": 30, "note": ...}   # 확장
    """
    entry = mapping.get(sha)
    if isinstance(entry, str):
        return Path(entry), None
    if isinstance(entry, dict):
        rj = entry.get("result_json") or entry.get("result")
        if isinstance(rj, str):
            return Path(rj), _coerce_positive_int(entry.get("duration_seconds"))
    return None


def _load_debug_db_mapping(db, sha: str) -> tuple[dict, int | None] | None:
    """DB(debug_inference_mappings) 에서 sha256 룩업.

    hit 면 (result_json, duration_seconds) 반환. miss/에러면 None.
    """
    try:
        from sqlalchemy import select
        from models.debug_inference_mapping import DebugInferenceMapping
        row = db.execute(
            select(DebugInferenceMapping).where(
                DebugInferenceMapping.sha256 == sha
            )
        ).scalar_one_or_none()
    except Exception:
        logger.warning("debug DB mapping lookup failed (sha=%s)",
                       sha, exc_info=True)
        return None
    if row is None:
        return None
    if not isinstance(row.result_json, dict):
        logger.warning("debug DB mapping result_json not dict (sha=%s)", sha)
        return None
    return row.result_json, _coerce_positive_int(row.duration_seconds)


def _read_result_json(p: Path) -> dict | None:
    """_save_result_file 포맷 ({"result":{...}}) 또는 result 통째로 둘 다 허용."""
    import json
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        logger.warning("debug json load failed: %s", p, exc_info=True)
        return None
    if isinstance(raw, dict) and isinstance(raw.get("result"), dict):
        return raw["result"]
    if isinstance(raw, dict):
        return raw
    logger.warning("debug json not a dict: %s", p)
    return None


def _load_debug_result(drawing: Drawing, db) -> tuple[dict, int | None] | None:
    """USE_DUMMY_INFERENCE=true 일 때 띄울 결과와 시뮬 시간 override 를 결정.

    반환: (result_json, duration_override_seconds) — duration 은 None 이면
    settings.DEBUG_INFERENCE_DURATION_SECONDS 사용. 모두 못 찾으면 None
    (호출자가 분석 실패 처리, stub 폴백 X).

    우선순위:
      1) DB debug_inference_mappings(sha256) — duration 동반 가능
      2) DEBUG_INFERENCE_MAP_PATH JSON 매핑(sha256) — entry 에 duration_seconds 가능
      3) DEBUG_INFERENCE_JSON_PATH 단일 파일
      4) 같은 drawing 의 기존 drawing.result (재분석)
      5) 가장 최근 COMPLETED drawing 의 result
    """
    sha = _sha256_of_file(drawing.source_file) if drawing.source_file else None
    if sha:
        logger.info("[debug] drawing source sha256=%s path=%s",
                    sha, drawing.source_file)

        # 1) DB 매핑
        db_hit = _load_debug_db_mapping(db, sha)
        if db_hit is not None:
            result, dur = db_hit
            logger.info("[debug] DB mapping hit (duration=%s)", dur)
            return result, dur

        # 2) 파일 매핑
        mapping = _load_debug_map()
        if mapping:
            resolved = _resolve_map_entry(mapping, sha)
            if resolved is None:
                logger.info("[debug] sha256 not in file map (%d entries)",
                            len(mapping))
            else:
                mapped_path, dur = resolved
                if not mapped_path.is_file():
                    logger.warning("[debug] mapped result_json missing: %s",
                                   mapped_path)
                else:
                    result = _read_result_json(mapped_path)
                    if result is not None:
                        logger.info("[debug] using file-mapped result: %s "
                                    "(duration=%s)", mapped_path, dur)
                        return result, dur

    # 3) 단일 JSON 경로
    path = settings.DEBUG_INFERENCE_JSON_PATH
    if path:
        p = Path(path)
        if p.is_file():
            result = _read_result_json(p)
            if result is not None:
                return result, None
        else:
            logger.warning("DEBUG_INFERENCE_JSON_PATH not found: %s", p)

    # 4) 같은 drawing 의 기존 result
    try:
        existing = drawing.result
    except Exception:
        existing = None
    if isinstance(existing, dict) and existing:
        return existing, None

    # 5) 최근 COMPLETED
    try:
        from sqlalchemy import select
        stmt = (
            select(Drawing)
            .where(
                Drawing.status == DrawingStatus.COMPLETED,
                Drawing.id != drawing.id,
                Drawing.result.isnot(None),
            )
            .order_by(Drawing.parsed_at.desc().nullslast())
            .limit(1)
        )
        latest = db.execute(stmt).scalar_one_or_none()
        if latest is not None and isinstance(latest.result, dict):
            return latest.result, None
    except Exception:
        logger.warning("debug fallback (latest completed) lookup failed",
                       exc_info=True)

    return None


def _run_dummy(drawing: Drawing, drawing_uuid: uuid.UUID, db) -> None:
    """USE_DUMMY_INFERENCE=True 일 때 — 진행률만 시뮬, 결과는 debug JSON / DB.

    결과 결정은 sleep 시작 전에 미리 한다. 매핑/JSON_PATH/DB 어디에도 없으면
    30% 까지 진행한 뒤 RuntimeError 를 던져 outer except → _mark_failed 로 가게 한다.
    """
    PROGRESS_ML_INFERENCE = 10
    PROGRESS_ML_DONE = 80
    set_progress_detail_sync(drawing_uuid, "preparing")
    set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE)

    normal_steps = PROGRESS_ML_DONE - PROGRESS_ML_INFERENCE  # 70

    def _sleep_per_step(duration_seconds: int | float | None) -> float:
        # DUMMY_INFERENCE_SLEEP 가 양수면 그대로 (이전 호환).
        # 아니면 duration / normal_steps 균등 분배.
        if settings.DUMMY_INFERENCE_SLEEP and settings.DUMMY_INFERENCE_SLEEP > 0:
            return settings.DUMMY_INFERENCE_SLEEP
        eff = duration_seconds if (duration_seconds and duration_seconds > 0) \
            else settings.DEBUG_INFERENCE_DURATION_SECONDS
        return max(eff, 0) / max(normal_steps, 1)

    # 결과를 미리 결정. 큰 파일이면 sha256 계산이 몇 초 걸릴 수 있으니 preparing 단계에서 처리.
    loaded = _load_debug_result(drawing, db)

    if loaded is None:
        # 30% 까지만 진행 후 실패. duration override 가 없으니 기본 분배 sleep 사용.
        sleep_per_step = _sleep_per_step(None)
        FAIL_TARGET = 30
        fail_steps = FAIL_TARGET - PROGRESS_ML_INFERENCE
        for step in range(1, fail_steps + 1):
            time.sleep(sleep_per_step)
            set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE + step)
        logger.warning(
            "[debug] no result json available for drawing %s — failing at %d%%",
            drawing_uuid, FAIL_TARGET,
        )
        # outer try/except 가 잡아 _mark_failed 로 FAILED 처리.
        raise RuntimeError("debug_result_not_found")

    result, duration_override = loaded
    sleep_per_step = _sleep_per_step(duration_override)
    if duration_override:
        logger.info("[debug] using duration override: %ss", duration_override)

    # 결과 있음 — 정상 시뮬 (10 → 80%).
    for step in range(1, normal_steps + 1):
        time.sleep(sleep_per_step)
        if step == 1:
            set_progress_detail_sync(drawing_uuid, "symbol_detect")
        elif step == normal_steps // 2:
            set_progress_detail_sync(drawing_uuid, "graph_build")
        set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE + step)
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


def _try_run_demo_replay(drawing: Drawing, drawing_uuid: uuid.UUID, db) -> bool:
    """원본 파일 sha256 이 DEMO_SHA256_MAP 에 있으면 매핑된 graph JSON 으로 replay.

    반환:
      True  - hit → replay 완료, 호출자는 즉시 return.
      False - miss/오류 → 호출자는 일반 ML 분기로 계속 진행.
    """
    if not drawing.source_file:
        return False
    sha = _sha256_of_file(drawing.source_file)
    if not sha:
        return False
    fixture_name = DEMO_SHA256_MAP.get(sha.lower())
    if not fixture_name:
        logger.info("[demo] sha256 miss → fall back to ML: sha=%s", sha)
        return False
    result_path = settings.DEMO_RESULT_DIR / fixture_name
    if not result_path.is_file():
        logger.warning("[demo] sha256 hit but fixture missing: %s — fall back to ML",
                       result_path)
        return False
    result = _read_result_json(result_path)
    if result is None:
        logger.warning("[demo] sha256 hit but fixture unreadable: %s — fall back to ML",
                       result_path)
        return False
    logger.info("[demo] sha256 hit: sha=%s fixture=%s duration=%ss",
                sha, fixture_name, settings.DEMO_INFERENCE_DURATION_SECONDS)
    _run_demo_replay(
        drawing, drawing_uuid, db, result,
        duration_seconds=settings.DEMO_INFERENCE_DURATION_SECONDS,
    )
    return True


def _run_demo_replay(
    drawing: Drawing,
    drawing_uuid: uuid.UUID,
    db,
    result: dict,
    duration_seconds: int,
) -> None:
    """진행률 10→80% 시뮬 후 매핑된 result 를 drawing.result 로 commit.

    _run_dummy 의 정상 시뮬 구간을 그대로 따른다 (stage 라벨, 취소 가드, 알림은
    omit — 시연 모드는 별도 알림이 없어도 무방하다고 보고 단순화).
    """
    PROGRESS_ML_INFERENCE = 10
    PROGRESS_ML_DONE = 80
    normal_steps = PROGRESS_ML_DONE - PROGRESS_ML_INFERENCE  # 70
    sleep_per_step = max(duration_seconds, 0) / max(normal_steps, 1)

    set_progress_detail_sync(drawing_uuid, "preparing")
    set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE)
    for step in range(1, normal_steps + 1):
        time.sleep(sleep_per_step)
        if step == 1:
            set_progress_detail_sync(drawing_uuid, "symbol_detect")
        elif step == normal_steps // 2:
            set_progress_detail_sync(drawing_uuid, "graph_build")
        set_progress_sync(drawing_uuid, PROGRESS_ML_INFERENCE + step)

    try:
        db.refresh(drawing)
    except Exception:
        logger.info("drawing gone mid-demo, drop result: %s", drawing_uuid)
        clear_progress_sync(drawing_uuid)
        clear_progress_detail_sync(drawing_uuid)
        return
    if drawing.status == DrawingStatus.CANCELED:
        logger.info("canceled mid-demo, drop result: %s", drawing_uuid)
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
    from services import overlay_service
    set_progress_detail_sync(drawing_uuid, "result_ready")
    overlay_service.build_and_persist_overlay_sync(drawing, db)
    set_progress_sync(drawing_uuid, PROGRESS_COMPLETED)
    set_progress_detail_sync(drawing_uuid, "completed")
