"""Stage A — DXF → PNG (color + BLACK 정책) + meta.

color PNG: Detection / 매칭 입력 (색상 보존, swap_bw)
BLACK PNG: Classify 입력 (HATCH solid 강제 — open/close 시각 구분)
"""
from __future__ import annotations

from pathlib import Path

from ..lib.render.dxf_render import render_full_to_png
from ..lib.common.io import save_json, StageTimer
from ..lib.common.dxf import read_dxf

import config as C


def run(dxf_path: Path, out_dir: Path) -> dict:
    """반환: {full_png, full_classify_png, meta_color, meta_classify, dxf_path}."""
    with StageTimer("A_render") as _:
        dxf_path = Path(dxf_path).expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        doc = read_dxf(dxf_path)

        # color PNG (Detection / 매칭 입력)
        info_c = render_full_to_png(
            doc, out_dir / "full.png",
            target_height_in=C.RENDER_TARGET_HEIGHT_IN,
            dpi=C.RENDER_DPI,
            color_policy="color_swap_bw",
            force_solid_hatch=False,
        )

        # BLACK PNG (Classify 입력)
        info_b = render_full_to_png(
            doc, out_dir / "full_classify.png",
            target_height_in=C.RENDER_TARGET_HEIGHT_IN,
            dpi=C.RENDER_DPI,
            color_policy="black",
            force_solid_hatch=True,
        )

        meta_color = {
            "dxf_path": str(dxf_path),
            "png_path": str(info_c.png_path),
            "dxf_bbox": list(info_c.bbox_dxf),
            "image_size_px": list(info_c.image_size_px),
            "render_params": {
                "target_height_in": C.RENDER_TARGET_HEIGHT_IN,
                "dpi": C.RENDER_DPI,
                "color_policy": "color_swap_bw",
            },
        }
        meta_classify = {
            "dxf_path": str(dxf_path),
            "png_path": str(info_b.png_path),
            "dxf_bbox": list(info_b.bbox_dxf),
            "image_size_px": list(info_b.image_size_px),
            "render_params": {
                "target_height_in": C.RENDER_TARGET_HEIGHT_IN,
                "dpi": C.RENDER_DPI,
                "color_policy": "black",
                "force_solid_hatch": True,
            },
        }
        save_json(out_dir / "meta_color.json", meta_color)
        save_json(out_dir / "meta_classify.json", meta_classify)

    return {
        "full_png": str(info_c.png_path),
        "full_classify_png": str(info_b.png_path),
        "meta_color": str(out_dir / "meta_color.json"),
        "meta_classify": str(out_dir / "meta_classify.json"),
        "dxf_path": str(dxf_path),
        "image_size_px": list(info_c.image_size_px),
        "dxf_bbox": list(info_c.bbox_dxf),
    }
