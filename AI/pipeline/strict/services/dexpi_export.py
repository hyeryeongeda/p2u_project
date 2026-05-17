# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Minimal DEXPI-flavoured XML exporter.

DEXPI (Data Exchange for the Process Industry) is the emerging ISO
standard for machine-readable P&ID / engineering graphics. Producing a
fully-compliant DEXPI file requires mapping each symbol to the official
ProteusXML / DEXPI class IDs and wiring plant hierarchy (Unit → Train →
Equipment → PipingNetwork), which is well out of scope for a single
session.

What we produce here is a **DEXPI-flavoured** XML: the element names and
attribute shapes follow the DEXPI vocabulary (``Equipment``,
``ProcessInstrument``, ``ActuatedValve``, ``PipingConnection``) so any
downstream tool familiar with DEXPI can ingest the extraction result,
but we don't claim full schema compliance. The hierarchy depth is
flattened to one ``PlantSection`` for demo purposes.

The structure dict we consume is the same ``build_structure`` output,
so nothing changes for the extraction pipeline.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from xml.dom import minidom


def _classify(model: str) -> str:
    """Bucket a SSAFY block name into a DEXPI-style element type."""
    m = model.lower()
    if m.startswith("mv(") or m in ("gate", "cv", "bv", "tov"):
        return "OperatedValve"
    if m.startswith(("acv", "av", "fcv", "3av", "4wayvalve", "prv")):
        return "ActuatedValve"
    if "sensor" in m or m.startswith(("esh_si_", "esh_lk_", "esh_exhaust")):
        return "ProcessInstrument"
    if "reducer" in m:
        return "PipeReducer"
    if "heat exchanger" in m or m.startswith("esh_heat"):
        return "HeatExchanger"
    if "pump" in m:
        return "Pump"
    if m in ("gf",):
        return "Filter"
    if "bubble" in m or "damper" in m:
        return "Equipment"
    return "Equipment"


def structure_to_dexpi_xml(structure: dict) -> str:
    """Render the structure as DEXPI-inspired XML.

    Root element ``<PlantModel>`` with:
      - ``<MetaData>``: provenance (filename, timestamp, counts)
      - ``<PlantSection>``: one section containing all equipment
      - Each asset becomes an element named by its DEXPI class, with
        ``@TagName``, ``@PositionX``, ``@PositionY``, and child
        ``<ConnectedTo>`` entries for every Connected_object link.
    """
    # Root: no default xmlns so pyDEXPI's non-namespaced findall() works.
    # Keep the ssafy:* prefix declared for our extension attributes.
    root = ET.Element("PlantModel", {
        "xmlns:ssafy": "https://ssafy.example.com/pid",
        "Version": "2.0-flavour",
    })

    # --- PlantInformation (Proteus 1.3 header, makes pyDEXPI loadable) -
    # pyDEXPI ProteusSerializer reads these attrs; without them load_xml
    # raises before getting to the equipment pass.
    now = datetime.now(timezone.utc)
    ET.SubElement(root, "PlantInformation", {
        "Application": "Dexpi",
        "ApplicationVersion": "1.3",
        "Discipline": "PID",
        "Date": now.strftime("%Y-%m-%d"),
        "Time": now.strftime("%H:%M:%S.000"),
        "OriginatingSystem": "YH-Ai pid-pipeline",
        "OriginatingSystemVendor": "SSAFY S306",
        "OriginatingSystemVersion": "0.1",
        "SchemaVersion": "3.3",
    })

    # --- MetaData ------------------------------------------------------
    meta = ET.SubElement(root, "MetaData")
    ET.SubElement(meta, "Source").text = str(structure.get("source", "dxf"))
    ET.SubElement(meta, "SourceFile").text = str(
        structure.get("uploaded_filename")
        or structure.get("dxf_path")
        or structure.get("sample_id", "")
    )
    img = structure.get("image", {})
    ET.SubElement(meta, "CanvasWidth").text = str(img.get("width", 0))
    ET.SubElement(meta, "CanvasHeight").text = str(img.get("height", 0))
    counts = structure.get("counts", {})
    for k, v in counts.items():
        ET.SubElement(meta, "Count", Key=k).text = str(v)

    # --- PlantSection (flat single-section for demo) -------------------
    section = ET.SubElement(root, "PlantSection", ID="SSAFY-SECTION-1",
                            Name="Extracted Section")

    # Build a stable ID per asset so ConnectedTo can reference by ID
    id_map: dict[int, str] = {}
    for i, obj in enumerate(structure.get("objects", [])):
        id_map[i] = f"A{i + 1:04d}"

    # One element per asset, categorised by DEXPI class
    for i, obj in enumerate(structure.get("objects", [])):
        model = str(obj.get("Model", ""))
        tag = str(obj.get("text_associated", "") or "")
        loc = obj.get("Location", {})
        bb = obj.get("bounding_box", {})

        element_name = _classify(model)
        attrs = {
            "ID": id_map[i],
            "ComponentClass": element_name,
            "TagName": tag,
            "ssafy:BlockName": model,
            "PositionX": str(round(loc.get("x", 0), 2)),
            "PositionY": str(round(loc.get("y", 0), 2)),
        }
        if bb:
            attrs["BBoxTopX"] = str(round(bb.get("topX", 0), 2))
            attrs["BBoxTopY"] = str(round(bb.get("topY", 0), 2))
            attrs["BBoxBottomX"] = str(round(bb.get("bottomX", 0), 2))
            attrs["BBoxBottomY"] = str(round(bb.get("bottomY", 0), 2))
        src = obj.get("tag_source")
        if src:
            attrs["ssafy:TagSource"] = src
        # Confidence grade lets the receiving CAD/drawing tool branch
        # without a human reviewer. verified = auto-import; high =
        # auto-import with marker; medium = needs visual sanity; low =
        # suppressed by default.
        grade = obj.get("confidence_grade")
        if grade:
            attrs["ssafy:ConfidenceGrade"] = grade
        ai_conf = obj.get("ai_confidence")
        if ai_conf is not None:
            attrs["ssafy:AIConfidence"] = f"{float(ai_conf):.3f}"

        el = ET.SubElement(section, element_name, attrs)

        # Connections — DEXPI uses PipingConnection, but for the simplified
        # flat output we emit lightweight ConnectedTo references.
        for conn_model in obj.get("Connected_object", []) or []:
            ET.SubElement(el, "ConnectedTo", {"ComponentClass": _classify(conn_model),
                                              "Model": str(conn_model)})

    rough = ET.tostring(root, encoding="unicode")
    return minidom.parseString(rough).toprettyxml(indent="  ")


# ---------------------------------------------------------------------------
# Track B image-structure adapter
# ---------------------------------------------------------------------------
#
# The image pipeline (web/services/image_analyze.py) emits a flatter
# JSON shape than the DXF structure builder (it has no edges, no
# tag_source, and bbox is a 4-tuple instead of a dict). To keep one
# DEXPI exporter, we translate that shape into the dict form
# ``structure_to_dexpi_xml`` already understands.


def _image_structure_to_legacy(structure: dict) -> dict:
    """Adapt the image-pipeline structure to the DXF-structure shape.

    Lossless for the fields DEXPI cares about (model, tag, location,
    bbox). Drops nothing — fields the legacy schema doesn't have are
    ignored by the renderer.
    """
    canvas = structure.get("canvas", {}) or {}
    objects: list[dict] = []
    for n in structure.get("nodes", []) or []:
        bb = n.get("bbox") or [0, 0, 0, 0]
        loc = n.get("location") or [0, 0]
        if len(bb) >= 4:
            top_x, top_y, bottom_x, bottom_y = bb[:4]
        else:
            top_x = top_y = bottom_x = bottom_y = 0
        objects.append({
            "Model": n.get("model", ""),
            "Location": {"x": loc[0] if len(loc) > 0 else 0,
                         "y": loc[1] if len(loc) > 1 else 0},
            "bounding_box": {
                "topX": top_x, "topY": top_y,
                "bottomX": bottom_x, "bottomY": bottom_y,
            },
            "text_associated": n.get("tag", "") or "",
            "tag_source": "image",
            "Connected_object": [],
        })
    meta = structure.get("meta", {}) or {}
    return {
        "source": "image",
        "uploaded_filename": structure.get("drawing_id", ""),
        "image": {
            "width": int(canvas.get("width", 0)),
            "height": int(canvas.get("height", 0)),
        },
        "counts": {
            "symbols": len(objects),
            "lines": 0,
            "texts": 0,
            "assets": len(objects),
            "n_raw": int(meta.get("n_raw", 0)),
            "n_after_nms": int(meta.get("n_after_nms", 0)),
        },
        "objects": objects,
    }


def image_structure_to_dexpi_xml(structure: dict) -> str:
    """Render an image-pipeline JSON as DEXPI-flavoured XML.

    Convenience wrapper: translates the Track B node list into the
    DXF-structure shape, then defers to :func:`structure_to_dexpi_xml`.
    """
    return structure_to_dexpi_xml(_image_structure_to_legacy(structure))
