"""End-to-end P&ID extraction pipeline (v10).

v10 changes vs v9:
  - 2-stage detection: large equipment (full image, no tile) + small symbols (SAHI tile)
  - per-class confidence threshold (instrument/text/flange higher)
  - drawing-boundary ROI filter (drops legend/title-block detections)

Reuses v9 OCR + symbol-text association + line + graph build.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import cv2
import fitz
import numpy as np
from PIL import Image
from sahi import AutoDetectionModel
from sahi.predict import get_sliced_prediction


CLASS_NAMES = [
    "gate_valve", "globe_valve", "ball_valve", "check_valve", "control_valve",
    "pump", "compressor", "instrument", "vessel", "heat_exchanger",
    "triangle_marker", "text_label", "flange",
]
LARGE_CLASSES = {5, 6, 8, 9}  # pump, compressor, vessel, heat_exchanger
SMALL_CLASSES = {0, 1, 2, 3, 4, 7, 10, 11, 12}

# Per-class conf threshold (lower for hard classes, higher for FP-prone)
CONF_PER_CLASS = {
    0: 0.30, 1: 0.30, 2: 0.20, 3: 0.30, 4: 0.30,  # valves
    5: 0.30, 6: 0.30,                             # pump/compressor
    7: 0.45,                                       # instrument (FP-prone)
    8: 0.30, 9: 0.30,                             # vessel/heat
    10: 0.45, 11: 0.50, 12: 0.50,                 # annotation-like
}
CATEGORY_FOR_CLASS = {
    "gate_valve": "valve", "globe_valve": "valve", "ball_valve": "valve",
    "check_valve": "valve", "control_valve": "valve",
    "pump": "rotating", "compressor": "rotating",
    "instrument": "instrument", "vessel": "equipment",
    "heat_exchanger": "equipment", "triangle_marker": "annotation",
    "text_label": "annotation", "flange": "fitting",
}
TAG_PATTERN = re.compile(r"^([A-Z]{1,4})-?(\d{1,4})([A-Z]?)$")
PREFIX_TO_CLASS = {
    "AV": "control_valve", "ACV": "control_valve", "FCV": "control_valve",
    "TOV": "control_valve", "FV": "control_valve", "PV": "control_valve",
    "MV": "globe_valve", "GV": "gate_valve", "BV": "ball_valve",
    "CV": "check_valve", "XV": "control_valve",
    "P": "pump", "C": "compressor",
    "FT": "instrument", "PT": "instrument", "TT": "instrument",
    "LT": "instrument", "FI": "instrument", "PI": "instrument", "TI": "instrument",
    "TE": "instrument", "PE": "instrument", "FE": "instrument",
    "T": "vessel", "V": "vessel", "TK": "vessel", "DV": "vessel",
    "HX": "heat_exchanger", "EX": "heat_exchanger",
}


# --------------------------------------------------------------------------- #
# 1. PDF -> image
# --------------------------------------------------------------------------- #
def render_pdf(pdf_path: Path, dpi: int = 300) -> tuple[np.ndarray, tuple[int, int]]:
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


# --------------------------------------------------------------------------- #
# 2a. Drawing boundary detection (largest rectangle in the page)
# --------------------------------------------------------------------------- #
def detect_drawing_boundary(img_bgr: np.ndarray, default_margin: float = 0.05
                            ) -> tuple[int, int, int, int]:
    """Returns (x0, y0, x1, y1) of the inner drawing area.

    Strategy: find the largest rectangular contour (the drawing's outer border).
    Falls back to a conservative 5% page margin if no clear border is found.
    """
    H, W = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    contours, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None; best_area = 0
    page_area = W * H
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        area = w * h
        # candidate: > 20% page, < 95% page, aspect within 0.5..2.0
        if area < 0.20 * page_area or area > 0.95 * page_area:
            continue
        ar = w / max(h, 1)
        if ar < 0.5 or ar > 2.0:
            continue
        if area > best_area:
            best_area = area
            best = (x, y, x + w, y + h)
    if best is None:
        m = int(default_margin * min(W, H))
        return (m, m, W - m, H - m)
    # shrink a bit to avoid title block at edge of border
    x0, y0, x1, y1 = best
    pad = 8
    return (x0 + pad, y0 + pad, x1 - pad, y1 - pad)


def filter_by_roi(syms: list[dict], roi: tuple[int, int, int, int]) -> list[dict]:
    rx0, ry0, rx1, ry1 = roi
    keep = []
    for s in syms:
        x0, y0, x1, y1 = s["bbox"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if rx0 <= cx <= rx1 and ry0 <= cy <= ry1:
            keep.append(s)
    return keep


# --------------------------------------------------------------------------- #
# 2b. 2-stage detection
# --------------------------------------------------------------------------- #
def _yolo_predict_full(img_bgr: np.ndarray, weights: Path, imgsz: int,
                       conf: float, device: str, classes: list[int]) -> list[dict]:
    """Single-shot full-image YOLO inference for large objects."""
    from ultralytics import YOLO
    model = YOLO(str(weights))
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    res = model.predict(rgb, imgsz=imgsz, conf=conf, device=device,
                        classes=classes, verbose=False)
    out = []
    for r in res:
        if r.boxes is None:
            continue
        xyxy = r.boxes.xyxy.cpu().numpy()
        confs = r.boxes.conf.cpu().numpy()
        clses = r.boxes.cls.cpu().numpy().astype(int)
        for i in range(len(xyxy)):
            x0, y0, x1, y1 = [float(v) for v in xyxy[i]]
            cls_id = int(clses[i])
            out.append({
                "class_id": cls_id,
                "class_image": CLASS_NAMES[cls_id],
                "bbox": [x0, y0, x1, y1],
                "center": [(x0 + x1) / 2, (y0 + y1) / 2],
                "conf": float(confs[i]),
            })
    return out


def _sahi_predict_small(img_bgr: np.ndarray, weights: Path, slice_size: int,
                        overlap: float, conf: float, device: str,
                        classes: set[int]) -> list[dict]:
    """SAHI tiled inference, then filter to small classes."""
    model = AutoDetectionModel.from_pretrained(
        model_type="yolov8",
        model_path=str(weights),
        confidence_threshold=conf,
        image_size=slice_size,
        device=device,
    )
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)
    result = get_sliced_prediction(
        pil_img, model,
        slice_height=slice_size, slice_width=slice_size,
        overlap_height_ratio=overlap, overlap_width_ratio=overlap,
        postprocess_type="GREEDYNMM",
        postprocess_match_metric="IOS",
        postprocess_match_threshold=0.5,
    )
    out = []
    for p in result.object_prediction_list:
        cls_id = int(p.category.id)
        if cls_id not in classes:
            continue
        bbox = p.bbox.to_xyxy()
        x0, y0, x1, y1 = [float(v) for v in bbox]
        out.append({
            "class_id": cls_id,
            "class_image": CLASS_NAMES[cls_id],
            "bbox": [x0, y0, x1, y1],
            "center": [(x0 + x1) / 2, (y0 + y1) / 2],
            "conf": float(p.score.value),
        })
    return out


def _nms_per_class(syms: list[dict], iou_thresh: float = 0.45) -> list[dict]:
    """Remove duplicates within same class via simple NMS."""
    by_cls: dict[int, list[dict]] = defaultdict(list)
    for s in syms:
        by_cls[s["class_id"]].append(s)
    keep = []
    for cls, items in by_cls.items():
        items = sorted(items, key=lambda x: -x["conf"])
        suppressed = [False] * len(items)
        for i in range(len(items)):
            if suppressed[i]:
                continue
            keep.append(items[i])
            xi0, yi0, xi1, yi1 = items[i]["bbox"]
            ai = (xi1 - xi0) * (yi1 - yi0)
            for j in range(i + 1, len(items)):
                if suppressed[j]:
                    continue
                xj0, yj0, xj1, yj1 = items[j]["bbox"]
                ix0, iy0 = max(xi0, xj0), max(yi0, yj0)
                ix1, iy1 = min(xi1, xj1), min(yi1, yj1)
                iw, ih = max(0, ix1 - ix0), max(0, iy1 - iy0)
                inter = iw * ih
                aj = (xj1 - xj0) * (yj1 - yj0)
                union = ai + aj - inter
                if union > 0 and inter / union >= iou_thresh:
                    suppressed[j] = True
    return keep


def detect_two_stage(img_bgr: np.ndarray, weights: Path, large_imgsz: int,
                     small_slice: int, small_overlap: float,
                     base_conf: float, device: str) -> list[dict]:
    """Pass 1: large objects full-image. Pass 2: small via SAHI. Merge + per-class conf filter."""
    print("    Pass 1 (large equipment, full-image)...")
    large = _yolo_predict_full(img_bgr, weights, imgsz=large_imgsz,
                               conf=base_conf, device=device,
                               classes=sorted(LARGE_CLASSES))
    print(f"      large detections: {len(large)}")

    print("    Pass 2 (small symbols, SAHI tiled)...")
    small = _sahi_predict_small(img_bgr, weights, slice_size=small_slice,
                                overlap=small_overlap, conf=base_conf,
                                device=device, classes=SMALL_CLASSES)
    print(f"      small detections: {len(small)}")

    merged = large + small
    # Per-class conf filtering
    filtered = [s for s in merged if s["conf"] >= CONF_PER_CLASS.get(s["class_id"], base_conf)]
    print(f"      after per-class conf filter: {len(filtered)}")
    # Cross-pass NMS within each class
    deduped = _nms_per_class(filtered, iou_thresh=0.45)
    # Assign IDs
    for i, s in enumerate(deduped):
        s["id"] = f"S_{i:04d}"
    return deduped


# --------------------------------------------------------------------------- #
# 3. OCR (PaddleOCR tiled)  -- copy from v9
# --------------------------------------------------------------------------- #
def run_ocr(img_bgr: np.ndarray, lang: str = "en",
            tile: int = 1024, overlap: int = 128,
            progress_cb=None) -> list[dict]:
    """타일 OCR. `progress_cb(fraction)` 으로 stage 내 진행률(0.0~1.0) 보고."""
    from paddleocr import PaddleOCR
    try:
        ocr = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False, use_gpu=True,
                        det_db_thresh=0.2, det_db_box_thresh=0.4, det_db_unclip_ratio=2.0)
        _probe = np.zeros((64, 64, 3), dtype=np.uint8); _probe[:] = 255
        ocr.ocr(_probe, cls=True)
    except Exception as e:
        print(f"[ocr] GPU failed ({type(e).__name__}); falling back to CPU")
        ocr = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False, use_gpu=False,
                        det_db_thresh=0.2, det_db_box_thresh=0.4, det_db_unclip_ratio=2.0)
    H, W = img_bgr.shape[:2]
    stride = tile - overlap
    raw: list[tuple] = []
    yy = list(range(0, max(1, H - tile + 1), stride))
    if not yy or yy[-1] + tile < H:
        yy.append(max(0, H - tile))
    xx = list(range(0, max(1, W - tile + 1), stride))
    if not xx or xx[-1] + tile < W:
        xx.append(max(0, W - tile))
    total_tiles = max(1, len(yy) * len(xx))
    done_tiles = 0
    for y0 in yy:
        for x0 in xx:
            sub = img_bgr[y0:y0 + tile, x0:x0 + tile]
            if sub.size == 0:
                done_tiles += 1
                if progress_cb:
                    progress_cb(done_tiles / total_tiles)
                continue
            try:
                res = ocr.ocr(sub, cls=True)
            except Exception:
                done_tiles += 1
                if progress_cb:
                    progress_cb(done_tiles / total_tiles)
                continue
            done_tiles += 1
            if progress_cb:
                progress_cb(done_tiles / total_tiles)
            if not res or res[0] is None:
                continue
            for item in res[0]:
                box, (text, conf) = item
                shifted = [(pt[0] + x0, pt[1] + y0) for pt in box]
                xs = [pt[0] for pt in shifted]; ys = [pt[1] for pt in shifted]
                bx0, by0 = min(xs), min(ys); bx1, by1 = max(xs), max(ys)
                dx = shifted[1][0] - shifted[0][0]
                dy = shifted[1][1] - shifted[0][1]
                rot = math.degrees(math.atan2(dy, dx))
                raw.append((bx0, by0, bx1, by1, str(text).strip(), float(conf), float(rot)))
    out = []
    used = [False] * len(raw)
    for i in range(len(raw)):
        if used[i]:
            continue
        used[i] = True
        x0, y0, x1, y1, text, conf, rot = raw[i]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for j in range(i + 1, len(raw)):
            if used[j]:
                continue
            x0b, y0b, x1b, y1b, tb, cb, rb = raw[j]
            cxb, cyb = (x0b + x1b) / 2, (y0b + y1b) / 2
            if abs(cx - cxb) < 12 and abs(cy - cyb) < 12 and tb == text:
                used[j] = True
        out.append({
            "id": f"T_{len(out):04d}",
            "text": text,
            "bbox": [float(x0), float(y0), float(x1), float(y1)],
            "center": [float(cx), float(cy)],
            "rotation": float(rot),
            "conf": float(conf),
        })
    return out


def parse_tag(text: str):
    s = text.strip().upper().replace(" ", "")
    m = TAG_PATTERN.match(s)
    if not m:
        return None
    return {"prefix": m.group(1), "num": m.group(2), "suffix": m.group(3) or None}


def associate_text(symbols: list[dict], texts: list[dict], k: int = 4) -> None:
    if not texts:
        for s in symbols:
            s["tag"] = None; s["tag_parsed"] = None; s["class_text"] = None
            s["class_final"] = s["class_image"]
            s["class_evidence"] = {"text_match": None, "rule": "IMAGE_ONLY",
                                   "detect_conf": s["conf"]}
        return
    txt_centers = np.array([t["center"] for t in texts], dtype=np.float32)
    for s in symbols:
        sc = np.array(s["center"], dtype=np.float32)
        dists = np.linalg.norm(txt_centers - sc, axis=1)
        order = np.argsort(dists)[:k]
        candidates = [(texts[i], float(dists[i])) for i in order]
        chosen = None
        for t, d in candidates:
            p = parse_tag(t["text"])
            if p and PREFIX_TO_CLASS.get(p["prefix"]) == s["class_image"]:
                chosen = (t, d, p, "PREFIX_MATCH_NEAREST"); break
        if chosen is None:
            for t, d in candidates:
                p = parse_tag(t["text"])
                if p:
                    chosen = (t, d, p, "NEAREST_TAG"); break
        if chosen is None:
            t, d = candidates[0]
            chosen = (t, d, None, "NEAREST_NONTAG")
        t, d, p, rule = chosen
        s["tag"] = t["text"] if p else None
        s["tag_parsed"] = p
        if p:
            cls_text = PREFIX_TO_CLASS.get(p["prefix"])
            s["class_text"] = cls_text
            if cls_text and cls_text != s["class_image"]:
                s["class_final"] = cls_text
                s["class_evidence"] = {
                    "text_match": t["text"], "prefix_match": True,
                    "rule": "TEXT_OVERRIDE_IMAGE",
                    "detect_conf": s["conf"], "match_conf": float(t["conf"]),
                    "distance_px": d,
                }
            else:
                s["class_final"] = s["class_image"]
                s["class_evidence"] = {
                    "text_match": t["text"],
                    "prefix_match": cls_text == s["class_image"],
                    "rule": rule, "detect_conf": s["conf"],
                    "match_conf": float(t["conf"]), "distance_px": d,
                }
        else:
            s["class_text"] = None; s["class_final"] = s["class_image"]
            s["class_evidence"] = {
                "text_match": t["text"], "rule": rule,
                "detect_conf": s["conf"], "match_conf": float(t["conf"]),
                "distance_px": d,
            }


# --------------------------------------------------------------------------- #
# 5/6. Lines + graph (copy from v9, slight tuning)
# --------------------------------------------------------------------------- #
def extract_lines_pdf(pdf_path: Path, dpi: int = 300,
                      symbols: list[dict] | None = None) -> list[list[float]]:
    """Extract line segments directly from PDF vector content (path objects).

    Returns lines in image-pixel coordinates (matching render_pdf at same dpi).
    Symbol bboxes are *not* erased — vector lines are clean to begin with.
    """
    doc = fitz.open(str(pdf_path))
    page = doc[0]
    pw, ph = page.rect.width, page.rect.height  # PDF user-space (points)
    # match render_pdf: image is dpi/72 scale of page rect
    img_w = pw * dpi / 72.0
    img_h = ph * dpi / 72.0
    sx = img_w / pw
    sy = img_h / ph
    # bbox erase set (in image px) — small symbol crops on top of pipe joints
    erase_boxes = []
    if symbols:
        for s in symbols:
            x0, y0, x1, y1 = s["bbox"]
            erase_boxes.append((x0 - 4, y0 - 4, x1 + 4, y1 + 4))

    def in_erase(x: float, y: float) -> bool:
        for ex0, ey0, ex1, ey1 in erase_boxes:
            if ex0 <= x <= ex1 and ey0 <= y <= ey1:
                return True
        return False

    lines: list[list[float]] = []
    for d in page.get_drawings():
        # filter: skip filled fills (likely text glyphs / hatch)
        # keep only stroked paths
        if d.get("type") not in (None, "s", "fs"):
            continue
        cur = None
        for item in d.get("items", []):
            kind = item[0]
            if kind == "l":
                p1, p2 = item[1], item[2]
                x1, y1 = p1.x * sx, p1.y * sy
                x2, y2 = p2.x * sx, p2.y * sy
                # skip lines fully inside a symbol bbox (likely symbol-internal)
                if in_erase(x1, y1) and in_erase(x2, y2):
                    continue
                # skip very short segments
                dx = x2 - x1; dy = y2 - y1
                if dx * dx + dy * dy < 25:
                    continue
                lines.append([float(x1), float(y1), float(x2), float(y2)])
            # ignore curves/rects for piping — they are vessel borders / text
    doc.close()
    return lines


def extract_lines(img_bgr: np.ndarray, symbols: list[dict],
                  min_length: int = 18, max_gap: int = 18) -> list[list[float]]:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    masked = gray.copy()
    for s in symbols:
        x0, y0, x1, y1 = [int(v) for v in s["bbox"]]
        pad = 3
        masked[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad] = 255
    _, bw = cv2.threshold(masked, 200, 255, cv2.THRESH_BINARY_INV)
    edges = cv2.Canny(bw, 30, 100, apertureSize=3)
    lines = cv2.HoughLinesP(edges, rho=1, theta=np.pi / 180,
                            threshold=40, minLineLength=min_length, maxLineGap=max_gap)
    if lines is None:
        return []
    return [[float(l[0][0]), float(l[0][1]), float(l[0][2]), float(l[0][3])] for l in lines]


class UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))
    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]; x = self.p[x]
        return x
    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def build_graph(symbols: list[dict], lines: list[list[float]],
                snap_dist: float = 24.0) -> tuple[list[dict], list[str]]:
    n_pts = 2 * len(lines)
    uf = UnionFind(n_pts)
    pts = []
    for x1, y1, x2, y2 in lines:
        pts.append((x1, y1)); pts.append((x2, y2))
    cell = max(snap_dist, 8.0)
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (x, y) in enumerate(pts):
        grid[(int(x // cell), int(y // cell))].append(i)
    for i, (x, y) in enumerate(pts):
        cx, cy = int(x // cell), int(y // cell)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for j in grid.get((cx + dx, cy + dy), ()):
                    if j <= i: continue
                    if (pts[j][0] - x) ** 2 + (pts[j][1] - y) ** 2 <= snap_dist * snap_dist:
                        uf.union(i, j)
    sym_attach: dict[int, str] = {}
    slack = max(snap_dist, 28.0)
    for i, (x, y) in enumerate(pts):
        best_id, best_d = None, slack
        for s in symbols:
            x0, y0, x1, y1 = s["bbox"]
            dx = max(x0 - x, 0, x - x1); dy = max(y0 - y, 0, y - y1)
            d = math.hypot(dx, dy)
            if d < best_d:
                best_id, best_d = s["id"], d
        if best_id:
            sym_attach[i] = best_id
    comp: dict[int, list[int]] = defaultdict(list)
    for i in range(n_pts):
        comp[uf.find(i)].append(i)
    edges: list[dict] = []; warnings: list[str] = []
    eid = 0
    for cid, members in comp.items():
        sym_eps = [(i, sym_attach[i]) for i in members if i in sym_attach]
        if len(sym_eps) < 2:
            continue
        member_set = set(members)
        adj: dict[int, list[int]] = defaultdict(list)
        for i in members:
            partner = i ^ 1
            if partner in member_set:
                adj[i].append(partner)
        for i in members:
            x, y = pts[i]
            cx, cy = int(x // cell), int(y // cell)
            for dgy in (-1, 0, 1):
                for dgx in (-1, 0, 1):
                    for j in grid.get((cx + dgx, cy + dgy), ()):
                        if j == i or j not in member_set: continue
                        if (pts[j][0] - x) ** 2 + (pts[j][1] - y) ** 2 <= snap_dist * snap_dist:
                            adj[i].append(j)
        sym_set = {i: sid for i, sid in sym_eps}
        seen_pairs: set[tuple[str, str]] = set()
        for src, src_sid in sym_eps:
            visited = {src: None}; queue = [src]
            while queue:
                cur = queue.pop(0)
                for nb in adj[cur]:
                    if nb in visited: continue
                    visited[nb] = cur
                    if nb in sym_set and sym_set[nb] != src_sid:
                        path_idx = [nb]; pp = cur
                        while pp is not None:
                            path_idx.append(pp); pp = visited[pp]
                        path_idx.reverse()
                        polyline = [[pts[i][0], pts[i][1]] for i in path_idx]
                        a_sid, b_sid = src_sid, sym_set[nb]
                        key = tuple(sorted((a_sid, b_sid)))
                        if key in seen_pairs: continue
                        seen_pairs.add(key)
                        edges.append({
                            "id": f"E_{eid:04d}",
                            "from_node": a_sid, "to_node": b_sid,
                            "polyline": polyline, "line_kind": "process",
                            "via_pipe_count": max(1, len(path_idx) // 2),
                        })
                        eid += 1
                    else:
                        queue.append(nb)
    orphans = sum(1 for cid, members in comp.items()
                  if sum(1 for i in members if i in sym_attach) < 2)
    if orphans:
        warnings.append(f"orphan_components: {orphans}")
    return edges, warnings


def write_outputs(out_dir: Path, source_file: str, scene: tuple[int, int],
                  symbols: list[dict], texts: list[dict], edges: list[dict],
                  warnings: list[str], roi: tuple[int, int, int, int]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    W, H = scene
    ai_symbols = []
    for s in symbols:
        x0, y0, x1, y1 = s["bbox"]
        cx, cy = s["center"]
        cls_final = s.get("class_final", s["class_image"])
        ai_symbols.append({
            "id": s["id"],
            "bbox": {"xmin": x0, "ymin": y0, "xmax": x1, "ymax": y1,
                     "width": x1 - x0, "height": y1 - y0},
            "center": {"x": cx, "y": cy},
            "class_image": s["class_image"], "class_text": s.get("class_text"),
            "class_final": cls_final,
            "class_evidence": s.get("class_evidence", {}),
            "tag": s.get("tag"), "tag_parsed": s.get("tag_parsed"),
            "category": CATEGORY_FOR_CLASS.get(cls_final, "unknown"),
            "rotation": 0.0,
            "ports": [
                {"id": "p1", "side": "top", "pos": [cx, y0]},
                {"id": "p2", "side": "right", "pos": [x1, cy]},
                {"id": "p3", "side": "bottom", "pos": [cx, y1]},
                {"id": "p4", "side": "left", "pos": [x0, cy]},
            ],
            "conf": {"detect": s["conf"]},
            "source": "yolo_v10_two_stage",
        })
    ai = {
        "schemaVersion": "0.4",
        "metadata": {
            "sourceFile": source_file,
            "parseDate": datetime.now().astimezone().isoformat(),
            "coordinateSystem": "image_pixel",
            "drawingExtents": {"x": 0, "y": 0, "width": W, "height": H},
            "drawingROI": {"x0": roi[0], "y0": roi[1], "x1": roi[2], "y1": roi[3]},
            "totals": {"symbols": len(ai_symbols), "edges": len(edges),
                       "texts": len(texts)},
            "model": "v10_two_stage",
        },
        "symbols": ai_symbols, "edges": edges, "texts": texts, "warnings": warnings,
    }
    (out_dir / "ai.json").write_text(json.dumps(ai, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
    backend_nodes = []
    for s in symbols:
        x0, y0, x1, y1 = s["bbox"]
        cls_final = s.get("class_final", s["class_image"])
        category = CATEGORY_FOR_CLASS.get(cls_final, "unknown").upper()
        symbol_type = re.sub(r"[\s\-]+", "_", cls_final).upper()
        backend_nodes.append({
            "id": s["id"],
            "type": "symbol",
            "category": category,
            "symbol_type": symbol_type,
            "class_name": cls_final,
            "tag": s.get("tag") or "",
            "x": (x0 + x1) / 2, "y": (y0 + y1) / 2,
            "width": x1 - x0, "height": y1 - y0,
            "rotation": 0,
            "confidence": round(float(s["conf"]), 4),
        })
    backend_edges = []
    for e in edges:
        segs = []; pl = e["polyline"]
        for a, b in zip(pl[:-1], pl[1:]):
            segs.append({"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1]})
        backend_edges.append({
            "id": e["id"], "from": e["from_node"], "to": e["to_node"],
            "pipe_segments": segs,
        })
    backend = {
        "schema_version": "0.4",
        "scene": {"width": W, "height": H},
        "nodes": backend_nodes, "edges": backend_edges,
    }
    (out_dir / "backend.json").write_text(json.dumps(backend, indent=2, ensure_ascii=False),
                                          encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--weights", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--large-imgsz", type=int, default=1280)
    ap.add_argument("--small-slice", type=int, default=1024)
    ap.add_argument("--small-overlap", type=float, default=0.30)
    ap.add_argument("--base-conf", type=float, default=0.20)
    ap.add_argument("--device", default="cuda:0")
    args = ap.parse_args()

    pdf = Path(args.pdf); out = Path(args.out)
    print(f"[1/7] render {pdf.name} @ DPI {args.dpi}")
    img, (W, H) = render_pdf(pdf, dpi=args.dpi)
    print(f"     image: {W}x{H}")

    print("[2/7] detect drawing boundary (ROI)")
    roi = detect_drawing_boundary(img)
    print(f"     ROI: {roi}  (excludes legend/title block)")

    print("[3/7] 2-stage detection")
    syms = detect_two_stage(img, Path(args.weights),
                            large_imgsz=args.large_imgsz,
                            small_slice=args.small_slice,
                            small_overlap=args.small_overlap,
                            base_conf=args.base_conf, device=args.device)
    syms = filter_by_roi(syms, roi)
    for i, s in enumerate(syms):
        s["id"] = f"S_{i:04d}"
    print(f"     after ROI filter: {len(syms)} symbols")

    print("[4/7] PaddleOCR (tiled)")
    texts = run_ocr(img)
    texts = filter_by_roi(texts, roi)
    print(f"     texts (in ROI): {len(texts)}")

    print("[5/7] symbol-text association")
    associate_text(syms, texts, k=4)
    n_tag = sum(1 for s in syms if s.get("tag"))
    print(f"     tagged: {n_tag}/{len(syms)}")

    print("[6/7] line + graph build")
    pdf_lines = extract_lines_pdf(pdf, dpi=args.dpi, symbols=syms)
    if len(pdf_lines) >= 200:
        lines = pdf_lines
        line_src = "pdf_vector"
    else:
        print(f"     pdf vector lines={len(pdf_lines)} (too few) -> falling back to Hough")
        lines = extract_lines(img, syms)
        line_src = "hough"
    print(f"     line segments ({line_src}): {len(lines)}")
    edges, warns = build_graph(syms, lines, snap_dist=24.0)
    print(f"     edges: {len(edges)}")

    print(f"[7/7] writing outputs -> {out}")
    write_outputs(out, source_file=pdf.name, scene=(W, H),
                  symbols=syms, texts=texts, edges=edges, warnings=warns,
                  roi=roi)
    print("done.")


if __name__ == "__main__":
    main()
