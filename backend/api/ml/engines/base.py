"""InferenceEngine — 모델 엔진 플러그인 인터페이스.

여러 AI 모델 (precision/baseline/robust/strict/omni) 을 동일한 contract
하에서 사용 가능하게. 각 엔진은 입력 포맷·전처리·실행을 캡슐화.

신규 엔진 추가:
    1. engines/<name>.py 생성 — InferenceEngine 구현
    2. engines/__init__.py 의 REGISTRY 에 등록
    3. (필요시) settings 에 weights/path 추가
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional, Protocol, runtime_checkable

ProgressCb = Optional[Callable[[int, str], None]]


@runtime_checkable
class InferenceEngine(Protocol):
    """모든 엔진이 구현해야 하는 인터페이스.

    각 인스턴스는 lazy 로 자원을 잡고, run() 호출 시점에 모델/PaddleOCR 등 로드.
    한 worker 프로세스 내에서 재사용 가능 (인스턴스 수준 caching).
    """

    name: str
    """엔진 식별자. DB.engine 컬럼·API 파라미터 값. 예: "precision", "baseline"."""

    weights_filename: str
    """weight 파일명 (디스플레이/로깅용). 실제 경로는 resolve_weights()."""

    weights_filenames: tuple[str, ...]
    """이 엔진이 참조하는 weight 파일명 목록. health/readiness 에서 파일별로 확인."""

    required_weights_filenames: tuple[str, ...]
    """엔진 실행에 필수인 weight 파일명 목록. optional weight 는 제외."""

    supported_inputs: set[str]
    """업로드 시 input_format 으로 받을 수 있는 포맷 (대문자). 예: {"PDF","DXF","DWG","PNG","JPG","JPEG","TIFF"}."""

    def supports(self, input_format: str) -> bool:
        """이 엔진이 해당 input_format 을 처리할 수 있는지."""
        ...

    def prepare_input(self, source: Path, input_format: str, work_dir: Path,
                      progress_cb: ProgressCb = None) -> Any:
        """업로드 원본 → 엔진이 받을 입력 포맷으로 변환.

        예: V21 은 모든 입력을 PDF 로, V7 은 DXF 로. 변환 결과는 run() 의 첫 인자.
        """
        ...

    def run(self, prepared_input: Any, out_dir: Path, *,
            device: str | None = None,
            progress_cb: ProgressCb = None,
            detail_cb: Any = None,
            progress_offset: int = 5,
            progress_span: int = 90,
            **opts: Any) -> dict:
        """추론 실행. 엔진별 result dict 반환 (ai_graph_schema 또는 DiagramScene 0.4).

        Raises:
            FileNotFoundError: 입력 파일/모델 weight 누락
            RuntimeError: 파이프라인 실패
        """
        ...


class UnsupportedInputFormat(Exception):
    """엔진이 지원하지 않는 input_format 으로 호출됨."""

    def __init__(self, engine_name: str, input_format: str, supported: set[str]):
        self.engine_name = engine_name
        self.input_format = input_format
        self.supported = supported
        super().__init__(
            f"engine={engine_name!r} does not support input_format={input_format!r} "
            f"(supported: {sorted(supported)})"
        )
