"""Deterministic DXF -> PNG renderer with world-to-pixel transform.

Unlike `scripts/render_dxf_samples.py` (which uses `bbox_inches="tight"`
and discards the coordinate frame), this module preserves the mapping
between DXF world coordinates and output pixels. Downstream stages rely
on that mapping to generate YOLO labels from INSERT entities.

Key design choices:
- Figure fills its axes; no matplotlib cropping (`bbox_inches`, `pad_inches`,
  `tight_layout` are forbidden).
- Axes are explicitly set to the modelspace extents, with equal aspect ratio.
- Output is an in-memory PNG (bytes), leaving disk I/O to callers.
- Uses the OO Figure API (no `plt.figure`) to avoid global state.
- Y-axis is flipped during `world_to_pixel` so pixel (0,0) is top-left
  while DXF Y grows upward.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from typing import Optional

import ezdxf
from ezdxf import bbox
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import (
    BackgroundPolicy,
    ColorPolicy,
    Configuration,
)
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DxfRender:
    """Rasterized DXF with its world-to-pixel transform preserved."""

    png_bytes: bytes
    world_min_x: float
    world_min_y: float
    world_max_x: float
    world_max_y: float
    dpi: int
    px_w: int
    px_h: int

    @property
    def world_w(self) -> float:
        return self.world_max_x - self.world_min_x

    @property
    def world_h(self) -> float:
        return self.world_max_y - self.world_min_y

    def world_to_pixel(self, x: float, y: float) -> tuple[float, float]:
        """Map a DXF world point to its pixel location in the rendered PNG.

        Pixel (0,0) is top-left; DXF world Y grows upward, so Y is flipped.
        """
        fx = (x - self.world_min_x) / self.world_w
        fy = (y - self.world_min_y) / self.world_h
        px = fx * self.px_w
        py = (1.0 - fy) * self.px_h
        return (px, py)


def _modelspace_extents(doc) -> tuple[float, float, float, float]:
    """Return modelspace AABB as (min_x, min_y, max_x, max_y).

    Falls back to header `$EXTMIN`/`$EXTMAX` if `bbox.extents` yields nothing.
    """
    msp = doc.modelspace()
    extents = bbox.extents(msp, fast=False)
    if extents is None or not extents.has_data:
        # Last-resort fallback using the DXF header.
        try:
            mn = doc.header["$EXTMIN"]
            mx = doc.header["$EXTMAX"]
            return (float(mn[0]), float(mn[1]), float(mx[0]), float(mx[1]))
        except KeyError as e:
            raise RuntimeError("modelspace has no measurable extents") from e
    return (
        float(extents.extmin.x), float(extents.extmin.y),
        float(extents.extmax.x), float(extents.extmax.y),
    )


def render_dxf(
    doc,
    dpi: int = 150,
    max_px: int = 4000,
    pad_frac: float = 0.01,
) -> DxfRender:
    """Render a DXF modelspace to PNG with a preserved world-to-pixel transform.

    :param doc: A loaded ezdxf document.
    :param dpi: Target DPI. Combined with the world extents, this determines
        the output pixel size.
    :param max_px: Longest-edge pixel cap. If the raw dpi*world projection
        exceeds this on either axis, dpi is scaled down uniformly to fit.
    :param pad_frac: Fractional padding added on each side so symbols at the
        extreme edges aren't cropped by anti-aliasing. 1% default.
    :return: :class:`DxfRender` with PNG bytes, world bbox, and pixel size.
    """
    min_x, min_y, max_x, max_y = _modelspace_extents(doc)
    world_w = max_x - min_x
    world_h = max_y - min_y
    if world_w <= 0 or world_h <= 0:
        raise RuntimeError(
            f"degenerate extents: {world_w} x {world_h}")

    # Apply symmetric padding so entities at the exact extent aren't clipped.
    pad_x = world_w * pad_frac
    pad_y = world_h * pad_frac
    min_x -= pad_x; max_x += pad_x
    min_y -= pad_y; max_y += pad_y
    world_w = max_x - min_x
    world_h = max_y - min_y

    # Figure size in inches — treat world units as a unit length, then the
    # dpi gives pixel count directly. This is aspect-preserving.
    # Clamp to max_px on the longest edge.
    aspect = world_w / world_h
    if aspect >= 1.0:
        fig_w_in = max_px / dpi
        fig_h_in = fig_w_in / aspect
    else:
        fig_h_in = max_px / dpi
        fig_w_in = fig_h_in * aspect

    fig = Figure(figsize=(fig_w_in, fig_h_in), dpi=dpi, frameon=False)
    # Attach an Agg canvas explicitly — without this, fig.savefig produces a
    # blank PNG because the figure has no backend.
    FigureCanvasAgg(fig)
    ax = fig.add_axes((0.0, 0.0, 1.0, 1.0))
    ax.set_aspect("equal")
    ax.set_xlim(min_x, max_x)
    ax.set_ylim(min_y, max_y)
    ax.set_axis_off()
    ax.set_facecolor("white")

    # Force white background + dark foreground. Otherwise AutoCAD color 7
    # (the default BYLAYER color, "context-dependent") gets rendered as
    # WHITE because ezdxf guesses the bg is dark → invisible on white PNGs.
    backend = MatplotlibBackend(ax)
    backend.set_background("#ffffff")
    config = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.MONOCHROME_LIGHT_BG,
    )
    Frontend(RenderContext(doc), backend, config=config).draw_layout(
        doc.modelspace(), finalize=True)

    buf = io.BytesIO()
    # NO bbox_inches / pad_inches — we need the axes to own the whole canvas.
    fig.savefig(buf, format="png", dpi=dpi, facecolor="white")
    png_bytes = buf.getvalue()

    with Image.open(io.BytesIO(png_bytes)) as im:
        px_w, px_h = im.size

    return DxfRender(
        png_bytes=png_bytes,
        world_min_x=min_x, world_min_y=min_y,
        world_max_x=max_x, world_max_y=max_y,
        dpi=dpi, px_w=px_w, px_h=px_h,
    )
