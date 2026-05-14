"""m1_render — 입력 파일 → 표준화된 RGB 이미지 + world_bbox.

ctx.args.input (.dxf/.pdf/.png) → ctx.img, ctx.world_bbox, ctx.img_hw, ctx.png_path
"""
from __future__ import annotations

from ..core import PipelineContext

import single_extract  # 같은 디렉토리, core 가 sys.path 처리


def run(ctx: PipelineContext) -> None:
    print("── [m1_render] 시작 ──")
    input_path = ctx.input_path
    dxf_path = ctx.dxf_path
    # single_extract.prepare_image returns (png_path, world_bbox, (H, W))
    png_path, world_bbox, img_hw = single_extract.prepare_image(
        input_path, dxf_path, ctx.out_dir,
    )
    ctx.png_path = png_path
    ctx.world_bbox = world_bbox
    ctx.img_hw = img_hw
    H, W = img_hw
    ctx.log["render"] = {
        "input": str(input_path),
        "png": str(png_path),
        "image_size_px": [W, H],
        "world_bbox": list(world_bbox) if world_bbox else None,
    }
    print(f"[render] {input_path.name} -> {png_path.name} ({W}x{H})")
