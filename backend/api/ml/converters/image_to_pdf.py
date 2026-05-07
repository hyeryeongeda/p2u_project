"""이미지 (PNG/JPG/TIFF) → 단일 페이지 PDF 변환.

pp/pipeline_extract.py 가 PDF 만 받으므로, 이미지 입력은 단일 페이지 PDF 로 감싸서
같은 흐름을 탄다. pp 의 vector line 추출 (`extract_lines_pdf`) 이 이미지에서는
빈 결과를 돌려주므로 자동으로 Hough fallback (`extract_lines`) 으로 전환됨.

→ 이미지 입력은 정확도 ↓ (vector 정보 없음) 지만 동작은 함.
"""
from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

# pp 의 render_pdf default DPI 와 일치 시켜야 좌표계가 맞음.
DEFAULT_DPI = 300


def convert(src_image: Path, work_dir: Path, dpi: int = DEFAULT_DPI) -> Path:
    """이미지 한 장을 단일 페이지 PDF 로 변환.

    Args:
        src_image: 원본 이미지 (PNG/JPG/JPEG/TIFF)
        work_dir: 출력 디렉터리 (없으면 생성)
        dpi: 결과 PDF 의 페이지 해상도. pp 의 render DPI 와 일치 권장.

    Returns:
        생성된 .pdf 파일 경로 (`work_dir/<stem>.pdf`)

    Raises:
        FileNotFoundError: 입력 파일 없음
        OSError: PIL 이 이미지 못 여는 경우 (손상/지원 안 됨)
    """
    if not src_image.exists():
        raise FileNotFoundError(f"image not found: {src_image}")
    work_dir.mkdir(parents=True, exist_ok=True)

    out_pdf = work_dir / f"{src_image.stem}.pdf"
    with Image.open(src_image) as img:
        # PDF 는 RGB 만 지원. RGBA/팔레트/그레이스케일 모두 변환.
        if img.mode != "RGB":
            img = img.convert("RGB")
        img.save(out_pdf, format="PDF", resolution=float(dpi))

    logger.info("image_to_pdf: %s → %s (%d bytes, dpi=%d)",
                src_image.name, out_pdf.name, out_pdf.stat().st_size, dpi)
    return out_pdf
