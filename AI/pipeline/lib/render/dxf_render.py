"""DXF → 풀 PNG 렌더 + 좌표 변환 유틸.

inference/core/render.py 의 self-contained 이식본 (심볼 detection 에 필요한 부분만).
원본과 함수 시그니처 동일.

Public API:
    render_full_to_png(doc, out_path, ...) -> FullRenderInfo
    dxf_point_to_px(x, y, info) -> (px, py)
    dxf_bbox_to_px(bbox_dxf, info) -> (px_min, py_min, px_max, py_max)
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import ezdxf  # noqa: F401
from ezdxf import bbox as ezbbox

from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.config import (
    Configuration, BackgroundPolicy, ColorPolicy,
)

# PIL 이 큰 이미지를 decompression-bomb 으로 거부하지 않게
from PIL import Image as _PILImage
_PILImage.MAX_IMAGE_PIXELS = None


@dataclass
class FullRenderInfo:
    """풀 렌더 결과. 좌표 역매핑에 필요한 메타데이터 포함."""
    png_path: Path
    bbox_dxf: tuple          # (xmin, ymin, xmax, ymax) DXF world
    image_size_px: tuple     # (w_px, h_px) 실제 픽셀 크기


# ── 풀 렌더 ──────────────────────────────────────

def render_full_to_png(doc, out_path: Path,
                       target_height_in: float = 40.0,
                       dpi: int = 200,
                       include_huge: bool = False,
                       max_sym_size: float = 200.0,
                       color_policy: str = "color_swap_bw",
                       force_solid_hatch: bool = False) -> FullRenderInfo:
    """전체 modelspace 를 matplotlib 백엔드로 한 장의 PNG 로 렌더.

    figsize 는 DXF aspect 에 맞춰 계산 → 픽셀당 유닛 스케일 일정.

    Args:
        include_huge: False 면 Template/WaterMark 같은 거대 블록 제외
        max_sym_size: include_huge=False 일 때 블록 컷 크기
        color_policy: "color_swap_bw" | "black" | "monochrome"
            - color_swap_bw: 검정/흰만 swap, 다른 색 보존 (검출/매칭용 default)
            - black: 모든 entity 검정 강제 (분류용 — open/close 시각 구분)
            - monochrome: luminance grayscale
        force_solid_hatch: HATCH solid_fill=1 강제 (sparse pattern 안 보이는 문제 해결)
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from PIL import Image

    msp = doc.modelspace()

    if include_huge:
        entities = list(msp)
    else:
        entities = []
        for e in msp:
            if e.dxftype() == "INSERT":
                try:
                    box = ezbbox.extents([e])
                    if box and box.has_data:
                        w = box.extmax.x - box.extmin.x
                        h = box.extmax.y - box.extmin.y
                        if w > max_sym_size or h > max_sym_size:
                            continue
                except Exception:
                    pass
            entities.append(e)

    # HATCH solid_fill 강제 — sparse pattern 이 sub-pixel 로 안 보이는 문제 해결.
    # 분류용(black) 에서 valve open/close 시각 구분에 결정적.
    if force_solid_hatch:
        for e in entities:
            if e.dxftype() == "HATCH" and not e.dxf.solid_fill:
                e.dxf.solid_fill = 1

    box = ezbbox.extents(entities)
    if not box or not box.has_data:
        raise RuntimeError("렌더할 엔티티의 bbox 를 계산할 수 없음")

    xmin, ymin = box.extmin.x, box.extmin.y
    xmax, ymax = box.extmax.x, box.extmax.y
    w_dxf, h_dxf = xmax - xmin, ymax - ymin
    aspect = w_dxf / h_dxf
    figsize = (target_height_in * aspect, target_height_in)

    _policy_map = {
        "color_swap_bw": ColorPolicy.COLOR_SWAP_BW,
        "black":         ColorPolicy.BLACK,
        "monochrome":    ColorPolicy.MONOCHROME,
    }
    if color_policy not in _policy_map:
        raise ValueError(f"unknown color_policy: {color_policy}")
    config = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=_policy_map[color_policy],
    )
    fig, ax = plt.subplots(figsize=figsize)
    ax.set_aspect("equal")
    backend = MatplotlibBackend(ax)
    Frontend(RenderContext(doc), backend, config=config).draw_entities(entities)

    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)
    ax.set_axis_off()
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi, facecolor="white", pad_inches=0)
    plt.close(fig)

    img = Image.open(out_path)
    image_size_px = img.size

    print(f"[full render] {out_path.name}  {image_size_px[0]}×{image_size_px[1]}px  "
          f"DXF bbox=({xmin:.1f}, {ymin:.1f})~({xmax:.1f}, {ymax:.1f})  "
          f"scale={image_size_px[0]/w_dxf:.2f}px/unit")

    return FullRenderInfo(
        png_path=out_path,
        bbox_dxf=(xmin, ymin, xmax, ymax),
        image_size_px=image_size_px,
    )


# ── 좌표 변환 ──────────────────────────────────────

def dxf_point_to_px(x: float, y: float, info: FullRenderInfo) -> tuple:
    """DXF 월드 좌표 (x, y) → 픽셀 좌표. Y flip."""
    xmin, ymin, xmax, ymax = info.bbox_dxf
    w_px, h_px = info.image_size_px
    px = (x - xmin) / (xmax - xmin) * w_px
    py = (ymax - y) / (ymax - ymin) * h_px
    return px, py


def dxf_bbox_to_px(bbox_dxf: tuple, info: FullRenderInfo) -> tuple:
    """DXF bbox → 픽셀 bbox (Y flip 반영)."""
    xmin, ymin, xmax, ymax = bbox_dxf
    px_tl, py_tl = dxf_point_to_px(xmin, ymax, info)
    px_br, py_br = dxf_point_to_px(xmax, ymin, info)
    return (int(px_tl), int(py_tl), int(px_br), int(py_br))
