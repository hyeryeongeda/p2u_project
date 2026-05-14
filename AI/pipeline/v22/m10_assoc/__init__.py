"""m10_assoc — symbol-pipe NN matching with class-aware ports."""
from __future__ import annotations

from symbol_assoc import associate  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m10_assoc] 시작 ──")
    ctx.assoc = associate(
        ctx.polylines, ctx.sym_bboxes,
        tolerance_px=ctx.args.assoc_tolerance_px,
        symbol_classes=ctx.sym_classes,
        symbol_class_conf=ctx.sym_class_conf,
        class_conf_threshold=0.5,
        image_size=(ctx.W, ctx.H),
        boundary_margin_px=80.0,
    )
    ctx.raw_edges = ctx.assoc["edges"]
    ctx.log["assoc"] = ctx.assoc["stats"]
    print(f"[assoc] both_connected={ctx.assoc['stats']['n_both_connected']}  "
          f"one_dangling={ctx.assoc['stats']['n_one_dangling']}  "
          f"both_dangling={ctx.assoc['stats']['n_both_dangling']}")
