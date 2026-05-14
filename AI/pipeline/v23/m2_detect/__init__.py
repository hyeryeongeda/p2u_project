"""m2_detect — v23 3-fold + TTA YOLO 검출 → WBF 융합 → vec_clf 분류.

ctx.png_path, ctx.dxf_path, ctx.world_bbox → ctx.preds
"""
from __future__ import annotations

from ..core import PipelineContext

import single_extract


def run(ctx: PipelineContext) -> None:
    print("── [m2_detect] 시작 ──")
    args = ctx.args
    # detect_symbols signature: (png_path, dxf_path, world_bbox, img_hw, conf, device,
    #                            require_voters, scales=..., wbf_iou=...)
    scales_tuple = tuple(int(s) for s in args.scales.split(","))
    preds = single_extract.detect_symbols(
        ctx.png_path, ctx.dxf_path, ctx.world_bbox, ctx.img_hw,
        conf=args.conf,
        device=args.device,
        require_voters=args.voters,
        scales=scales_tuple,
        wbf_iou=args.wbf_iou,
    )
    ctx.preds = preds
    ctx.log["detect"] = {
        "n_predictions": len(preds),
        "scales": args.scales, "voters": args.voters,
        "wbf_iou": args.wbf_iou, "conf": args.conf,
    }
    print(f"[detect] {len(preds)} predictions")
