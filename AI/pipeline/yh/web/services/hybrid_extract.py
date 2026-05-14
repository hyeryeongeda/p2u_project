# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Hybrid DXF extraction — INSERT entities + AI on the rendered drawing.

The DXF-direct path (web/services/dxf_structure.py) is 100 % accurate
for symbols defined as block ``INSERT`` entities, but **misses any
symbol that was drawn directly with raw LINE/ARC/CIRCLE primitives**
(common in legacy or hand-edited drawings). The image-AI path
(web/services/image_analyze.py) catches those raw-drawn symbols but
inherits the v2 model's ~21 % miss rate on real photographs.

The hybrid path takes the best of both:

  1.  Run :func:`build_structure_from_dxf` for INSERT-defined symbols.
      Confidence = 1.0, ``tag_source = "insert"``.
  2.  Render the DXF to PNG at the v2 training DPI (450), then run
      :func:`analyze_image_to_structure` on it. The render is "clean
      synthetic" — no scan noise, no skew — so the YOLO model performs
      meaningfully better here than on photographic input.
  3.  Deduplicate the AI detections against the INSERT detections by
      bbox IoU / centre distance. Anything the AI found that the DXF
      didn't is appended with ``tag_source = "ai_inferred"`` and the
      original YOLO confidence preserved.
  4.  Assign a ``confidence_grade`` to every asset so the downstream
      drawing tool can branch (verified / high / medium / low) without
      a human in the loop.

Output schema is a strict superset of ``build_structure_from_dxf``: the
existing DEXPI exporter (web/services/dexpi_export.py) consumes it
without any modification.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import ezdxf

from pid_pipeline.m2_cad.dxf_render import render_dxf
from web.services.dxf_structure import build_structure_from_dxf
from web.services.image_analyze import analyze_image_to_structure


# v2 trained class names that do NOT exist as INSERT blocks in the SSAFY
# catalog (SSAFY_P&ID_Symbol.dxf has 39 user blocks; v2 was trained on a
# 9-class subset that includes GATE but SSAFY drawings have no GATE
# blocks). When v2 outputs one of these on a DXF render, it almost
# certainly mis-mapped a different SSAFY symbol (3AV, 4WAYVALVE, GF, ...)
# into the trained class. We mark those detections so downstream cannot
# auto-import them.
V2_ONLY_CLASSES = frozenset({"GATE"})


# ---------------------------------------------------------------------------
# Dedup
# ---------------------------------------------------------------------------

def _bbox_iou(a: dict, b: dict) -> float:
    """IoU between two ``bounding_box`` dicts ({topX, topY, bottomX, bottomY})."""
    ax1, ay1, ax2, ay2 = a["topX"], a["topY"], a["bottomX"], a["bottomY"]
    bx1, by1, bx2, by2 = b["topX"], b["topY"], b["bottomX"], b["bottomY"]
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    a_area = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    b_area = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = a_area + b_area - inter
    return inter / union if union > 0 else 0.0


def _centre_distance(a: dict, b: dict) -> float:
    """Euclidean distance between bbox centres."""
    acx = (a["topX"] + a["bottomX"]) / 2.0
    acy = (a["topY"] + a["bottomY"]) / 2.0
    bcx = (b["topX"] + b["bottomX"]) / 2.0
    bcy = (b["topY"] + b["bottomY"]) / 2.0
    return ((acx - bcx) ** 2 + (acy - bcy) ** 2) ** 0.5


def _is_duplicate(
    yolo_obj: dict,
    dxf_objects: list[dict],
    iou_thr: float = 0.30,
    dist_thr_px: float = 40.0,
) -> bool:
    """True if ``yolo_obj`` overlaps any DXF asset above the duplicate
    threshold. Either condition (IoU above ``iou_thr`` OR centre distance
    below ``dist_thr_px``) is sufficient — we're being permissive on the
    "this is the same thing" side, because false positives in the merge
    add bogus duplicate assets, while false negatives just lose us a
    small accuracy bump on overlapping detections.
    """
    yb = yolo_obj["bounding_box"]
    for dxf_obj in dxf_objects:
        db = dxf_obj.get("bounding_box")
        if not db:
            continue
        if _bbox_iou(yb, db) >= iou_thr:
            return True
        if _centre_distance(yb, db) <= dist_thr_px:
            return True
    return False


# ---------------------------------------------------------------------------
# Schema adapter — image-pipeline node → DXF-pipeline object
# ---------------------------------------------------------------------------

def _yolo_node_to_dxf_object(
    node: dict, idx_offset: int,
) -> dict:
    """Convert one ``analyze_image_to_structure`` node to the schema the
    DXF pipeline emits (used by ``build_structure``, DEXPI exporter, UI)."""
    bb = node.get("bbox") or [0.0, 0.0, 0.0, 0.0]
    loc = node.get("location") or [0.0, 0.0]
    x1, y1, x2, y2 = (float(v) for v in (bb + [0, 0, 0, 0])[:4])
    cx = float(loc[0]) if len(loc) > 0 else (x1 + x2) / 2.0
    cy = float(loc[1]) if len(loc) > 1 else (y1 + y2) / 2.0
    return {
        "Model": str(node.get("model", "")),
        "Location": {"x": round(cx, 1), "y": round(cy, 1)},
        "bounding_box": {
            "topX": round(x1, 1), "topY": round(y1, 1),
            "bottomX": round(x2, 1), "bottomY": round(y2, 1),
        },
        "text_associated": str(node.get("tag", "") or ""),
        "tag_source": "ai_inferred",
        "ai_confidence": float(node.get("conf", 0.0)),
        "Connected_object": [],
        # numeric id_offset keeps ids unique against DXF-side objects
        "id": idx_offset + int(str(node.get("id", "n0"))[1:] or 0),
    }


# ---------------------------------------------------------------------------
# Confidence grading
# ---------------------------------------------------------------------------

def _grade(obj: dict) -> str:
    """One of: ``verified`` / ``high`` / ``medium`` / ``low``.

    The downstream drawing tool can map these to import policies:
      verified → auto-import (no review)
      high     → auto-import with a green tick
      medium   → import but flag for visual sanity check
      low      → suppress unless user opts in
    """
    src = obj.get("tag_source", "")
    if src in ("insert", "attrib"):
        return "verified"
    if src == "text_detected":
        return "high"
    if src == "ai_inferred" and obj.get("Model") in V2_ONLY_CLASSES:
        return "medium"
    conf = float(obj.get("ai_confidence", 0.0) or 0.0)
    if conf >= 0.70:
        return "high"
    if conf >= 0.40:
        return "medium"
    return "low"


# ---------------------------------------------------------------------------
# Auto sanity check
# ---------------------------------------------------------------------------

def validate_structure(structure: dict) -> dict:
    """Run cheap automated sanity checks. Returns a dict the caller can
    drop into ``structure["validation"]``. Never raises — every check
    that fails is just a flag.
    """
    objs = structure.get("objects", []) or []
    image = structure.get("image") or {}
    img_w = float(image.get("width", 0) or 0)
    img_h = float(image.get("height", 0) or 0)
    img_area = max(1.0, img_w * img_h)

    n = len(objs)
    if n == 0:
        return {"checks": {}, "ok": True, "n_assets": 0,
                "warnings": ["no assets extracted"]}

    # 1) bbox area sanity — assets shouldn't be > 5 % of the page or < 0.001 %
    too_big = 0
    too_small = 0
    for o in objs:
        bb = o.get("bounding_box") or {}
        w = max(0.0, float(bb.get("bottomX", 0)) - float(bb.get("topX", 0)))
        h = max(0.0, float(bb.get("bottomY", 0)) - float(bb.get("topY", 0)))
        a = w * h
        frac = a / img_area
        if frac > 0.05:
            too_big += 1
        elif frac < 1e-5:
            too_small += 1

    # 2) confidence-grade distribution
    grades: dict[str, int] = {"verified": 0, "high": 0, "medium": 0, "low": 0}
    for o in objs:
        g = o.get("confidence_grade") or _grade(o)
        grades[g] = grades.get(g, 0) + 1

    # 3) tag pattern (best-effort) — verified assets should mostly have a tag
    verified_with_tag = sum(
        1 for o in objs
        if o.get("confidence_grade") == "verified" and o.get("text_associated")
    )
    verified_count = grades.get("verified", 0)
    tag_ratio = (
        verified_with_tag / verified_count if verified_count else 1.0
    )

    warnings: list[str] = []
    if too_big > 0:
        warnings.append(f"{too_big} bboxes > 5% of canvas (possible frame/legend)")
    if too_small > n * 0.10:
        warnings.append(f"{too_small} bboxes < 0.001% of canvas (possible noise)")
    if grades["low"] / n > 0.20:
        warnings.append(f"{grades['low']}/{n} low-confidence assets (>20%)")
    if verified_count > 0 and tag_ratio < 0.5:
        warnings.append(
            f"only {verified_with_tag}/{verified_count} verified assets carry a tag",
        )

    return {
        "n_assets": n,
        "grade_distribution": grades,
        "verified_with_tag_ratio": round(tag_ratio, 3),
        "bbox_too_big": too_big,
        "bbox_too_small": too_small,
        "warnings": warnings,
        "ok": len(warnings) == 0,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def build_hybrid_structure_from_dxf(
    dxf_path: str | Path,
    *,
    render_dpi: int = 450,
    iou_thr: float = 0.30,
    dist_thr_px: float = 40.0,
    yolo_conf: float = 0.25,
    yolo_tile: int = 640,
    yolo_overlap: int = 128,
    enable_ai_fallback: bool = True,
) -> dict:
    """Run the hybrid extraction. Returns the same JSON shape as
    :func:`build_structure_from_dxf` plus extra metadata.

    Steps:
      1. INSERT-based extraction (100 % accurate).
      2. Render the DXF to a temporary PNG at ``render_dpi``.
      3. Run v2 YOLO + SAHI tile/merge on that PNG.
      4. Drop YOLO detections that overlap any INSERT (dedup).
      5. Append the surviving YOLO detections as ``ai_inferred`` assets.
      6. Tag every asset with a ``confidence_grade``.
      7. Run :func:`validate_structure`; embed the result.

    The temp PNG is removed in ``finally`` so confidential drawing data
    does not linger on disk.
    """
    dxf_path = str(dxf_path)

    # ---- 1) INSERT-based extraction ---------------------------------------
    structure_dxf = build_structure_from_dxf(dxf_path)
    # Pre-stamp existing assets with tag_source if missing
    for o in structure_dxf.get("objects", []):
        o.setdefault("tag_source", "insert")

    insert_count = len(structure_dxf.get("objects", []))

    # Short-circuit when AI fallback is disabled — return INSERT + text_detected
    # only. GT review (2026-05-11) showed v2 raster fallback hit 40% precision
    # on its 5 detections (3 fake out of 5), so a clean default is preferable.
    if not enable_ai_fallback:
        for o in structure_dxf.get("objects", []):
            o["confidence_grade"] = _grade(o)
        out = dict(structure_dxf)
        out["objects"] = list(structure_dxf.get("objects", []))
        out["counts"] = dict(out.get("counts") or {})
        out["counts"]["assets"] = len(out["objects"])
        out["counts"]["assets_insert"] = insert_count
        out["counts"]["assets_ai_inferred"] = 0
        out["counts"]["yolo_raw"] = 0
        out["counts"]["yolo_after_nms"] = 0
        out["source"] = "dxf_insert_text_only"
        out["render_dpi"] = None
        out["dedup"] = None
        out["validation"] = validate_structure(out)
        return out

    # ---- 2) Render DXF to PNG ---------------------------------------------
    doc = ezdxf.readfile(dxf_path)
    rendered = render_dxf(doc, dpi=render_dpi)

    tmp = tempfile.NamedTemporaryFile(
        delete=False, suffix=".png", dir="/tmp", prefix="hybrid_dxf_",
    )
    yolo_struct: dict[str, Any] = {}
    try:
        tmp.write(rendered.png_bytes)
        tmp.flush()
        tmp.close()

        # ---- 3) Run YOLO on the render ------------------------------------
        try:
            yolo_struct = analyze_image_to_structure(
                Path(tmp.name),
                conf=yolo_conf,
                tile=yolo_tile,
                overlap=yolo_overlap,
                apply_post_filters=True,
            )
        except Exception as e:
            # YOLO failures shouldn't take the whole hybrid request down —
            # we still return the (perfectly valid) INSERT-only result.
            yolo_struct = {
                "nodes": [], "canvas": {"width": rendered.px_w, "height": rendered.px_h},
                "meta": {"error": f"{type(e).__name__}: {e}"},
            }
    finally:
        try:
            os.remove(tmp.name)
        except Exception:
            pass

    yolo_nodes = yolo_struct.get("nodes", []) or []

    # The DXF pipeline reports asset bboxes in the rendered PNG's pixel
    # space (it renders internally at dpi=200 by default). We must
    # rescale: the INSERT bboxes from build_structure_from_dxf are in
    # *that* render's pixel space, the YOLO bboxes are in *our* render's
    # space (dpi=render_dpi). Resolve by rescaling DXF bboxes to the
    # YOLO render's space using the canvas size ratio.
    dxf_canvas = (structure_dxf.get("image") or {})
    dxf_w = float(dxf_canvas.get("width", 0) or 0)
    dxf_h = float(dxf_canvas.get("height", 0) or 0)
    yolo_w = float(yolo_struct.get("canvas", {}).get("width", rendered.px_w))
    yolo_h = float(yolo_struct.get("canvas", {}).get("height", rendered.px_h))
    if dxf_w > 0 and dxf_h > 0 and yolo_w > 0 and yolo_h > 0:
        sx = yolo_w / dxf_w
        sy = yolo_h / dxf_h
    else:
        sx = sy = 1.0

    # Build a comparison-ready list of DXF objects with bboxes in YOLO space
    dxf_objects_yolo_space: list[dict] = []
    for o in structure_dxf.get("objects", []):
        bb = o.get("bounding_box") or {}
        dxf_objects_yolo_space.append({
            "Model": o.get("Model"),
            "bounding_box": {
                "topX": float(bb.get("topX", 0)) * sx,
                "topY": float(bb.get("topY", 0)) * sy,
                "bottomX": float(bb.get("bottomX", 0)) * sx,
                "bottomY": float(bb.get("bottomY", 0)) * sy,
            },
        })

    # ---- 4-5) Dedup & append ai_inferred ----------------------------------
    appended: list[dict] = []
    id_base = max((int(o.get("id", 0) or 0) for o in structure_dxf.get("objects", [])), default=0) + 1
    for i, node in enumerate(yolo_nodes):
        obj = _yolo_node_to_dxf_object(node, idx_offset=id_base + i)
        if _is_duplicate(obj, dxf_objects_yolo_space,
                         iou_thr=iou_thr, dist_thr_px=dist_thr_px):
            continue
        # Convert YOLO-space bbox back into DXF-pipeline pixel space
        if sx > 0 and sy > 0:
            bb = obj["bounding_box"]
            obj["bounding_box"] = {
                "topX": round(bb["topX"] / sx, 1),
                "topY": round(bb["topY"] / sy, 1),
                "bottomX": round(bb["bottomX"] / sx, 1),
                "bottomY": round(bb["bottomY"] / sy, 1),
            }
            obj["Location"] = {
                "x": round(obj["Location"]["x"] / sx, 1),
                "y": round(obj["Location"]["y"] / sy, 1),
            }
        appended.append(obj)

    # ---- 6) Confidence grading on every asset -----------------------------
    all_objects = list(structure_dxf.get("objects", [])) + appended
    for o in all_objects:
        if (o.get("tag_source") == "ai_inferred"
                and o.get("Model") in V2_ONLY_CLASSES):
            o["ai_class_unknown_in_ssafy"] = True
        o["confidence_grade"] = _grade(o)

    # ---- 7) Run sanity validation -----------------------------------------
    out = dict(structure_dxf)
    out["objects"] = all_objects
    out["counts"] = dict(out.get("counts") or {})
    out["counts"]["assets"] = len(all_objects)
    out["counts"]["assets_insert"] = insert_count
    out["counts"]["assets_ai_inferred"] = len(appended)
    out["counts"]["yolo_raw"] = int(yolo_struct.get("meta", {}).get("n_raw", 0))
    out["counts"]["yolo_after_nms"] = int(yolo_struct.get("meta", {}).get("n_after_nms", 0))
    out["source"] = "dxf+ai_hybrid"
    out["render_dpi"] = render_dpi
    out["dedup"] = {"iou_thr": iou_thr, "dist_thr_px": dist_thr_px}
    out["validation"] = validate_structure(out)
    return out
