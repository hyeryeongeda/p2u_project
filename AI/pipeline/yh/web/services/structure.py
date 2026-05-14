# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""Structure extraction service — compiles the PPTX-spec JSON from a P&ID.

Given a rendered P&ID image, this service runs the full pipeline
(M4 YOLO -> M5 Hough -> M6 EasyOCR -> M7 topology) and emits the
schema defined in the project brief (slide 4):

    {
      "objects": [
        {
          "Model": "<class name>",
          "Location": {"x": <px>, "y": <px>},
          "Connected_object": ["<class>", ...]
        },
        ...
      ]
    }

Each asset from ``construct_graph`` becomes one object. The location is
the bbox center; Connected_object lists the labels of the symbols the
asset is topologically connected to (flow-agnostic).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from xml.dom import minidom

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m4_symbol.label import Label
from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m6_ocr.symbol_and_text_associated import SymbolAndTextAssociated
from pid_pipeline.m6_ocr.text_recognized import TextRecognized
from pid_pipeline.m7_topology.graph_construction import construct_graph


# M7 was ported from Azure which uses hierarchical labels ("Equipment/Pump",
# "Instrument/Valve/Globe"). Flat detector labels (SSAFY synthetic set, and
# the digitize_pid public dataset) need rewriting to those prefixes so that
# pre_find_symbol_connectivities can classify symbols as asset / valve /
# flow-direction anchors. Without the map, assets=0 even when detections>0.
SSAFY_LABEL_MAP: dict[str, str] = {
    # === SSAFY / 세메스 — 밸브 (Instrument/Valve/*) ===
    "ACV": "Instrument/Valve/Control",
    "AV": "Instrument/Valve/Auto",
    "AV(F.O)": "Instrument/Valve/Auto_FailOpen",
    "AV(NO)": "Instrument/Valve/Auto_NormallyOpen",
    "GATE": "Instrument/Valve/Gate",
    "MV(NC)": "Instrument/Valve/Manual_NC",
    "MV(NO)": "Instrument/Valve/Manual_NO",
    "3AV": "Instrument/Valve/ThreeWay_Auto",
    "4WAYVALVE": "Instrument/Valve/FourWay",
    "CV": "Instrument/Valve/Check",
    "BV": "Instrument/Valve/Ball",
    "TOV": "Instrument/Valve/Toggle",
    "FCV": "Instrument/Valve/FlowControl",
    # === SSAFY / 세메스 — 센서·계측 (Instrument/Sensor/*) ===
    "ESH_LEVEL SENSOR-1": "Instrument/Sensor/Level",
    "ESH_si_dcs(S)": "Instrument/Sensor/DCS",
    "ESH_si_lfi(S)": "Instrument/Sensor/LFI",
    "ESH_lk_p(S)": "Instrument/Sensor/LeakPressure",
    "ESH_concent meter": "Instrument/Sensor/Concentration",
    "ESH_Exhaust Sensor": "Instrument/Sensor/Exhaust",
    # === SSAFY / 세메스 — 장비·배관 부품 (Equipment/*) ===
    "ESH_reducer": "Equipment/Reducer",
    "ESH_HEAT EXCHANGER": "Equipment/HeatExchanger",
    "ESH_Bubble Capture_BC": "Equipment/BubbleCapture",
    "ESH_belp": "Equipment/Belp",
    "ESH_DI GUN": "Equipment/DI_Gun",
    "ESH_QUICK CONNECTOR": "Equipment/QuickConnector",
    "ESH_ITL": "Equipment/ITL",
    "ESH_vcr": "Equipment/VCR",
    "PUMP(BELLOWS)": "Equipment/Pump/Bellows",
    "DAMPER(AIR)": "Equipment/Damper_Air",
    "GF": "Equipment/GasFilter",
    "PRV": "Instrument/Valve/PressureRelief",
    # digitize_pid public dataset — 32 classes (data/interim/digitize_pid_tiles/data.yaml)
    # Valves → Instrument/Valve/*
    "ball_valve": "Instrument/Valve/Ball",
    "butterfly_valve": "Instrument/Valve/Butterfly",
    "check_valve": "Instrument/Valve/Check",
    "control_valve": "Instrument/Valve/Control_Auto",
    "diaphragm_valve": "Instrument/Valve/Diaphragm",
    "gate_valve": "Instrument/Valve/Gate_Std",
    "globe_valve": "Instrument/Valve/Globe",
    "needle_valve": "Instrument/Valve/Needle",
    "plug_valve": "Instrument/Valve/Plug",
    "pressure_relief_valve": "Instrument/Valve/PressureRelief",
    "safety_valve": "Instrument/Valve/Safety",
    "three_way_valve": "Instrument/Valve/ThreeWay",
    # Indicators / transmitters → Instrument/Indicator or Instrument/Sensor
    "flow_indicator": "Instrument/Indicator/Flow",
    "flow_meter": "Instrument/Indicator/FlowMeter",
    "flow_transmitter": "Instrument/Sensor/Flow",
    "level_indicator": "Instrument/Indicator/Level",
    "level_transmitter": "Instrument/Sensor/Level_Std",
    "pressure_indicator": "Instrument/Indicator/Pressure",
    "pressure_transmitter": "Instrument/Sensor/Pressure",
    "temperature_indicator": "Instrument/Indicator/Temperature",
    "temperature_transmitter": "Instrument/Sensor/Temperature",
    # In-line equipment → Equipment/*
    "concentric_reducer": "Equipment/Reducer/Concentric",
    "eccentric_reducer": "Equipment/Reducer/Eccentric",
    "reducer": "Equipment/Reducer/Generic",
    "flange": "Equipment/Flange",
    "spool": "Equipment/Spool",
    "orifice": "Equipment/Orifice",
    "venturi": "Equipment/Venturi",
    "separator": "Equipment/Separator",
    "tank": "Equipment/Tank",
    "pump_centrifugal": "Equipment/Pump/Centrifugal",
    "pump_positive_displacement": "Equipment/Pump/PositiveDisplacement",
}


def associate_symbols_with_text(
    symbols: list[Label], texts: list[TextRecognized],
    image_w: int, image_h: int,
    proximity_px: float | None = None,
) -> list[SymbolAndTextAssociated]:
    """Attach the nearest text tag to each symbol, within a proximity radius.

    Original Azure behavior was "text center must lie inside the symbol
    bbox" — but in real P&ID drawings tags sit **beside** the symbol
    (e.g. ``AV-17`` to the right of an AV valve glyph), never inside it,
    so that rule matched 0–2% of assets on SSAFY samples.

    This relaxed rule picks the nearest text whose center lies within
    ``proximity_px`` of the symbol's bbox edge. Priority:
      1. Text center inside bbox (Azure-equivalent, highest confidence)
      2. Otherwise, nearest text within ``proximity_px`` of any edge

    :param proximity_px: Search radius in pixels from the bbox edge. When
        ``None``, defaults to ~2× the average symbol bbox side on this
        image, which scales with drawing resolution (P&ID tags are
        consistently sized relative to the symbol they label).
    """
    if proximity_px is None:
        # P&ID tags are typically placed 1-2 symbol-spacings away from the
        # symbol itself. SSAFY drawings have tiny 15-20 px valve glyphs but
        # tags positioned 100-200 px away, so symbol-relative proximity is
        # too tight. Use a fraction of the image's shorter side instead —
        # this scales with drawing resolution and matches observed tag
        # placement convention (~4-6% of page width).
        min_side = min(image_w, image_h)
        proximity_px = max(40.0, min_side * 0.05)

    out: list[SymbolAndTextAssociated] = []
    for s in symbols:
        inside_match: str | None = None
        nearest_match: str | None = None
        nearest_dist = float("inf")

        for t in texts:
            tcx = (t.topX + t.bottomX) / 2.0
            tcy = (t.topY + t.bottomY) / 2.0

            if s.topX <= tcx <= s.bottomX and s.topY <= tcy <= s.bottomY:
                inside_match = t.text
                break  # inside-bbox match wins outright

            # Distance from text center to symbol bbox (0 if inside)
            dx = max(s.topX - tcx, 0, tcx - s.bottomX)
            dy = max(s.topY - tcy, 0, tcy - s.bottomY)
            dist = (dx * dx + dy * dy) ** 0.5
            if dist < nearest_dist and dist <= proximity_px:
                nearest_dist = dist
                nearest_match = t.text

        matched = inside_match if inside_match is not None else nearest_match
        out.append(SymbolAndTextAssociated(
            topX=s.topX / image_w,
            topY=s.topY / image_h,
            bottomX=s.bottomX / image_w,
            bottomY=s.bottomY / image_h,
            id=s.id,
            label=s.label,
            score=s.score,
            text_associated=matched,
        ))
    return out


def normalize_texts(
    texts: list[TextRecognized], image_w: int, image_h: int,
) -> list[TextRecognized]:
    return [
        TextRecognized(
            topX=t.topX / image_w, topY=t.topY / image_h,
            bottomX=t.bottomX / image_w, bottomY=t.bottomY / image_h,
            text=t.text,
        )
        for t in texts
    ]


def build_structure(
    symbols: list[Label],
    lines: list[LineSegment],
    texts: list[TextRecognized],
    image_w: int,
    image_h: int,
) -> dict:
    """Compile the PPTX-spec structure from pipeline outputs.

    Coordinates on output are in **pixel space** (matching the input image)
    so the UI can directly map to canvas positions.
    """
    symbols_assoc = associate_symbols_with_text(symbols, texts, image_w, image_h)
    texts_norm = normalize_texts(texts, image_w, image_h)

    connectivities, _arrow_nodes = construct_graph(
        text_and_symbols_associated_list=symbols_assoc,
        all_text_list=texts_norm,
        line_segments=lines,
        image_width=image_w,
        image_height=image_h,
        label_map=SSAFY_LABEL_MAP,
        allow_untagged_symbols=True,
    )

    # Reverse-map labels back to SSAFY names for the response.
    # label_map rewrites to "Equipment/..." / "Instrument/..." at graph
    # registration; callers want the original class names.
    reverse_map = {v: k for k, v in SSAFY_LABEL_MAP.items()}

    def _ssafy_label(azure_label: str) -> str:
        return reverse_map.get(azure_label, azure_label)

    objects: list[dict] = []
    for item in connectivities:
        bb = item.bounding_box
        # Item bboxes come back in normalized [0,1] coords — rescale to pixels
        # for the UI. Small numerical overshoot (>1) gets clamped.
        topX = min(max(bb.topX, 0.0), 1.0) * image_w
        topY = min(max(bb.topY, 0.0), 1.0) * image_h
        bottomX = min(max(bb.bottomX, 0.0), 1.0) * image_w
        bottomY = min(max(bb.bottomY, 0.0), 1.0) * image_h
        cx = (topX + bottomX) / 2.0
        cy = (topY + bottomY) / 2.0

        connected = [
            {
                "Model": _ssafy_label(c.label),
                "flow_direction": c.flow_direction.value
                if hasattr(c.flow_direction, "value")
                else str(c.flow_direction),
            }
            for c in item.connections
        ]

        objects.append({
            "Model": _ssafy_label(item.label),
            "Location": {"x": round(cx, 1), "y": round(cy, 1)},
            "bounding_box": {
                "topX": round(topX, 1), "topY": round(topY, 1),
                "bottomX": round(bottomX, 1), "bottomY": round(bottomY, 1),
            },
            "text_associated": item.text_associated or "",
            "Connected_object": [c["Model"] for c in connected],
            "connections_detail": connected,
        })

    return {
        "image": {"width": image_w, "height": image_h},
        "counts": {
            "symbols": len(symbols),
            "lines": len(lines),
            "texts": len(texts),
            "assets": len(objects),
        },
        "objects": objects,
    }


def structure_to_xml(structure: dict) -> str:
    """Serialize the structure dict to an XML string (pretty-printed)."""
    root = ET.Element("pid_structure")
    img = ET.SubElement(root, "image")
    img.set("width", str(structure["image"]["width"]))
    img.set("height", str(structure["image"]["height"]))

    counts = ET.SubElement(root, "counts")
    for k, v in structure["counts"].items():
        counts.set(k, str(v))

    objects_el = ET.SubElement(root, "objects")
    for obj in structure["objects"]:
        o = ET.SubElement(objects_el, "object")
        ET.SubElement(o, "Model").text = obj["Model"]
        loc = ET.SubElement(o, "Location")
        ET.SubElement(loc, "x").text = str(obj["Location"]["x"])
        ET.SubElement(loc, "y").text = str(obj["Location"]["y"])
        if obj.get("text_associated"):
            ET.SubElement(o, "Text").text = obj["text_associated"]
        connected = ET.SubElement(o, "ConnectedObjects")
        for c in obj["Connected_object"]:
            ET.SubElement(connected, "Connected_object").text = c

    rough = ET.tostring(root, encoding="unicode")
    pretty = minidom.parseString(rough).toprettyxml(indent="  ", encoding=None)
    # drop the default XML declaration line so FastAPI can add a plain text one
    return pretty
