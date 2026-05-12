"""enrich_v10.py — line + connection enrichment for v10 outputs (v2).

Implements paper-validated pipeline:
  1. Class-agnostic NMS on existing v10 symbols (IoU >= 0.30)
  2. Border + title-block auto-removal (Digitize-PID, MDPI 2021)
  3. 2x2 dilation pre-processing for thin strokes (MDPI 2021)
  4. H/V morphology extraction → axis-aligned lines without Hough fitting
     (Digitize-PID kernel-based detection); residual Hough only for diagonals
  5. Endpoint clustering via cKDTree (eps=16) → graph build → BFS path tracing
  6. Direction inference for pump/compressor/check_valve

Outputs (in --out dir):
  ai.json       — symbols + edges + connections + pipes + endpoints
  backend.json  — nodes + edges with pipe_segments + direction
  lines.json    — debug: raw pipes + endpoints with degree
  enrich.log    — params + counts
  enrich_overlay.jpg — visual debug (raw pipes / clusters / edges / symbols)
"""
from __future__ import annotations
import argparse, json, math, re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import cv2
import fitz
import numpy as np
from skimage.morphology import skeletonize
from scipy.spatial import cKDTree

CATEGORY_FOR_CLASS = {
    "gate_valve": "valve", "globe_valve": "valve", "ball_valve": "valve",
    "check_valve": "valve", "control_valve": "valve",
    "pump": "rotating", "compressor": "rotating",
    "instrument": "instrument", "vessel": "equipment",
    "heat_exchanger": "equipment", "triangle_marker": "annotation",
    "text_label": "annotation", "flange": "fitting",
}
DIRECTIONAL = {"pump": "outlet", "compressor": "outlet", "check_valve": "forward"}

# ANSI/ISA 5.1-2024 measured-variable first letters → instrument
# F: Flow, T: Temperature, P: Pressure, L: Level, A: Analysis, Q: Quantity,
# I: Current, Y: Event/state, Z: Position/dimension, H: Hand, M: Moisture,
# S: Speed/freq, W: Weight/force.
ISA_VAR_LETTERS = set("FTPLAQIYZHMSW")
# Modifier letters that mark an INSTRUMENT (sensor / display / controller):
# T=Transmitter, I=Indicator, E=Element, R=Recorder, C=Controller, S=Switch,
# G=Gauge, Y=Computing, D=Differential, A=Alarm.
# V is intentionally NOT here — V means Valve (active output), not instrument.
ISA_MOD_LETTERS_INSTRUMENT = set("TIERCSGYDA")

# Strong instrument prefixes — ISA 5.1: var letter + modifier (T/I/E/R/C/S/G).
# Anything ending in V is a VALVE (FCV/HV/PV/LV/etc.) and is intentionally
# excluded; those are handled by valve-class detection.
INSTRUMENT_PREFIXES = {
    "FT", "FE", "FI", "FIC", "FQ", "FY", "FQI", "FFI", "FFT", "FFE",
    "PT", "PE", "PI", "PIC", "PSH", "PSL", "PG", "PDT", "PDI",
    "TT", "TE", "TI", "TIC", "TG", "TS", "TSH", "TSL",
    "LT", "LE", "LI", "LIC", "LS", "LSL", "LSH", "LSLL", "LSHH", "LG",
    "AT", "AE", "AI", "AIC", "ASH",
    "QT", "QI",
    "ZS", "ZSO", "ZSC", "ZSL", "ZSH", "ZT",
    "YL", "YS", "YT",  # YV excluded (valve)
    "HS",              # HV excluded (valve)
    "WT", "WI",
    "SI", "ST",
    "MT", "MI",
}
# Tie-in / pipe-fitting prefixes — ONLY unambiguous ISA terms.
# (BC/SL/SP/DN intentionally NOT here — too ambiguous in real drawings.)
PIPE_FITTING_PREFIXES = {"TIE"}


# --------------------------------------------------------------------------- #
# OCR text cleanup (Levenshtein + ISA 5.1 regex)  — ref: hal-04093197 (P&ID
# post-OCR correction with Affinity Propagation + Levenshtein), MS Azure ISE.
# --------------------------------------------------------------------------- #
TAG_RE = re.compile(r"^([A-Z]{1,5})-?(\d{1,5})([A-Z]?)$")  # ISA-style "FT-101A"
NOISY_TEXT_RE = re.compile(r"^[^A-Za-z0-9]+$")  # only punctuation / symbols
LEADING_PUNCT_RE = re.compile(r"^[^A-Za-z0-9]+")
TRAILING_PUNCT_RE = re.compile(r"[^A-Za-z0-9]+$")


def clean_ocr_token(text: str) -> str | None:
    """Strip leading/trailing punctuation; reject obvious garbage. Returns
    cleaned token or None if it's pure noise."""
    if not text or not text.strip():
        return None
    s = text.strip()
    s = LEADING_PUNCT_RE.sub("", s)
    s = TRAILING_PUNCT_RE.sub("", s)
    if not s or NOISY_TEXT_RE.match(s):
        return None
    # 1-character non-alpha junk
    if len(s) == 1 and not s.isalnum():
        return None
    # very short pure-numeric is allowed (could be loop number stub) but mark
    # as low-trust; keep for now.
    return s


def levenshtein(a: str, b: str) -> int:
    """Iterative Levenshtein distance — used for tag clustering."""
    if a == b: return 0
    if not a: return len(b)
    if not b: return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = cur
    return prev[-1]


def cleanup_texts(texts: list) -> tuple[list, dict]:
    """Apply OCR cleaning. Returns (cleaned_list, stats). Non-mutating —
    creates new dicts so caller's list is unchanged."""
    out, dropped = [], 0
    for t in texts:
        cleaned = clean_ocr_token(t.get("text", ""))
        if cleaned is None:
            dropped += 1
            continue
        new_t = dict(t)
        new_t["text_raw"] = t.get("text")
        new_t["text"] = cleaned
        out.append(new_t)
    return out, {"input": len(texts), "kept": len(out), "dropped": dropped}


# --------------------------------------------------------------------------- #
# Dashed / signal line classification  — ref: Digitize-PID DBSCAN dash
# clustering, MDPI 2021 line-sign typing ("-/x/o").
# We classify by gap pattern: a "dashed" axis-aligned segment shows up in
# raster as multiple short collinear runs separated by white gaps. Detect by
# probing the pixel intensity along the line and counting transitions.
# --------------------------------------------------------------------------- #
def classify_line_kinds(lines: list, bw: np.ndarray,
                        sample_step: int = 2,
                        min_transitions: int = 4) -> list[str]:
    """For each line, return 'process' (solid) or 'signal' (dashed/dotted)."""
    H, W = bw.shape[:2]
    kinds = []
    for x1, y1, x2, y2 in lines:
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 30:
            kinds.append("process")  # too short to classify reliably
            continue
        n = max(8, int(length // sample_step))
        # axis-snap angle for sampling
        xs = np.linspace(x1, x2, n).astype(np.int32)
        ys = np.linspace(y1, y2, n).astype(np.int32)
        xs = np.clip(xs, 0, W - 1); ys = np.clip(ys, 0, H - 1)
        vals = (bw[ys, xs] > 0).astype(np.int8)
        transitions = int(np.sum(np.abs(np.diff(vals))))
        # solid line: ≥80% bright pixels, transitions <= 2
        bright = vals.mean()
        if bright >= 0.80 and transitions <= 2:
            kinds.append("process")
        elif transitions >= min_transitions and bright < 0.75:
            kinds.append("signal")  # dashed/dotted (instrument signal)
        else:
            kinds.append("process")
    return kinds


# --------------------------------------------------------------------------- #
# Flow arrow detection — ref: MDPI 2021 (Applied Sciences) flow arrows as
# sub-element of recognized line, recall 89.59%.
# We detect simple chevron/triangle shapes near pipe endpoints by template-
# free contour analysis: small triangle contour (3 vertices via polyDP) within
# proximity_px of any line endpoint.
# --------------------------------------------------------------------------- #
def detect_flow_arrows(img_bgr: np.ndarray, mask: np.ndarray,
                        proximity_px: float = 14.0,
                        area_min: int = 12, area_max: int = 320) -> list[dict]:
    """Returns [{x, y, dx, dy, conf}] — arrows with tip position and direction."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    bw = bw & (mask.astype(np.uint8) * 255)
    contours, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL,
                                    cv2.CHAIN_APPROX_SIMPLE)
    arrows = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < area_min or area > area_max:
            continue
        # approximate polygon — a flow-arrow head has 3 vertices
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.07 * peri, True)
        if len(approx) != 3:
            continue
        pts = approx[:, 0, :]
        # find the apex: vertex with maximum distance from the edge between
        # the other two (longest perpendicular)
        best_apex_idx = 0; best_d = -1.0
        for i in range(3):
            a = pts[i]; b = pts[(i + 1) % 3]; c2 = pts[(i + 2) % 3]
            # perpendicular distance from a to line bc
            v = c2 - b
            n = np.array([-v[1], v[0]], dtype=np.float64)
            n /= max(1e-6, np.hypot(*n))
            d = abs(np.dot(a - b, n))
            if d > best_d:
                best_d, best_apex_idx = d, i
        apex = pts[best_apex_idx]
        b1 = pts[(best_apex_idx + 1) % 3]
        b2 = pts[(best_apex_idx + 2) % 3]
        base_mid = (b1 + b2) / 2.0
        # arrow direction = base_mid → apex
        dx, dy = float(apex[0] - base_mid[0]), float(apex[1] - base_mid[1])
        norm = math.hypot(dx, dy)
        if norm < 2: continue
        dx /= norm; dy /= norm
        arrows.append({
            "x": float(apex[0]), "y": float(apex[1]),
            "dx": dx, "dy": dy,
            "area": float(area),
        })
    return arrows


def assign_arrows_to_edges(edges: list, arrows: list,
                            max_dist_px: float = 18.0) -> list:
    """For each edge, find an arrow whose tip lies near a polyline vertex.
    If found, set direction='forward' (a→b) or 'reverse' based on which
    end-vertex is closer. Returns list of (edge_id, decision) for log."""
    if not edges or not arrows:
        return []
    arrow_pts = np.array([[a["x"], a["y"]] for a in arrows])
    decisions = []
    for e in edges:
        if e.get("direction") not in (None, "undirected"):
            continue
        pl = e["polyline"]
        if len(pl) < 2: continue
        a_pt = np.array(pl[0])      # endpoint at symbol a
        b_pt = np.array(pl[-1])     # endpoint at symbol b
        # check if any arrow is near any vertex of the polyline
        best_arrow_idx, best_d = None, max_dist_px
        for i, vert in enumerate(pl):
            v = np.array(vert)
            d = np.linalg.norm(arrow_pts - v, axis=1)
            j = int(np.argmin(d))
            if d[j] < best_d:
                best_d = float(d[j]); best_arrow_idx = j
        if best_arrow_idx is None: continue
        ar = arrows[best_arrow_idx]
        tip = np.array([ar["x"], ar["y"]])
        # which symbol-end is the arrow pointing TO?
        d_to_a = np.linalg.norm(tip + np.array([ar["dx"], ar["dy"]]) * 5 - a_pt)
        d_to_b = np.linalg.norm(tip + np.array([ar["dx"], ar["dy"]]) * 5 - b_pt)
        if d_to_b < d_to_a:
            e["direction"] = "forward"   # a → b
        else:
            e["direction"] = "reverse"   # b → a
        e["conf"] = e.get("conf", {})
        e["conf"]["arrow_geometry"] = round(1.0 - best_d / max_dist_px, 3)
        decisions.append((e["id"], e["direction"], round(best_d, 1)))
    return decisions


# --------------------------------------------------------------------------- #
# 0. PDF rendering + vector lines
# --------------------------------------------------------------------------- #
def render_pdf(pdf_path: Path, dpi: int = 300):
    doc = fitz.open(str(pdf_path))
    page = doc[0]
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)
    if pix.n == 4:
        img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    elif pix.n == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    doc.close()
    return img, (pix.w, pix.h)


def extract_pdf_vector_lines(pdf_path: Path, dpi: int = 300, min_len_px: float = 8.0) -> list:
    """Extract straight 'l' items + decompose 're' rectangles from stroke drawings.
    Closed-rectangle polylines (4 sides forming a small bbox aspect-ratio loop) are
    suppressed since they typically represent equipment outlines, not pipes."""
    doc = fitz.open(str(pdf_path))
    page = doc[0]
    sx = sy = dpi / 72.0
    lines = []
    min_sq = min_len_px ** 2
    for d in page.get_drawings():
        if d.get("type") not in (None, "s", "fs"):
            continue
        items = d.get("items", [])
        # Detect "rectangle drawn as 4 lines" (equipment outline) and skip
        if len(items) == 4 and all(it[0] == "l" for it in items):
            xs, ys = [], []
            for it in items:
                xs.extend([it[1].x, it[2].x]); ys.extend([it[1].y, it[2].y])
            x_uniq = len(set(round(x, 1) for x in xs))
            y_uniq = len(set(round(y, 1) for y in ys))
            if x_uniq <= 2 and y_uniq <= 2:
                continue  # axis-aligned closed rectangle — likely an outline
        for item in items:
            kind = item[0]
            if kind == "l":
                p1, p2 = item[1], item[2]
                x1, y1 = p1.x * sx, p1.y * sy
                x2, y2 = p2.x * sx, p2.y * sy
                if (x2 - x1) ** 2 + (y2 - y1) ** 2 < min_sq:
                    continue
                lines.append([float(x1), float(y1), float(x2), float(y2)])
            elif kind == "re":
                rect = item[1]
                x0, y0 = rect.x0 * sx, rect.y0 * sy
                x1, y1 = rect.x1 * sx, rect.y1 * sy
                w = abs(x1 - x0); h = abs(y1 - y0)
                if max(w, h) < min_len_px:
                    continue
                # decompose only if elongated (likely dashed segment / arrow shaft),
                # not if it's a square-ish equipment outline
                if min(w, h) > 0 and max(w, h) / min(w, h) < 4:
                    continue
                lines.extend([
                    [x0, y0, x1, y0], [x1, y0, x1, y1],
                    [x1, y1, x0, y1], [x0, y1, x0, y0],
                ])
            elif kind == "c":
                p1, p4 = item[1], item[4]
                x1, y1 = p1.x * sx, p1.y * sy
                x2, y2 = p4.x * sx, p4.y * sy
                if (x2 - x1) ** 2 + (y2 - y1) ** 2 < min_sq:
                    continue
                lines.append([float(x1), float(y1), float(x2), float(y2)])
    doc.close()
    return lines


# --------------------------------------------------------------------------- #
# 1. Class-agnostic NMS on existing symbols (IoU >= 0.30)
# --------------------------------------------------------------------------- #
def class_agnostic_nms(symbols: list, iou_thresh: float = 0.30) -> tuple[list, int]:
    """Sort by detect_conf desc, suppress later overlapping boxes regardless of class."""
    if not symbols:
        return [], 0
    keyed = []
    for s in symbols:
        ev = s.get("class_evidence", {}) or {}
        conf = (ev.get("detect_conf")
                or s.get("conf", {}).get("detect", 0.0)
                or 0.0)
        keyed.append((conf, s))
    keyed.sort(key=lambda x: -x[0])
    keep, removed = [], 0
    bboxes = []
    for conf, s in keyed:
        b = s["bbox"]
        x0, y0, x1, y1 = b["xmin"], b["ymin"], b["xmax"], b["ymax"]
        a = max(1.0, (x1 - x0) * (y1 - y0))
        suppressed = False
        for kx0, ky0, kx1, ky1, ka in bboxes:
            ix = max(0, min(x1, kx1) - max(x0, kx0))
            iy = max(0, min(y1, ky1) - max(y0, ky0))
            inter = ix * iy
            if inter == 0: continue
            iou = inter / (a + ka - inter)
            if iou >= iou_thresh:
                suppressed = True; break
        if suppressed:
            removed += 1
        else:
            keep.append(s)
            bboxes.append((x0, y0, x1, y1, a))
    # re-id
    for i, s in enumerate(keep):
        s["id"] = f"S_{i:04d}"
    return keep, removed


# --------------------------------------------------------------------------- #
# 1b. ISA 5.1 prefix-based reclassification (Digitize-PID rule-based domain
#     validation). Hard negative: vessel/heat_exchanger detections whose
#     attached tag matches an instrument prefix are demoted to instrument.
# --------------------------------------------------------------------------- #
def reclassify_by_isa_5_1(symbols: list) -> list[tuple]:
    """Mutates symbols in place. Returns list of (id, old_class, new_class, rule)."""
    changed = []
    for s in symbols:
        tp = s.get("tag_parsed")
        if not tp: continue
        prefix = tp.get("prefix")
        if not prefix: continue
        cur = s.get("class_final") or s.get("class_image")
        new_class, rule = None, None

        # Strong 2/3-letter instrument prefix → force instrument
        if prefix in INSTRUMENT_PREFIXES:
            new_class = "instrument"
            rule = f"ISA 5.1 instrument prefix '{prefix}'"
        # Tie-in / sample line / drain / pipe-fitting prefix
        elif prefix in PIPE_FITTING_PREFIXES:
            new_class = "flange"
            rule = f"ISA 5.1 fitting prefix '{prefix}'"
        # Generic 2-letter ISA pattern: var letter + instrument modifier.
        # Only override vessel/heat_exchanger (NOT valves / pumps / instruments).
        elif (len(prefix) >= 2
              and prefix[0] in ISA_VAR_LETTERS
              and prefix[1] in ISA_MOD_LETTERS_INSTRUMENT
              and cur in ("vessel", "heat_exchanger")):
            new_class = "instrument"
            rule = f"ISA 5.1 generic '{prefix[0]}{prefix[1]}' (var+mod) overrides {cur}"

        if not (new_class and new_class != cur):
            continue

        # SIZE GUARD: reject reclassification if bbox is too big for new class.
        # An "instrument" should be a small bubble — not a 1000x300 manifold.
        b = s["bbox"]
        area = (b["xmax"] - b["xmin"]) * (b["ymax"] - b["ymin"])
        max_area = MAX_BBOX_AREA.get(new_class)
        if max_area is not None and area > max_area:
            ev = s.setdefault("class_evidence", {}) or {}
            ev["isa_5_1_rejected"] = (
                f"prefix '{prefix}' suggests {new_class}, but bbox area "
                f"{int(area)} exceeds {new_class} max {max_area}"
            )
            continue

        ev = s.setdefault("class_evidence", {}) or {}
        ev["isa_5_1_reclassified_from"] = cur
        ev["isa_5_1_rule"] = rule
        ev["rule"] = "ISA_5_1_OVERRIDE"
        s["class_final"] = new_class
        s["category"] = CATEGORY_FOR_CLASS.get(new_class, "unknown")
        changed.append((s.get("id", "?"), cur, new_class, rule))
    return changed


# --------------------------------------------------------------------------- #
# 1c. Per-class confidence threshold filter (post-detection). Tightens
#     thresholds for FP-prone classes (vessel/heat_exchanger to 0.55).
# --------------------------------------------------------------------------- #
DEFAULT_CONF_THRESHOLDS = {
    "vessel": 0.55,
    "heat_exchanger": 0.55,
    "compressor": 0.45,
    "pump": 0.40,
}


def per_class_conf_filter(symbols: list, thresholds: dict) -> tuple[list, list]:
    keep, dropped = [], []
    for s in symbols:
        cls = s.get("class_final") or s.get("class_image")
        thr = thresholds.get(cls)
        if thr is None:
            keep.append(s); continue
        ev = s.get("class_evidence", {}) or {}
        conf = (ev.get("detect_conf")
                or s.get("conf", {}).get("detect", 0.0)
                or 0.0)
        if conf < thr:
            dropped.append({"id": s.get("id"), "class": cls,
                            "conf": round(conf, 3), "thresh": thr})
        else:
            keep.append(s)
    return keep, dropped


# --------------------------------------------------------------------------- #
# 1d. Dynamic size sanity — drop area outliers (median ± k*MAD) and bad aspect
# --------------------------------------------------------------------------- #
# Aspect-ratio sanity classes — vessel/heat_exchanger have a "drum/tank" shape
# that's never radically elongated. Anything above this ratio is almost
# certainly a manifold/pipe-rack misdetection.
ASPECT_SANITY_CLASSES = {"vessel": 3.0, "heat_exchanger": 3.0,
                         "pump": 2.5, "compressor": 2.5,
                         "text_label": 8.0, "instrument": 3.0,
                         "control_valve": 3.0, "gate_valve": 3.0,
                         "globe_valve": 3.0, "ball_valve": 3.0,
                         "check_valve": 3.0, "flange": 4.0,
                         "triangle_marker": 2.5}

# Per-class absolute MAX bbox size (px²) — drop detections that exceed.
# Calibrated to ~95th percentile of REAL symbol sizes in P&ID drawings @ 300DPI.
# These are LIBERAL upper bounds; anything above is almost certainly FP.
MAX_BBOX_AREA = {
    "text_label":      45_000,    # tag bubble — even multi-line < 200×200
    "triangle_marker":  6_000,    # arrow head — small
    "instrument":      90_000,    # bubble + multi-line tag annotation
    "control_valve":   80_000,    # valve body — some control valves are large
    "gate_valve":      70_000,
    "globe_valve":     80_000,    # MV / manual valve can be ~250×250
    "ball_valve":      70_000,
    "check_valve":     70_000,
    "flange":          70_000,    # TIE pad can span a small manifold area
    "pump":           150_000,
    "compressor":     150_000,
    "vessel":         350_000,    # MIXING TANK ~180k, allow 2× margin
    "heat_exchanger": 250_000,
}

# Size-MAD outlier filter applied ONLY to pump/compressor (truly uniform).
# Skipped for vessel/heat_exchanger because real drawings legitimately mix
# small drums (~30k px²) with big mixing tanks (~180k px²) — bimodal
# distribution, MAD filter would drop true positives. Aspect ratio still
# catches the bad ones (manifolds drawn as horizontal strips).
SIZE_MAD_CLASSES = {"pump", "compressor"}


def size_sanity_filter(symbols: list, k_mad: float = 4.0,
                       min_class_count: int = 3) -> tuple[list, list]:
    by_cls = defaultdict(list)
    for s in symbols:
        cls = s.get("class_final") or s.get("class_image")
        if cls not in SIZE_MAD_CLASSES:
            continue
        b = s["bbox"]
        a = (b["xmax"] - b["xmin"]) * (b["ymax"] - b["ymin"])
        by_cls[cls].append(a)
    cls_stats = {}
    for cls, areas in by_cls.items():
        if len(areas) < min_class_count:
            continue
        arr = np.array(areas, dtype=np.float64)
        med = float(np.median(arr))
        mad = float(np.median(np.abs(arr - med)))
        if mad < 1.0:
            mad = 0.10 * med
        cls_stats[cls] = (med, mad)

    keep, dropped = [], []
    for s in symbols:
        cls = s.get("class_final") or s.get("class_image")
        b = s["bbox"]
        w, h = b["xmax"] - b["xmin"], b["ymax"] - b["ymin"]
        area = w * h

        # PER-CLASS absolute MAX size — catches obvious manifold/stripe FPs
        # regardless of aspect ratio. Always preserves real equipment.
        max_area = MAX_BBOX_AREA.get(cls)
        if max_area is not None and area > max_area:
            dropped.append({"id": s.get("id"), "class": cls,
                            "w": round(w), "h": round(h),
                            "area": round(area), "max": max_area,
                            "reason": "max_area_exceeded"})
            continue

        # aspect ratio check — catches elongated false positives
        if cls in ASPECT_SANITY_CLASSES:
            max_ratio = ASPECT_SANITY_CLASSES[cls]
            if min(w, h) > 0 and max(w, h) / min(w, h) > max_ratio:
                dropped.append({"id": s.get("id"), "class": cls,
                                "w": round(w), "h": round(h),
                                "ratio": round(max(w,h)/min(w,h), 2),
                                "reason": f"aspect_ratio>{max_ratio}"})
                continue

        # size-MAD only for narrow uniform classes
        if cls in cls_stats:
            med, mad = cls_stats[cls]
            if abs(area - med) > k_mad * mad:
                dropped.append({"id": s.get("id"), "class": cls,
                                "area": round(area), "median": round(med),
                                "mad": round(mad), "reason": "size_outlier"})
                continue
        keep.append(s)
    return keep, dropped


# --------------------------------------------------------------------------- #
# 2. Border + title-block detection
# --------------------------------------------------------------------------- #
def detect_drawing_roi(img_bgr: np.ndarray, prior_roi: dict | None = None,
                        margin: int = 12) -> tuple[int, int, int, int]:
    """Find inner drawing rectangle, push ROI inside any title-block at corners.

    Strategy:
      a) start from prior_roi (the v10 metadata.drawingROI)
      b) detect contours of stroke regions, find largest rectangle close to prior
      c) detect rectangular contours in lower-right quadrant — likely title block
         → pull the y1 / x1 of ROI inward to exclude it
    """
    H, W = img_bgr.shape[:2]
    if prior_roi:
        x0, y0, x1, y1 = (int(prior_roi["x0"]), int(prior_roi["y0"]),
                          int(prior_roi["x1"]), int(prior_roi["y1"]))
    else:
        m = int(0.04 * min(W, H))
        x0, y0, x1, y1 = m, m, W - m, H - m

    # detect title block — look for dense horizontal lines in bottom strip
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    # horizontal line mask: open with a wide horizontal structuring element
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, W // 50), 1))
    h_lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, h_kernel)
    # density per row in bottom half
    row_density = h_lines.sum(axis=1) / 255.0
    # find topmost row of "consistent dense horizontal cluster" near the bottom
    bottom_band = (y0 + (y1 - y0) // 2, y1)
    best_top = None
    threshold = max(60.0, 0.18 * (x1 - x0))  # at least 18% of ROI width is line
    for y in range(bottom_band[1] - 2, bottom_band[0], -1):
        if row_density[y] < threshold: continue
        # check that the next 20 rows above also have dense lines (title block has many rows)
        cnt = 0
        for yy in range(max(0, y - 60), y):
            if row_density[yy] >= threshold * 0.6:
                cnt += 1
        if cnt >= 6:
            best_top = y - 60
        # walk up while still in dense region
        while best_top is not None and best_top > 0 and row_density[best_top - 1] >= threshold * 0.4:
            best_top -= 1
        break
    if best_top and best_top > y0 + 100:
        y1 = max(y0 + 50, best_top - margin)
    return (x0 + margin // 2, y0 + margin // 2, x1 - margin // 2, y1)


# --------------------------------------------------------------------------- #
# 3. Mask
# --------------------------------------------------------------------------- #
def build_mask(img_shape, ai, roi, sym_pad=3, txt_pad=2):
    H, W = img_shape[:2]
    keep = np.ones((H, W), dtype=bool)
    for s in ai["symbols"]:
        b = s["bbox"]
        x0, y0 = max(0, int(b["xmin"]) - sym_pad), max(0, int(b["ymin"]) - sym_pad)
        x1, y1 = min(W, int(b["xmax"]) + sym_pad), min(H, int(b["ymax"]) + sym_pad)
        keep[y0:y1, x0:x1] = False
    for t in ai.get("texts", []):
        bb = t["bbox"]
        x0, y0 = max(0, int(bb[0]) - txt_pad), max(0, int(bb[1]) - txt_pad)
        x1, y1 = min(W, int(bb[2]) + txt_pad), min(H, int(bb[3]) + txt_pad)
        keep[y0:y1, x0:x1] = False
    rmask = np.zeros((H, W), dtype=bool)
    rmask[int(roi[1]):int(roi[3]), int(roi[0]):int(roi[2])] = True
    return keep & rmask


# --------------------------------------------------------------------------- #
# 4. H/V morphology + residual Hough (Digitize-PID style)
# --------------------------------------------------------------------------- #
def detect_lines_morph(img_bgr: np.ndarray, mask: np.ndarray,
                       hv_min_len: int = 30, hv_max_thick: int = 5,
                       residual_hough_thresh: int = 12,
                       residual_min_len: int = 14,
                       residual_max_gap: int = 8,
                       dilate_thin: bool = True,
                       backup_hough: bool = True) -> tuple[list, dict]:
    """Returns (lines, stats). Pipeline:
      a) 2x2 dilate (thin stroke boost) → Otsu → mask
      b) Morphology open with horizontal / vertical kernels → axis-aligned lines
      c) Residual Hough on leftover pixels → diagonals
      d) Backup full-image Hough on skeleton → recover thin lines morphology missed
         (snapped to axis when within 5°). Collinear merge handles duplicates later.
    """
    H, W = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if dilate_thin:
        bw = cv2.dilate(bw, np.ones((2, 2), np.uint8), iterations=1)
    bw = bw & (mask.astype(np.uint8) * 255)

    # horizontal / vertical via morphology
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (hv_min_len, 1))
    h_mask = cv2.morphologyEx(bw, cv2.MORPH_OPEN, h_kernel)
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, hv_min_len))
    v_mask = cv2.morphologyEx(bw, cv2.MORPH_OPEN, v_kernel)
    h_lines = _components_to_h_lines(h_mask, hv_max_thick)
    v_lines = _components_to_v_lines(v_mask, hv_max_thick)

    hv_thicken = cv2.dilate(h_mask | v_mask, np.ones((3, 3), np.uint8), iterations=1)
    residual = bw & cv2.bitwise_not(hv_thicken)
    skel_res = skeletonize(residual > 0).astype(np.uint8) * 255
    diag_lines = []
    rh = cv2.HoughLinesP(skel_res, rho=1, theta=np.pi / 180,
                         threshold=residual_hough_thresh,
                         minLineLength=residual_min_len,
                         maxLineGap=residual_max_gap)
    if rh is not None:
        for l in rh:
            x1, y1, x2, y2 = (float(v) for v in l[0])
            ang = math.degrees(math.atan2(abs(y2 - y1), abs(x2 - x1) + 1e-6))
            if ang < 5: y1 = y2 = (y1 + y2) / 2
            elif ang > 85: x1 = x2 = (x1 + x2) / 2
            diag_lines.append([x1, y1, x2, y2])

    # Backup full-image Hough — catches thin lines morphology dropped (D1 case).
    # Snap to axis when angle ≤ 5° to keep diagonals only when truly diagonal.
    backup_lines = []
    if backup_hough:
        skel_full = skeletonize(bw > 0).astype(np.uint8) * 255
        bh = cv2.HoughLinesP(skel_full, rho=1, theta=np.pi / 180,
                             threshold=residual_hough_thresh,
                             minLineLength=residual_min_len,
                             maxLineGap=residual_max_gap)
        if bh is not None:
            for l in bh:
                x1, y1, x2, y2 = (float(v) for v in l[0])
                ang = math.degrees(math.atan2(abs(y2 - y1), abs(x2 - x1) + 1e-6))
                if ang < 5:
                    y1 = y2 = (y1 + y2) / 2
                elif ang > 85:
                    x1 = x2 = (x1 + x2) / 2
                backup_lines.append([x1, y1, x2, y2])

    stats = {
        "h_lines": len(h_lines),
        "v_lines": len(v_lines),
        "diag_residual": len(diag_lines),
        "backup_hough": len(backup_lines),
    }
    return h_lines + v_lines + diag_lines + backup_lines, stats


def _components_to_h_lines(h_mask: np.ndarray, max_thick: int) -> list:
    """Each connected component → one horizontal line at y_center spanning full width."""
    n_lab, lab, stats, _ = cv2.connectedComponentsWithStats(h_mask)
    lines = []
    for i in range(1, n_lab):
        x, y, w, h, area = stats[i]
        if h > max_thick: continue       # too thick — not a clean line
        if w < 5: continue               # too short
        y_c = y + h / 2.0
        lines.append([float(x), y_c, float(x + w - 1), y_c])
    return lines


def _components_to_v_lines(v_mask: np.ndarray, max_thick: int) -> list:
    n_lab, lab, stats, _ = cv2.connectedComponentsWithStats(v_mask)
    lines = []
    for i in range(1, n_lab):
        x, y, w, h, area = stats[i]
        if w > max_thick: continue
        if h < 5: continue
        x_c = x + w / 2.0
        lines.append([x_c, float(y), x_c, float(y + h - 1)])
    return lines


# --------------------------------------------------------------------------- #
# 4b. Split lines at intersections so crossing points become endpoints
# --------------------------------------------------------------------------- #
def split_at_intersections(lines: list, tol: float = 1.5) -> list:
    """Split H/V/diagonal segments at every point where another segment crosses
    or touches them. Crossings of H × V, H × H, V × V (T-touches) all handled.
    Without this, the graph misses junctions in the middle of long lines."""
    if not lines:
        return []
    # Bucket by orientation
    h_idx, v_idx, d_idx = [], [], []
    for i, ln in enumerate(lines):
        x1, y1, x2, y2 = ln
        if abs(y2 - y1) < tol and abs(x2 - x1) >= tol:
            h_idx.append(i)
        elif abs(x2 - x1) < tol and abs(y2 - y1) >= tol:
            v_idx.append(i)
        else:
            d_idx.append(i)

    # collect split points per line index
    splits = defaultdict(set)  # idx -> set of param values along the line

    def add_split(i, t):
        splits[i].add(round(t, 1))

    # H × V intersection
    for hi in h_idx:
        hx1, hy1, hx2, hy2 = lines[hi]
        h_lo, h_hi = min(hx1, hx2), max(hx1, hx2)
        h_y = (hy1 + hy2) / 2
        for vi in v_idx:
            vx1, vy1, vx2, vy2 = lines[vi]
            v_x = (vx1 + vx2) / 2
            v_lo, v_hi = min(vy1, vy2), max(vy1, vy2)
            if h_lo - tol <= v_x <= h_hi + tol and v_lo - tol <= h_y <= v_hi + tol:
                add_split(hi, v_x)
                add_split(vi, h_y)

    # H endpoint hitting another H mid-span (rare — collinear was merged, but T-bends sometimes happen)
    # Skipped: collinear merge already handles overlapping H runs.

    # diagonal ending on H/V
    for di in d_idx:
        dx1, dy1, dx2, dy2 = lines[di]
        for endpoint in ((dx1, dy1), (dx2, dy2)):
            ex, ey = endpoint
            for hi in h_idx:
                hx1, hy1, hx2, hy2 = lines[hi]
                if min(hx1, hx2) - tol <= ex <= max(hx1, hx2) + tol and abs(ey - (hy1 + hy2) / 2) < tol * 3:
                    add_split(hi, ex)
            for vi in v_idx:
                vx1, vy1, vx2, vy2 = lines[vi]
                if min(vy1, vy2) - tol <= ey <= max(vy1, vy2) + tol and abs(ex - (vx1 + vx2) / 2) < tol * 3:
                    add_split(vi, ey)

    # rebuild segments
    out = []
    for i, ln in enumerate(lines):
        x1, y1, x2, y2 = ln
        s = sorted(splits.get(i, set()))
        if i in h_idx and s:
            xs = sorted({round(min(x1, x2), 1), round(max(x1, x2), 1), *s})
            xs = [v for v in xs if min(x1, x2) - tol <= v <= max(x1, x2) + tol]
            xs = sorted(set(xs))
            y = (y1 + y2) / 2
            for a, b in zip(xs[:-1], xs[1:]):
                if b - a >= 2:
                    out.append([float(a), float(y), float(b), float(y)])
        elif i in v_idx and s:
            ys = sorted({round(min(y1, y2), 1), round(max(y1, y2), 1), *s})
            ys = [v for v in ys if min(y1, y2) - tol <= v <= max(y1, y2) + tol]
            ys = sorted(set(ys))
            x = (x1 + x2) / 2
            for a, b in zip(ys[:-1], ys[1:]):
                if b - a >= 2:
                    out.append([float(x), float(a), float(x), float(b)])
        else:
            out.append(ln)
    return out


# --------------------------------------------------------------------------- #
# 5. Collinear merge (post-process for fragmentation)
# --------------------------------------------------------------------------- #
def merge_collinear(lines: list, tol_perp: float = 2.5, tol_gap: float = 12.0) -> list:
    """Merge collinear axis-aligned segments. Diagonal segments left untouched."""
    h_segs = []  # (y, x_lo, x_hi, idx)
    v_segs = []
    other = []
    for ln in lines:
        x1, y1, x2, y2 = ln
        if abs(y2 - y1) < 1.5 and abs(x2 - x1) >= 1.5:
            y = (y1 + y2) / 2
            h_segs.append((y, min(x1, x2), max(x1, x2)))
        elif abs(x2 - x1) < 1.5 and abs(y2 - y1) >= 1.5:
            x = (x1 + x2) / 2
            v_segs.append((x, min(y1, y2), max(y1, y2)))
        else:
            other.append(ln)
    h_segs.sort()
    v_segs.sort()
    out = []
    # merge horizontal
    i = 0
    while i < len(h_segs):
        y, lo, hi = h_segs[i]
        j = i + 1
        while j < len(h_segs):
            y2, lo2, hi2 = h_segs[j]
            if abs(y2 - y) > tol_perp: break
            if lo2 <= hi + tol_gap:
                hi = max(hi, hi2)
                y = (y + y2) / 2
                j += 1
            else:
                break
        out.append([float(lo), float(y), float(hi), float(y)])
        i = j
    # merge vertical
    i = 0
    while i < len(v_segs):
        x, lo, hi = v_segs[i]
        j = i + 1
        while j < len(v_segs):
            x2, lo2, hi2 = v_segs[j]
            if abs(x2 - x) > tol_perp: break
            if lo2 <= hi + tol_gap:
                hi = max(hi, hi2)
                x = (x + x2) / 2
                j += 1
            else:
                break
        out.append([float(x), float(lo), float(x), float(hi)])
        i = j
    out.extend(other)
    return out


# --------------------------------------------------------------------------- #
# 6. Endpoint clustering, graph build, BFS path tracing  (unchanged from v1)
# --------------------------------------------------------------------------- #
def cluster_endpoints(lines, eps=8.0):
    if not lines:
        return [], []
    pts = np.array([[ln[0], ln[1]] for ln in lines] + [[ln[2], ln[3]] for ln in lines], dtype=np.float32)
    n_pts = len(pts)
    parent = list(range(n_pts))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb: parent[ra] = rb
    tree = cKDTree(pts)
    pairs = tree.query_pairs(r=eps, output_type="ndarray")
    for a, b in pairs:
        union(int(a), int(b))
    labels_raw = np.array([find(i) for i in range(n_pts)], dtype=np.int64)
    uniq, labels = np.unique(labels_raw, return_inverse=True)
    n_clusters = len(uniq)
    centers = np.zeros((n_clusters, 2), dtype=np.float64)
    counts = np.zeros(n_clusters, dtype=np.int64)
    for i, lab in enumerate(labels):
        centers[lab] += pts[i]; counts[lab] += 1
    centers = centers / counts[:, None]
    n = len(lines)
    cline = [(int(labels[i]), int(labels[i + n])) for i in range(n)]
    return [(float(c[0]), float(c[1])) for c in centers], cline


def attach_clusters_to_symbols(centers, ai, max_dist=14.0):
    syms = ai["symbols"]
    if not syms or not centers:
        return {}
    bboxes = np.array([[s["bbox"]["xmin"], s["bbox"]["ymin"],
                        s["bbox"]["xmax"], s["bbox"]["ymax"]] for s in syms], dtype=np.float32)
    sym_ids = [s["id"] for s in syms]
    attach = {}
    for ci, (cx, cy) in enumerate(centers):
        dx = np.maximum(bboxes[:, 0] - cx, 0) + np.maximum(cx - bboxes[:, 2], 0)
        dy = np.maximum(bboxes[:, 1] - cy, 0) + np.maximum(cy - bboxes[:, 3], 0)
        d = np.hypot(dx, dy)
        j = int(np.argmin(d))
        if d[j] <= max_dist:
            attach[ci] = (sym_ids[j], float(d[j]))
    return attach


def build_line_graph(centers, cline):
    adj = defaultdict(list)
    for li, (a, b) in enumerate(cline):
        if a == b: continue
        adj[a].append((b, li)); adj[b].append((a, li))
    return adj


def trace_paths(adj, attach):
    edges_raw, seen = [], set()
    for src in attach:
        src_sid = attach[src][0]
        prev = {src: None}; queue = [src]
        while queue:
            cur = queue.pop(0)
            for nb, li in adj.get(cur, ()):
                if nb in prev: continue
                prev[nb] = cur
                if nb in attach:
                    dst_sid = attach[nb][0]
                    if dst_sid == src_sid: continue
                    key = tuple(sorted((src_sid, dst_sid)))
                    if key in seen: continue
                    seen.add(key)
                    path = [nb]; cc = cur
                    while cc is not None:
                        path.append(cc); cc = prev[cc]
                    path.reverse()
                    edges_raw.append((src_sid, dst_sid, path, len(path) - 1))
                else:
                    queue.append(nb)
    return edges_raw


def infer_direction(sym_a, sym_b):
    ca, cb = sym_a.get("class_final"), sym_b.get("class_final")
    if ca in DIRECTIONAL and cb not in DIRECTIONAL:
        return ("forward", f"{ca} outlet rule")
    if cb in DIRECTIONAL and ca not in DIRECTIONAL:
        return ("reverse", f"{cb} outlet rule (b is source)")
    return ("undirected", None)


# --------------------------------------------------------------------------- #
# 7. Top-level enrich() driver
# --------------------------------------------------------------------------- #
def enrich(ai_path, pdf_path, out_dir,
           sym_pad=3, hv_min_len=30, hv_max_thick=5,
           res_hough_thresh=12, res_min_len=14, res_max_gap=8,
           eps_cluster=16.0, snap=32.0, dpi=300,
           nms_iou=0.30, dilate_thin=True):
    log = {"input_ai": str(ai_path), "input_pdf": str(pdf_path)}
    ai = json.loads(ai_path.read_text(encoding="utf-8"))
    img, (W, H) = render_pdf(pdf_path, dpi=dpi)
    log["image"] = f"{W}x{H}"

    # 0) OCR cleanup — semantic cleanup only. Keep ORIGINAL texts for masking
    # so the spatial mask doesn't change (which would alter pipe-line graph).
    raw_texts_for_mask = list(ai.get("texts", []))
    if ai.get("texts"):
        cleaned, ocr_stats = cleanup_texts(ai["texts"])
        ai["texts"] = cleaned
        log["ocr_cleanup"] = ocr_stats

    # 1) Class-agnostic NMS (cross-class duplicate suppression, IoU >= nms_iou)
    n_before = len(ai["symbols"])
    syms_kept, n_removed = class_agnostic_nms(ai["symbols"], iou_thresh=nms_iou)
    ai["symbols"] = syms_kept
    log["nms_class_agnostic"] = {
        "before": n_before, "after": len(syms_kept),
        "removed": n_removed, "iou_thresh": nms_iou,
    }

    # 1b) ISA 5.1 prefix reclassification — Digitize-PID rule-based domain
    #     validation: tag prefix overrides image classifier when ANSI/ISA
    #     measured-variable prefix says it should be an instrument or fitting.
    isa_changes = reclassify_by_isa_5_1(ai["symbols"])
    log["isa_5_1_reclassified"] = len(isa_changes)
    if isa_changes:
        log["isa_5_1_examples"] = [
            {"id": i, "from": fr, "to": to, "rule": r}
            for i, fr, to, r in isa_changes[:8]
        ]

    # 1c) Per-class confidence threshold filter (vessel/heat_exchanger 0.55)
    syms_after_conf, conf_dropped = per_class_conf_filter(
        ai["symbols"], DEFAULT_CONF_THRESHOLDS)
    ai["symbols"] = syms_after_conf
    log["per_class_conf_dropped"] = {
        "count": len(conf_dropped),
        "thresholds": DEFAULT_CONF_THRESHOLDS,
        "examples": conf_dropped[:6],
    }

    # 1d) Dynamic size sanity (median ± k*MAD; aspect ratio for equipment)
    syms_after_size, size_dropped = size_sanity_filter(ai["symbols"], k_mad=3.5)
    ai["symbols"] = syms_after_size
    log["size_sanity_dropped"] = {
        "count": len(size_dropped),
        "examples": size_dropped[:6],
    }
    # Re-id after all filters
    for i, s in enumerate(ai["symbols"]):
        s["id"] = f"S_{i:04d}"

    # 2) Refined ROI (border + title block)
    roi = detect_drawing_roi(img, ai["metadata"].get("drawingROI"))
    log["roi_refined"] = list(roi)
    ai["metadata"]["drawingROI"] = {
        "x0": roi[0], "y0": roi[1], "x1": roi[2], "y1": roi[3]
    }

    # 3) Build mask using ORIGINAL texts (pre-cleanup) so the pipe-line graph
    # is invariant to OCR cleanup decisions.
    ai_for_mask = dict(ai); ai_for_mask["texts"] = raw_texts_for_mask
    mask = build_mask(img.shape, ai_for_mask, roi, sym_pad=sym_pad)

    # 4) H/V morphology + residual Hough  (with 2x2 dilate for thin strokes)
    morph_lines, morph_stats = detect_lines_morph(
        img, mask, hv_min_len=hv_min_len, hv_max_thick=hv_max_thick,
        residual_hough_thresh=res_hough_thresh, residual_min_len=res_min_len,
        residual_max_gap=res_max_gap, dilate_thin=dilate_thin)
    log["morphology"] = morph_stats

    # 5) PDF vector lines (filtered: no equipment outlines)
    vec_lines = extract_pdf_vector_lines(pdf_path, dpi=dpi)
    def in_mask(x, y):
        ix, iy = int(np.clip(x, 0, W - 1)), int(np.clip(y, 0, H - 1))
        return mask[iy, ix]
    vec_kept = [ln for ln in vec_lines if (in_mask(ln[0], ln[1]) or in_mask(ln[2], ln[3]))]
    log["lines_pdf_vector"] = f"{len(vec_lines)} (kept {len(vec_kept)})"

    raw_lines = morph_lines + vec_kept
    log["lines_raw_total"] = len(raw_lines)

    # 6) Collinear merge (combine fragmented co-linear segments)
    merged_lines = merge_collinear(raw_lines, tol_perp=2.5, tol_gap=12.0)
    log["lines_after_merge"] = len(merged_lines)

    # 6b) Split lines at intersections — crossing points become endpoints,
    # which is essential for T/+ junctions to be picked up by clustering
    split_lines = split_at_intersections(merged_lines, tol=2.0)
    log["lines_after_split"] = len(split_lines)

    all_lines = split_lines

    # 7) Endpoint clustering
    centers, cline = cluster_endpoints(all_lines, eps=eps_cluster)
    log["endpoint_clusters"] = len(centers)

    # 8) Attach to symbols
    attach = attach_clusters_to_symbols(centers, ai, max_dist=snap)
    log["clusters_attached_to_symbols"] = len(attach)

    adj = build_line_graph(centers, cline)
    degree = {ci: len(adj.get(ci, [])) for ci in range(len(centers))}
    n_junction = sum(1 for d in degree.values() if d >= 3)
    n_open = sum(1 for d in degree.values() if d == 1)
    log["junctions_deg_ge3"] = n_junction
    log["open_ends_deg1"] = n_open

    edges_raw = trace_paths(adj, attach)
    log["edges_raw"] = len(edges_raw)

    # 8b) Classify line kind (process vs signal/dashed) using gap pattern
    gray_full = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, bw_full = cv2.threshold(gray_full, 0, 255,
                                cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    bw_full = bw_full & (mask.astype(np.uint8) * 255)
    line_kinds = classify_line_kinds(all_lines, bw_full)
    log["line_kinds"] = {
        "process": sum(1 for k in line_kinds if k == "process"),
        "signal": sum(1 for k in line_kinds if k == "signal"),
    }

    # 8c) Detect flow arrows for direction inference (per-edge override)
    arrows = detect_flow_arrows(img, mask)
    log["flow_arrows_detected"] = len(arrows)

    sym_by_id = {s["id"]: s for s in ai["symbols"]}
    # Map cluster pair → modal line_kind across the path (signal if any seg signal)
    edges, connections = [], []
    for i, (sa, sb, path_clusters, n_segs) in enumerate(edges_raw):
        polyline = [[round(centers[c][0], 1), round(centers[c][1], 1)]
                    for c in path_clusters]
        eid = f"E_{i:04d}"
        direction, reason = infer_direction(sym_by_id[sa], sym_by_id[sb])
        # Determine line_kind from the segments that compose this path
        # (path_clusters is a sequence of cluster indices; line index per pair
        # is implicit — approximate by checking lines whose endpoints match).
        # Simple heuristic: if any line on the path is 'signal', mark edge signal.
        kind = "process"
        for j, ln in enumerate(all_lines):
            ca, cb = cline[j]
            if (ca in path_clusters and cb in path_clusters
                    and line_kinds[j] == "signal"):
                kind = "signal"; break
        edges.append({
            "id": eid,
            "from_node": sa, "to_node": sb, "a": sa, "b": sb,
            "direction": direction,
            "line_kind": kind,
            "polyline": polyline,
            "via_pipe_count": n_segs,
            "conf": {"geometry": 1.0 if reason else 0.5},
        })
        connections.append({
            "id": f"C_{i:04d}", "edge_id": eid,
            "a": sa, "b": sb, "direction": direction,
            "rule": reason or "graph_path",
            "via_pipe_count": n_segs,
            "line_kind": kind,
        })

    # 8d) Apply flow-arrow direction inference to all edges still 'undirected'
    arrow_decisions = assign_arrows_to_edges(edges, arrows)
    # mirror decisions onto connections
    edge_dir = {e["id"]: e["direction"] for e in edges}
    for c in connections:
        eid = c["edge_id"]
        if eid in edge_dir and c["direction"] == "undirected":
            c["direction"] = edge_dir[eid]
            if c["direction"] != "undirected":
                c["rule"] = "flow_arrow"
    log["arrow_directions_set"] = len(arrow_decisions)

    endpoints = []
    for ci, (cx, cy) in enumerate(centers):
        d = degree[ci]
        kind = "junction" if d >= 3 else ("open_end" if d == 1 else "pass")
        rec = {
            "id": f"N_{ci:04d}",
            "pos": [round(cx, 1), round(cy, 1)],
            "degree": d, "kind": kind,
        }
        if ci in attach:
            sid, dist = attach[ci]
            rec["attached_to"] = sid
            rec["attach_distance_px"] = round(dist, 2)
        endpoints.append(rec)
    n_orphan = sum(1 for ep in endpoints
                   if ep["kind"] == "open_end" and "attached_to" not in ep)

    pipes = []
    for i, (x1, y1, x2, y2) in enumerate(all_lines):
        a, b = cline[i]
        pipes.append({
            "id": f"P_{i:05d}",
            "x1": round(x1, 1), "y1": round(y1, 1),
            "x2": round(x2, 1), "y2": round(y2, 1),
            "node_a": f"N_{a:04d}", "node_b": f"N_{b:04d}",
            "length_px": round(math.hypot(x2 - x1, y2 - y1), 1),
        })

    ai["metadata"]["totals"] = {
        "symbols": len(ai["symbols"]),
        "pipes": len(pipes),
        "texts": len(ai.get("texts", [])),
        "edges": len(edges),
        "connections": len(connections),
        "junctions": n_junction,
        "open_ends": n_open,
        "orphanPipes": n_orphan,
    }
    ai["edges"] = edges
    ai["connections"] = connections
    ai["pipes"] = pipes
    ai["endpoints"] = endpoints
    warns = ai.get("warnings", [])
    warns = [w for w in warns if not (w.startswith("orphan_components")
                                      or w.startswith("orphan_pipes"))]
    if n_orphan: warns.append(f"orphan_pipes: {n_orphan}")
    if n_removed: warns.append(f"class_agnostic_nms_removed: {n_removed}")
    ai["warnings"] = warns
    ai["metadata"]["enrichDate"] = datetime.now().astimezone().isoformat()
    ai["metadata"]["enrichmentParams"] = {
        "sym_mask_pad_px": sym_pad,
        "hv_min_len": hv_min_len,
        "hv_max_thick": hv_max_thick,
        "residual_hough_threshold": res_hough_thresh,
        "residual_min_line_length": res_min_len,
        "residual_max_line_gap": res_max_gap,
        "endpoint_cluster_eps_px": eps_cluster,
        "symbol_snap_radius_px": snap,
        "nms_class_agnostic_iou": nms_iou,
        "dilate_2x2_thin_stroke": dilate_thin,
    }

    nodes = []
    for s in ai["symbols"]:
        b = s["bbox"]
        cls_final = s.get("class_final", s.get("class_image", ""))
        category = CATEGORY_FOR_CLASS.get(cls_final, "unknown").upper()
        symbol_type = re.sub(r"[\s\-]+", "_", cls_final).upper()
        conf_raw = s.get("conf", 0.0)
        confidence = round(float(
            conf_raw.get("detect", 0.0) if isinstance(conf_raw, dict) else conf_raw
        ), 4)
        nodes.append({
            "id": s["id"],
            "type": "symbol",
            "category": category,
            "symbol_type": symbol_type,
            "class_name": cls_final,
            "tag": s.get("tag") or "",
            "x": (b["xmin"] + b["xmax"]) / 2,
            "y": (b["ymin"] + b["ymax"]) / 2,
            "width": b["xmax"] - b["xmin"],
            "height": b["ymax"] - b["ymin"],
            "rotation": 0,
            "confidence": confidence,
        })
    backend_edges = []
    for e in edges:
        pl = e["polyline"]; segs = []
        for a, b in zip(pl[:-1], pl[1:]):
            segs.append({"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1]})
        backend_edges.append({
            "id": e["id"], "from": e["from_node"], "to": e["to_node"],
            "pipe_segments": segs,
            "direction": e.get("direction", "undirected"),
        })
    backend = {
        "schema_version": "0.4",
        "scene": {"width": W, "height": H},
        "nodes": nodes, "edges": backend_edges,
    }

    lines_dbg = {
        "scene": {"width": W, "height": H},
        "stats": {
            "n_pipes": len(pipes), "n_endpoints": len(endpoints),
            "n_junctions": n_junction, "n_open_ends": n_open,
        },
        "pipes": pipes, "endpoints": endpoints,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ai.json").write_text(json.dumps(ai, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "backend.json").write_text(json.dumps(backend, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "lines.json").write_text(json.dumps(lines_dbg, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "enrich.log").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")

    # debug overlay
    dbg = img.copy()
    # ROI dashed rectangle in slate
    cv2.rectangle(dbg, (roi[0], roi[1]), (roi[2], roi[3]), (180, 130, 80), 1)
    for x1, y1, x2, y2 in all_lines:
        cv2.line(dbg, (int(x1), int(y1)), (int(x2), int(y2)), (180, 180, 180), 1, cv2.LINE_AA)
    for s in ai["symbols"]:
        b = s["bbox"]
        cv2.rectangle(dbg, (int(b["xmin"]), int(b["ymin"])),
                      (int(b["xmax"]), int(b["ymax"])), (40, 40, 200), 1)
    for ci, (cx, cy) in enumerate(centers):
        d = degree[ci]
        if d >= 3:
            color, r = (0, 0, 255), 5
        elif d == 1:
            color, r = (0, 200, 255), 3
        else:
            color, r = (180, 100, 0), 2
        cv2.circle(dbg, (int(cx), int(cy)), r, color, -1)
    for e in edges:
        pl = e["polyline"]
        for a, b in zip(pl[:-1], pl[1:]):
            cv2.line(dbg, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])),
                     (0, 180, 0), 2, cv2.LINE_AA)
    for s in ai["symbols"]:
        if any(att[0] == s["id"] for att in attach.values()):
            b = s["bbox"]
            cv2.rectangle(dbg, (int(b["xmin"]), int(b["ymin"])),
                          (int(b["xmax"]), int(b["ymax"])), (0, 180, 0), 2)
    cv2.imwrite(str(out_dir / "enrich_overlay.jpg"), dbg, [cv2.IMWRITE_JPEG_QUALITY, 85])

    log["edges"] = len(edges)
    log["connections"] = len(connections)
    log["pipes"] = len(pipes)
    return log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ai", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--sym-pad", type=int, default=3)
    ap.add_argument("--hv-min-len", type=int, default=30)
    ap.add_argument("--hv-max-thick", type=int, default=5)
    ap.add_argument("--res-hough-thresh", type=int, default=12)
    ap.add_argument("--res-min-len", type=int, default=14)
    ap.add_argument("--res-max-gap", type=int, default=8)
    ap.add_argument("--eps-cluster", type=float, default=16.0)
    ap.add_argument("--snap", type=float, default=32.0)
    ap.add_argument("--nms-iou", type=float, default=0.30)
    ap.add_argument("--no-dilate-thin", action="store_true")
    args = ap.parse_args()
    log = enrich(Path(args.ai), Path(args.pdf), Path(args.out),
                 sym_pad=args.sym_pad,
                 hv_min_len=args.hv_min_len, hv_max_thick=args.hv_max_thick,
                 res_hough_thresh=args.res_hough_thresh,
                 res_min_len=args.res_min_len, res_max_gap=args.res_max_gap,
                 eps_cluster=args.eps_cluster, snap=args.snap, dpi=args.dpi,
                 nms_iou=args.nms_iou, dilate_thin=not args.no_dilate_thin)
    print(json.dumps(log, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
