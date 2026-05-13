"""ML 추론 dispatcher — engine 플러그인으로 다중 모델 지원.

이전엔 v21 (pp/pid_extract) 만 hard-code 였는데, pid (AI pipeline DXF vector) 등 모델
추가를 대비해 ml/engines/ 플러그인 구조로 분리. 본 모듈은 dispatcher 역할만.

흐름:
    1) tasks/inference.py 가 drawing.engine 으로 엔진 선택
    2) run_detection() 이 engine.prepare_input() → engine.run() 호출
    3) 엔진 결과 dict 반환 → drawings.result 에 저장

신규 엔진 추가는 ml/engines/__init__.py 의 REGISTRY 에 등록만 하면 됨.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from ml.engines import (
    InferenceEngine,
    ProgressCb,
    UnsupportedInputFormat,
    get_engine_for_input,
    resolve_engine_name,
)

logger = logging.getLogger(__name__)


def run_detection(
    source: str | Path,
    out_dir: str | Path,
    *,
    engine: str | None = None,
    input_format: str = "PDF",
    work_dir: Path | None = None,
    weights: Path | None = None,
    device: str | None = None,
    progress_cb: ProgressCb = None,
    detail_cb: Any = None,
    progress_offset: int = 5,
    progress_span: int = 90,
    **opts: Any,
) -> dict:
    """드로잉 한 장 분석 → 엔진 결과 dict.

    Args:
        source: 업로드된 원본 파일 경로 (PDF/DXF/DWG/PNG/...).
        out_dir: 산출물 디렉터리 (engine 별 산출물 + 최종 결과 JSON).
        engine: "v21"/"pid"/... None 이면 input_format 기준 기본값.
                DXF/DWG 는 pid, 그 외 포맷은 v21.
        input_format: "PDF"/"DXF"/"DWG"/... — drawing.input_format 그대로.
        work_dir: 입력 변환 임시 디렉터리. None 이면 out_dir 사용.
        weights: engine override 용 weights path. None 이면 engine 자체 default.
        device: "cuda:0"/"cpu". None 이면 engine 자체 default (runtime 감지).
        progress_cb: (percent, stage) → None.
        progress_offset/span: 외부 task 가 5%(파일변환) 까지 갔다고 가정 → 이 값부터.

    Returns:
        v21 backend.json 또는 pid exec_v3 graph dict.

    Raises:
        FileNotFoundError: 입력 파일 없음.
        UnsupportedInputFormat: 엔진이 지원하지 않는 input_format.
        RuntimeError: 파이프라인 실패.
        ValueError: 알 수 없는 engine 이름.
    """
    effective_engine = resolve_engine_name(engine, input_format)
    eng: InferenceEngine = get_engine_for_input(engine, input_format)

    if not eng.supports(input_format):
        raise UnsupportedInputFormat(eng.name, input_format, eng.supported_inputs)

    source_path = Path(source)
    out_dir_path = Path(out_dir)
    out_dir_path.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir) if work_dir is not None else out_dir_path

    logger.info(
        "[run_detection] engine=%s requested_engine=%s input_format=%s source=%s",
        effective_engine, engine, input_format, source_path.name,
    )

    prepared = eng.prepare_input(
        source_path, input_format, work,
        progress_cb=progress_cb,
    )

    return eng.run(
        prepared, out_dir_path,
        device=device,
        progress_cb=progress_cb,
        detail_cb=detail_cb,
        progress_offset=progress_offset,
        progress_span=progress_span,
        weights=weights,
        **opts,
    )
