"""m4_text — DXF TEXT/MTEXT 엔티티에서 태그 추출 + nearest symbol 매칭.

ctx.dxf_path, ctx.preds → ctx.tags (DXF 없으면 skip)
"""
from __future__ import annotations

from ..core import PipelineContext

import single_extract


def run(ctx: PipelineContext) -> None:
    print("── [m4_text] 시작 ──")
    if ctx.dxf_path is None:
        print("[text] DXF 없음 → skip (raster only 모드)")
        ctx.tags = []
        ctx.log["text"] = {"skipped": True}
        return
    ctx.tags = single_extract.assign_tags_dxf(
        ctx.dxf_path, ctx.preds, ctx.world_bbox, ctx.img_hw,
    )
    ctx.log["text"] = {"n_tags": len(ctx.tags)}
    print(f"[text] {len(ctx.tags)} tags assigned")
