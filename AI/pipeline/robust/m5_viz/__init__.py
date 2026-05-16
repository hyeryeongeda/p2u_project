"""m5_viz — overlay PNG 생성 (preds + edges + tags 그리기)."""
from __future__ import annotations

from ..core import PipelineContext

import single_extract


def run(ctx: PipelineContext) -> None:
    print("── [m5_viz] 시작 ──")
    overlay_path = ctx.out_dir / "overlay.png"
    # draw_result expects tags as dict (sym_idx → tag_str); m4_text 가 list 라면 dict 화
    tags_dict = ctx.tags if isinstance(ctx.tags, dict) else {}
    single_extract.draw_result(
        ctx.png_path, ctx.preds, ctx.edges, tags_dict,
        out_path=overlay_path,
    )
    ctx.overlay_path = overlay_path
    ctx.log["viz"] = {"overlay": str(overlay_path)}
    print(f"[viz] -> {overlay_path}")
