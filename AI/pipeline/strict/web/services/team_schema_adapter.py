# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Adapter from our internal hybrid/DXF structure to the SSAFY team's
``DrawingAnalysisDocument`` schema.

Why this file exists
====================

Our pipeline (``web/services/dxf_structure.py`` + ``hybrid_extract.py``)
emits an ``objects[]``-flavoured JSON tuned for the legacy spec
(``{summary, equipment, connections}``-ish). The SSAFY team's WPF
frontend, however, parses a richer schema documented in
``frontend/Services/Analysis/Dtos/DrawingAnalysisDocumentDto.cs``::

    {
      "schemaVersion": "1.0",
      "metadata": {
        "sourceFile": ..., "parseDate": ...,
        "coordinateSystem": "pixel",
        "drawingExtents": {"x":0,"y":0,"width":W,"height":H},
        "totals": {"symbols":N, "pipes":..., "texts":..., "connections":..., "orphanPipes":...}
      },
      "symbols": [{
        "id": "S1", "layer": null,
        "bbox": {"xmin":..,"ymin":..,"xmax":..,"ymax":..,"width":..,"height":..},
        "center": {"x":..,"y":..},
        "class_image": "AV", "class_text": "", "class_final": "AV",
        "class_evidence": {"rule":"insert", ...},
        "tag": "AV-101", "tag_parsed": {"prefix":"AV","num":"101","suffix":null},
        "category":"valve", "state":"", "rotation":0,
        "ports":[], "conf":{"detect":1.0,"class":1.0,"match":1.0,"geometry":1.0},
        "source":"insert", "class_hint": "verified"
      }],
      "edges": [...],
      "texts": [...],
      "connections": [...],
      "warnings": [...]
    }

This adapter is a **pure transformation** — no I/O, no model calls.
Both the existing JSON output and the team schema can be produced from
the same hybrid result.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# Crude SSAFY class → category mapping (extend as needed, frontend treats
# unknown categories as "uncategorised" but they still render).
_CATEGORY_BY_PREFIX = {
    "AV": "valve", "BV": "valve", "CV": "valve", "FCV": "valve",
    "MV": "valve", "PRV": "valve", "TOV": "valve", "3AV": "valve",
    "GATE": "valve", "GLOBE": "valve",
    "PUMP": "equipment", "ESH_HEAT EXCHANGER": "equipment",
    "DAMPER": "equipment", "GF": "equipment",
    "ESH_reducer": "fitting", "ESH_si_dcs": "instrument",
    "TANK": "equipment",
}

# Tag parsing — handles "AV-101", "TIC-25A", "LS-3" etc.
_TAG_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)[-_ ]*(\d+)([A-Za-z]+)?\s*$")


def _parse_tag(tag: str) -> dict | None:
    if not tag:
        return None
    m = _TAG_RE.match(tag.strip())
    if not m:
        return None
    return {
        "prefix": m.group(1).upper(),
        "num": m.group(2),
        "suffix": m.group(3) or None,
    }


def _category(model: str) -> str:
    if not model:
        return ""
    upper = model.strip().upper()
    for k, v in _CATEGORY_BY_PREFIX.items():
        if upper.startswith(k.upper()):
            return v
    return ""


def _bbox_dxf_to_team(bb: dict | None) -> dict:
    """``{topX,topY,bottomX,bottomY}`` → ``{xmin,ymin,xmax,ymax,width,height}``."""
    if not bb:
        return {"xmin": 0, "ymin": 0, "xmax": 0, "ymax": 0, "width": 0, "height": 0}
    xmin = float(bb.get("topX", 0))
    ymin = float(bb.get("topY", 0))
    xmax = float(bb.get("bottomX", 0))
    ymax = float(bb.get("bottomY", 0))
    return {
        "xmin": round(xmin, 2),
        "ymin": round(ymin, 2),
        "xmax": round(xmax, 2),
        "ymax": round(ymax, 2),
        "width": round(max(0.0, xmax - xmin), 2),
        "height": round(max(0.0, ymax - ymin), 2),
    }


def _conf_block(obj: dict) -> dict:
    """Map ``tag_source`` + ``ai_confidence`` → unified ``conf`` block."""
    src = obj.get("tag_source", "")
    if src in ("insert", "attrib"):
        # DXF-direct → 1.0 across the board (data is exact).
        return {"detect": 1.0, "class": 1.0, "match": 1.0, "geometry": 1.0}
    ai = float(obj.get("ai_confidence", 0.0) or 0.0)
    return {
        "detect": round(ai, 4),
        "class": round(ai, 4),
        # Match/geometry are unknown for AI-inferred → null is honest.
        "match": None,
        "geometry": None,
    }


def _grade_to_class_hint(obj: dict) -> str:
    """Surface the confidence grade (verified/high/medium/low) where the
    frontend can pick it up. The DTO has a ``class_hint`` field; we use it."""
    return obj.get("confidence_grade", "")


def _class_evidence(obj: dict) -> dict:
    """Compose ``class_evidence`` from our tag_source / ai_confidence."""
    src = obj.get("tag_source", "")
    return {
        "text_match": obj.get("text_associated", "") or "",
        "prefix_match": None,
        "rule": src,
        "detect_conf": float(obj.get("ai_confidence", 0.0) or 0.0)
        if src not in ("insert", "attrib")
        else 1.0,
        "class_conf": None,
        "match_conf": None,
    }


def _symbol_id(idx: int) -> str:
    return f"S{idx + 1}"


def _text_id(idx: int) -> str:
    return f"T{idx + 1}"


def _edge_id(idx: int) -> str:
    return f"E{idx + 1}"


def _connection_id(idx: int) -> str:
    return f"C{idx + 1}"


def to_team_schema(
    structure: dict,
    *,
    source_file: str | Path | None = None,
    schema_version: str = "1.0",
) -> dict:
    """Convert one of our internal structure dicts (DXF, hybrid, or image)
    to the team's ``DrawingAnalysisDocument`` JSON.

    The function is total: missing fields are filled with their JSON
    defaults (``""`` / ``0`` / ``[]``) so the WPF deserializer never
    encounters a null where it expects a value type.
    """
    # ---- Symbols ----------------------------------------------------------
    objs: list[dict] = list(structure.get("objects", []) or [])

    # Build a stable id → symbol map first; we need it for connections.
    id_by_index: list[str] = [_symbol_id(i) for i in range(len(objs))]

    symbols_out: list[dict] = []
    for i, obj in enumerate(objs):
        bb = obj.get("bounding_box") or {}
        loc = obj.get("Location") or {}
        cls = str(obj.get("Model", "") or "")
        symbols_out.append({
            "id": id_by_index[i],
            "layer": None,
            "bbox": _bbox_dxf_to_team(bb),
            "center": {
                "x": round(float(loc.get("x", 0.0)), 2),
                "y": round(float(loc.get("y", 0.0)), 2),
            },
            "class_image": cls,
            "class_text": "",
            "class_final": cls,
            "class_evidence": _class_evidence(obj),
            "tag": str(obj.get("text_associated", "") or ""),
            "tag_parsed": _parse_tag(str(obj.get("text_associated", ""))),
            "category": _category(cls),
            "state": str(obj.get("state", "") or ""),
            "rotation": float(obj.get("rotation", 0.0) or 0.0),
            "ports": [],
            "conf": _conf_block(obj),
            "source": str(obj.get("tag_source", "") or ""),
            "class_hint": _grade_to_class_hint(obj),
        })

    # ---- Texts ------------------------------------------------------------
    texts_in = structure.get("texts", []) or []
    texts_out: list[dict] = []
    for i, t in enumerate(texts_in):
        # DXF normalised-coords texts → pixel-space using image extents
        img = structure.get("image") or {}
        W = float(img.get("width", 1) or 1)
        H = float(img.get("height", 1) or 1)
        # Some text records come pre-pixelised, some normalised. Detect
        # by checking if any coord is < 1.5.
        topX = float(t.get("topX", 0) or 0)
        topY = float(t.get("topY", 0) or 0)
        bottomX = float(t.get("bottomX", 0) or 0)
        bottomY = float(t.get("bottomY", 0) or 0)
        if max(abs(topX), abs(topY), abs(bottomX), abs(bottomY)) <= 1.5:
            topX *= W; topY *= H; bottomX *= W; bottomY *= H

        bbox_obj = {
            "xmin": round(topX, 2),
            "ymin": round(topY, 2),
            "xmax": round(bottomX, 2),
            "ymax": round(bottomY, 2),
            "width": round(max(0.0, bottomX - topX), 2),
            "height": round(max(0.0, bottomY - topY), 2),
        }
        center = {
            "x": round((topX + bottomX) / 2.0, 2),
            "y": round((topY + bottomY) / 2.0, 2),
        }
        texts_out.append({
            "id": _text_id(i),
            "content": str(t.get("text", "") or ""),
            "confidence": None,
            "bbox": bbox_obj,
            "center": center,
            "tag_type": "",
            "source": "dxf_text",
            "mapped_to": "",
            "attrib_tag": "",
            "layer": str(t.get("layer", "") or ""),
        })

    # ---- Connections + edges (derived from object.Connected_object) ------
    # Our pipeline keeps a per-object Connected_object list of connected
    # neighbour Models. Frontend wants edges (with polyline) and a flat
    # connections list. We don't have polylines for these graph-level
    # links, so edges remains empty (lines[] could populate it but our
    # line records are minimal); connections gets one entry per directed
    # neighbour pair.
    name_to_ids: dict[str, list[str]] = {}
    for i, obj in enumerate(objs):
        name_to_ids.setdefault(str(obj.get("Model", "")), []).append(id_by_index[i])

    connections_out: list[dict] = []
    seen_pairs: set[tuple[str, str]] = set()
    for i, obj in enumerate(objs):
        conns = obj.get("connections_detail") or []
        if not conns:
            for nb_name in obj.get("Connected_object", []) or []:
                conns.append({"Model": str(nb_name), "flow_direction": "unknown"})
        for c in conns:
            nbs = name_to_ids.get(str(c.get("Model", "")), [])
            for nb_id in nbs:
                if nb_id == id_by_index[i]:
                    continue
                pair = (id_by_index[i], nb_id)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                connections_out.append({
                    "id": _connection_id(len(connections_out)),
                    "from_node": id_by_index[i],
                    "to_node": nb_id,
                    "via": "graph",
                    "via_component": None,
                    "via_pipe_count": None,
                    "conf": {
                        "detect": None, "class": None,
                        "match": None, "geometry": None,
                    },
                })

    # Edges = empty for now (no polyline data in our graph output).
    edges_out: list[dict] = []

    # ---- Warnings ---------------------------------------------------------
    warnings_out: list[dict] = []
    val = structure.get("validation") or {}
    for w in val.get("warnings", []) or []:
        warnings_out.append({
            "code": "VALIDATION",
            "severity": "info",
            "message": str(w),
            "source": "hybrid_extract.validate_structure",
            "target_id": "",
        })

    # ---- Metadata ---------------------------------------------------------
    img = structure.get("image") or {}
    W = float(img.get("width", 0) or 0)
    H = float(img.get("height", 0) or 0)
    counts = structure.get("counts") or {}
    src_path = (
        str(source_file) if source_file is not None
        else str(structure.get("dxf_path", "") or structure.get("source", ""))
    )

    metadata = {
        "sourceFile": src_path,
        "parseDate": datetime.now(timezone.utc).isoformat(),
        "coordinateSystem": "pixel",
        "drawingExtents": {"x": 0, "y": 0, "width": W, "height": H},
        "totals": {
            "symbols": int(counts.get("assets", len(symbols_out))),
            "pipes": int(counts.get("lines", 0) or 0),
            "texts": int(counts.get("texts", len(texts_out))),
            "connections": len(connections_out),
            "orphanPipes": 0,
        },
    }

    out: dict[str, Any] = {
        "schemaVersion": schema_version,
        "metadata": metadata,
        "symbols": symbols_out,
        "edges": edges_out,
        "texts": texts_out,
        "connections": connections_out,
        "warnings": warnings_out,
    }
    # Preserve hybrid-specific quality info as ssafy:* extension fields so
    # the frontend can show grade dots without needing schema changes.
    out["ssafyExtensions"] = {
        "source": str(structure.get("source", "")),
        "render_dpi": structure.get("render_dpi"),
        "dedup": structure.get("dedup"),
        "validation": val,
        "counts": counts,
    }
    return out
