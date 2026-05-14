"""m5_mask — symbol bbox 외부만 보존 (Liang-Barsky clip).

⚠ backend AI/lib/pc/symbol_mask.mask_record 는 simplified 버전 (record, boxes 만).
   원본 extract.py 의 extend_max_px / inner_margin / sym_boxes 키워드 인자는 미지원.
"""
from __future__ import annotations

from symbol_mask import mask_record  # AI/lib/pc

from ..core import PipelineContext


def run(ctx: PipelineContext) -> None:
    print("── [m5_mask] 시작 ──")
    segments = []
    for r in ctx.kept:
        subs = mask_record(r, ctx.sym_bboxes)
        segments.extend(subs)
    ctx.segments = segments
    ctx.log["after_mask"] = len(segments)
    print(f"[mask] {ctx.fstat['n_out']} entities -> {len(segments)} sub-segments")
