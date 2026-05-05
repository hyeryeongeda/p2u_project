"""DXF → PDF 변환 (pp 의 dxf_to_pdf 모듈을 in-process 호출).

pp/src/dxf_to_pdf.py 가 `render_dxf_to_pdf(dxf_path, out_pdf, ...)` 함수를 노출하므로
그대로 import 해서 호출. 학습 데이터 D1/D2/D3 가 ezdxf + matplotlib backend 로
렌더된 PDF 에서 학습됐기 때문에 이 변환 흐름이 정확도 보존에 결정적.
"""
from __future__ import annotations

import logging
from pathlib import Path

from utils.exceptions import DwgConversionFailed   # DXF 단계도 같은 코드로 분류

logger = logging.getLogger(__name__)


def convert(src_dxf: Path, work_dir: Path,
            target_w: int = 2048, target_h: int = 2896,
            dpi: int = 220) -> Path:
    """단일 DXF 파일을 PDF 로 변환.

    Args:
        src_dxf: 원본 .dxf 파일
        work_dir: 출력 디렉터리 (없으면 생성)
        target_w / target_h: 출력 캔버스 크기 (기본은 학습 데이터와 동일)
        dpi: matplotlib 렌더 DPI

    Returns:
        생성된 .pdf 파일 경로

    Raises:
        FileNotFoundError: 입력 파일 없음
        DwgConversionFailed: ezdxf 가 못 읽거나 INSERT 0개 등
    """
    if not src_dxf.exists():
        raise FileNotFoundError(f"DXF not found: {src_dxf}")
    work_dir.mkdir(parents=True, exist_ok=True)

    out_pdf = work_dir / f"{src_dxf.stem}.pdf"

    # pp 의 함수는 PYTHONPATH=/app/inference_kits/pid_extract/src 로 노출됨.
    try:
        from dxf_to_pdf import render_dxf_to_pdf
    except ImportError as e:
        raise DwgConversionFailed(
            f"pp dxf_to_pdf module not importable (PYTHONPATH 설정 확인): {e}"
        ) from e

    try:
        render_dxf_to_pdf(
            dxf_path=src_dxf, out_pdf=out_pdf,
            target_w=target_w, target_h=target_h, dpi=dpi,
        )
    except SystemExit as e:
        # pp 함수가 INSERT 없을 때 SystemExit 던짐 (CLI 컨벤션). 우리는 예외로 변환.
        raise DwgConversionFailed(f"empty drawing or excluded blocks: {e}") from e
    except Exception as e:
        raise DwgConversionFailed(
            f"render failed: {type(e).__name__}: {str(e)[:200]}"
        ) from e

    if not out_pdf.exists():
        raise DwgConversionFailed("render reported success but no PDF produced")

    logger.info("dxf_to_pdf: %s → %s (%d bytes)",
                src_dxf.name, out_pdf.name, out_pdf.stat().st_size)
    return out_pdf
