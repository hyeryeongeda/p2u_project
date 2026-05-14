"""Resolve DXF INSERT entities to world-space AABBs and YOLO labels.

Given the per-block local bboxes from `catalog_ssafy_blocks` and the
`DxfRender` from `dxf_render`, this module turns each INSERT placed in
the modelspace into an axis-aligned pixel bbox normalized to YOLO
`(cx, cy, w, h)` coordinates.

Two mechanical concerns:

1. **Rotation-inflated AABB** — when a rotated local bbox is axis-aligned
   in world space, its envelope can be up to sqrt(2) larger than the tight
   oriented bbox. We accept this for small rotations (0/90/180/270 are exact);
   larger axis-unaligned rotations inflate labels by up to ~41%.

2. **Nested INSERTs** — a block may itself contain INSERTs (e.g. SSAFY's
   `PUMP(BELLOWS)`). We walk them via DFS with a depth cap to avoid
   pathological recursion.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Iterable

from ezdxf.math import Matrix44

if TYPE_CHECKING:  # pragma: no cover
    from pid_pipeline.m2_cad.dxf_render import DxfRender

logger = logging.getLogger(__name__)

MAX_NESTING_DEPTH = 8


LocalBbox = tuple[float, float, float, float]   # (min_x, min_y, max_x, max_y)
WorldAabb = tuple[float, float, float, float]   # (min_x, min_y, max_x, max_y)
YoloLabel = tuple[int, float, float, float, float]  # (class_id, cx, cy, w, h)


def transform_local_bbox(local: LocalBbox, matrix: Matrix44) -> WorldAabb:
    """Transform a local AABB's 4 corners, then re-axis-align in world space."""
    min_x, min_y, max_x, max_y = local
    corners = (
        (min_x, min_y, 0.0),
        (min_x, max_y, 0.0),
        (max_x, min_y, 0.0),
        (max_x, max_y, 0.0),
    )
    xs: list[float] = []
    ys: list[float] = []
    for c in corners:
        v = matrix.transform(c)
        xs.append(v.x)
        ys.append(v.y)
    return (min(xs), min(ys), max(xs), max(ys))


def resolve_inserts(
    layout,
    block_bboxes: dict[str, LocalBbox],
    *,
    blocks_section=None,
    parent_matrix: Matrix44 | None = None,
    depth: int = 0,
) -> list[tuple[str, WorldAabb]]:
    """Enumerate INSERT entities in `layout`, returning (block_name, world_aabb).

    :param layout: a Modelspace or a BlockLayout to iterate INSERTs within.
    :param block_bboxes: {block_name: local_bbox} for registered classes.
        Blocks not in this mapping are skipped at the yield site but still
        descended into for nested INSERT discovery.
    :param blocks_section: the owning DXF BlocksSection (``doc.blocks``), used
        to look up nested block definitions. If None, inferred from the
        layout's doc. Required for nested-INSERT resolution.
    :param parent_matrix: accumulated transform from outer INSERTs.
    :param depth: current recursion depth.
    """
    if depth > MAX_NESTING_DEPTH:
        raise RecursionError(
            f"INSERT nesting exceeded {MAX_NESTING_DEPTH} levels — "
            "possible cycle in block references")

    if blocks_section is None:
        blocks_section = layout.doc.blocks

    parent = parent_matrix if parent_matrix is not None else Matrix44()
    results: list[tuple[str, WorldAabb]] = []

    for ins in layout.query("INSERT"):
        name = ins.dxf.name
        # Composite transform: insert's own (position+scale+rotation) @ parent
        local_matrix = ins.matrix44()
        world_matrix = local_matrix @ parent

        # Emit label if this block has a registered bbox.
        if name in block_bboxes:
            aabb = transform_local_bbox(block_bboxes[name], world_matrix)
            results.append((name, aabb))

        # Descend into nested INSERTs, regardless of whether the outer block
        # is registered — a parent may be un-labelled while children are.
        try:
            nested_block = blocks_section[name]
        except KeyError:
            logger.debug("INSERT references unknown block %r — skipping descent", name)
            continue
        if any(True for _ in nested_block.query("INSERT")):
            results.extend(resolve_inserts(
                nested_block,
                block_bboxes,
                blocks_section=blocks_section,
                parent_matrix=world_matrix,
                depth=depth + 1,
            ))

    return results


def world_aabb_to_yolo(
    aabb: WorldAabb, render: "DxfRender",
) -> tuple[float, float, float, float]:
    """Convert a world-space AABB to YOLO (cx, cy, w, h) normalized to [0,1].

    Returns pixel-normalized coordinates. Y is flipped into image space by
    :meth:`DxfRender.world_to_pixel`; the returned cx/cy use the image's
    top-left origin and normalize by ``render.px_w`` / ``render.px_h``.
    """
    min_x, min_y, max_x, max_y = aabb
    # World y grows up; pixel y grows down. After world_to_pixel, the
    # y-min in world maps to a LARGER pixel y than y-max.
    px1, py1 = render.world_to_pixel(min_x, min_y)
    px2, py2 = render.world_to_pixel(max_x, max_y)
    px_min = min(px1, px2)
    px_max = max(px1, px2)
    py_min = min(py1, py2)
    py_max = max(py1, py2)

    w = (px_max - px_min) / render.px_w
    h = (py_max - py_min) / render.px_h
    cx = ((px_min + px_max) / 2) / render.px_w
    cy = ((py_min + py_max) / 2) / render.px_h
    return (cx, cy, w, h)


def iter_yolo_labels(
    layout,
    class_name_to_id: dict[str, int],
    block_bboxes: dict[str, LocalBbox],
    render: "DxfRender",
) -> Iterable[YoloLabel]:
    """High-level convenience: resolve INSERTs + project to YOLO labels.

    Skips INSERTs whose block name isn't in ``class_name_to_id`` (i.e. not a
    trained class). Skips labels that fall fully outside [0,1] after
    normalization (shouldn't happen for well-formed data).
    """
    for name, aabb in resolve_inserts(layout, block_bboxes):
        class_id = class_name_to_id.get(name)
        if class_id is None:
            continue
        cx, cy, w, h = world_aabb_to_yolo(aabb, render)
        if w <= 0 or h <= 0:
            logger.debug("degenerate yolo label for %r — skipping", name)
            continue
        # Clamp into [0,1] — symbols touching the padded extents can ever so
        # slightly spill over due to float arithmetic.
        cx = min(max(cx, 0.0), 1.0)
        cy = min(max(cy, 0.0), 1.0)
        w = min(w, 1.0)
        h = min(h, 1.0)
        yield (class_id, cx, cy, w, h)
