"""m1_render — DXF 입력을 PNG 로 렌더 + FullRenderInfo 저장.

ctx.args.dxf → ctx.doc, ctx.png_path, ctx.info, ctx.W, ctx.H
"""
from __future__ import annotations

import ezdxf
from dxf_render import render_full_to_png, FullRenderInfo  # AI/lib/sd (core 가 sys.path 처리)

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m1_render] 시작 ──")
    args = ctx.args
    print(f"[render] {args.dxf.name} -> PNG (height_in={args.render_height_in}, dpi={args.render_dpi})")

    ctx.doc = ezdxf.readfile(str(args.dxf))
    ctx.png_path = ctx.out_dir / "_page.png"
    ctx.info = render_full_to_png(
        ctx.doc, ctx.png_path,
        target_height_in=args.render_height_in,
        dpi=args.render_dpi,
        include_huge=False,
        color_policy="color_swap_bw",
    )
    ctx.W, ctx.H = ctx.info.image_size_px
    ctx.log["render"] = {
        "png": str(ctx.png_path),
        "image_size_px": [ctx.W, ctx.H],
        "dxf_bbox": list(ctx.info.bbox_dxf),
    }
