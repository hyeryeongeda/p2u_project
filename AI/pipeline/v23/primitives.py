#!/usr/bin/env python
"""build_vector_dataset.py — extract vector primitive sequences per symbol.

For each annotation in v24 synth + real D1/D2/D3:
- Read DXF, find primitives (LINE/ARC/CIRCLE/LWPOLYLINE) inside annotation's world_bbox
- For real DXF, virtualize INSERTs (so symbols become their underlying primitives, uniform with synth)
- Normalize coords to local frame (center at 0, longest half = 1)
- Tokenize as fixed-length sequence (max_len entities)

Output (under --out):
  X_train.npy  shape (N, max_len, F)
  y_train.npy  shape (N,)
  X_val.npy, y_val.npy   (real D1/D2/D3 GT)
  manifest.json (classes, counts, lengths)

Token format (F=11):
  [type_onehot(5), x1, y1, x2, y2, extra1, extra2]
  type 0=LINE, 1=ARC, 2=CIRCLE, 3=POLYSEGMENT, 4=PAD
  coords are in local frame [-1, 1]
  extras: for ARC/CIRCLE, (radius, normalized_angle_span) else 0
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import ezdxf
import numpy as np


def norm_cls(s: str) -> str:
    return " ".join(str(s).split()).strip().lower()


# ---------- entity extraction ----------

def extract_primitives(msp_or_block, world_bbox, parent_transform=None):
    """Yield (type, coords_tuple) for each primitive inside world_bbox.
    Recursively expands INSERT via virtual_entities. parent_transform is OCS×scale×translate."""
    x1, y1, x2, y2 = world_bbox
    primitives = []

    for e in msp_or_block:
        et = e.dxftype()

        if et == "INSERT":
            # virtual_entities returns the block's primitives, transformed to WCS
            try:
                for ve in e.virtual_entities():
                    primitives.extend(extract_primitives_one(ve, world_bbox))
            except Exception:
                continue
        else:
            primitives.extend(extract_primitives_one(e, world_bbox))

    return primitives


def extract_primitives_one(e, world_bbox):
    """Extract primitive info from a single entity if it intersects world_bbox."""
    x1, y1, x2, y2 = world_bbox
    et = e.dxftype()
    out = []

    def in_box(x, y):
        return x1 <= x <= x2 and y1 <= y <= y2

    def overlap_box(bxs, bys):
        bx1, bx2 = min(bxs), max(bxs)
        by1, by2 = min(bys), max(bys)
        return not (bx2 < x1 or bx1 > x2 or by2 < y1 or by1 > y2)

    if et == "LINE":
        sx, sy = e.dxf.start.x, e.dxf.start.y
        ex, ey = e.dxf.end.x, e.dxf.end.y
        if overlap_box((sx, ex), (sy, ey)):
            out.append(("LINE", (sx, sy, ex, ey, 0.0, 0.0)))

    elif et == "ARC":
        cx, cy = e.dxf.center.x, e.dxf.center.y
        r = e.dxf.radius
        sa = math.radians(e.dxf.start_angle)
        ea = math.radians(e.dxf.end_angle)
        # bbox approximation by sampling endpoints + center
        if overlap_box((cx - r, cx + r), (cy - r, cy + r)):
            sx = cx + r * math.cos(sa); sy = cy + r * math.sin(sa)
            ex = cx + r * math.cos(ea); ey = cy + r * math.sin(ea)
            span = (e.dxf.end_angle - e.dxf.start_angle) % 360
            out.append(("ARC", (sx, sy, ex, ey, r, span / 360.0)))

    elif et == "CIRCLE":
        cx, cy = e.dxf.center.x, e.dxf.center.y
        r = e.dxf.radius
        if overlap_box((cx - r, cx + r), (cy - r, cy + r)):
            out.append(("CIRCLE", (cx, cy, cx + r, cy, r, 1.0)))

    elif et == "LWPOLYLINE":
        try:
            pts = list(e.get_points("xy"))
        except Exception:
            pts = []
        if len(pts) >= 2:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if overlap_box(xs, ys):
                # split into segments
                for i in range(len(pts) - 1):
                    sx, sy = pts[i][0], pts[i][1]
                    ex, ey = pts[i + 1][0], pts[i + 1][1]
                    out.append(("POLYSEG", (sx, sy, ex, ey, 0.0, 0.0)))
                if e.is_closed and len(pts) > 2:
                    sx, sy = pts[-1][0], pts[-1][1]
                    ex, ey = pts[0][0], pts[0][1]
                    out.append(("POLYSEG", (sx, sy, ex, ey, 0.0, 0.0)))

    elif et == "POLYLINE":
        try:
            pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
        except Exception:
            pts = []
        if len(pts) >= 2:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if overlap_box(xs, ys):
                for i in range(len(pts) - 1):
                    sx, sy = pts[i]
                    ex, ey = pts[i + 1]
                    out.append(("POLYSEG", (sx, sy, ex, ey, 0.0, 0.0)))

    return out


# ---------- normalize to local frame ----------

TYPE_TO_IDX = {"LINE": 0, "ARC": 1, "CIRCLE": 2, "POLYSEG": 3}
PAD_IDX = 4
F = 11  # 5 type onehot + 4 coords + 2 extras


def tokenize(prims, world_bbox, max_len):
    """Convert primitives to (max_len, F) array."""
    x1, y1, x2, y2 = world_bbox
    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2
    # use longest half so symbol fits; multiply by small slack
    half = max((x2 - x1) / 2, (y2 - y1) / 2, 1e-6)

    out = np.zeros((max_len, F), dtype=np.float32)

    for i, (typ, coords) in enumerate(prims[:max_len]):
        sx, sy, ex, ey, e1, e2 = coords
        # normalize coords
        nx1 = (sx - cx) / half
        ny1 = (sy - cy) / half
        nx2 = (ex - cx) / half
        ny2 = (ey - cy) / half
        nr = e1 / half  # normalized radius
        # type one-hot
        t = TYPE_TO_IDX.get(typ, PAD_IDX)
        out[i, t] = 1.0
        out[i, 5] = np.clip(nx1, -3, 3)
        out[i, 6] = np.clip(ny1, -3, 3)
        out[i, 7] = np.clip(nx2, -3, 3)
        out[i, 8] = np.clip(ny2, -3, 3)
        out[i, 9] = np.clip(nr, 0, 3)
        out[i, 10] = e2

    # remaining slots: PAD type
    for i in range(min(len(prims), max_len), max_len):
        out[i, PAD_IDX] = 1.0

    return out


# ---------- main ----------

def process_drawing(dxf_path, meta_path, max_len, class_to_idx):
    """Yield (token_array, class_idx, n_prims) for each annotation."""
    try:
        doc = ezdxf.readfile(str(dxf_path))
    except Exception as e:
        return
    msp = doc.modelspace()
    # cache modelspace entities once
    msp_ents = list(msp)
    meta = json.load(open(meta_path, encoding="utf-8"))
    for ann in meta.get("annotation_pixel_boxes", []):
        cls = norm_cls(ann["class"])
        if cls not in class_to_idx:
            continue
        # world_bbox from ann (some have it directly, others have center+half)
        wb = None
        if "world_bbox_xyxy" in ann:
            wbx = ann["world_bbox_xyxy"]
            if isinstance(wbx, dict):
                wb = (wbx["x_min"], wbx["y_min"], wbx["x_max"], wbx["y_max"])
            else:
                wb = tuple(wbx)
        elif "world_center" in ann and "world_half" in ann:
            cx, cy = ann["world_center"]
            hw, hh = ann["world_half"]
            wb = (cx - hw, cy - hh, cx + hw, cy + hh)
        if wb is None:
            continue
        # extract primitives
        prims = extract_primitives(msp_ents, wb)
        if len(prims) == 0:
            continue
        tok = tokenize(prims, wb, max_len)
        yield tok, class_to_idx[cls], len(prims)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synth", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/datasets/synth_v24"))
    ap.add_argument("--real-renders", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/v22_work/renders"))
    ap.add_argument("--real-dxf", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/inputs"))
    ap.add_argument("--out", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/datasets/v24_vec"))
    ap.add_argument("--max-len", type=int, default=64)
    ap.add_argument("--max-per-class", type=int, default=4000)
    ap.add_argument("--limit", type=int, default=10000, help="limit synth drawings")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)

    # collect class set from synth metas
    metas = sorted(args.synth.glob("V*_meta.json"))[:args.limit]
    print(f"[1/4] scanning {len(metas)} synth metas for classes...")
    from collections import Counter
    cls_count = Counter()
    for p in metas:
        m = json.load(open(p, encoding="utf-8"))
        for a in m.get("annotation_pixel_boxes", []):
            cls_count[norm_cls(a["class"])] += 1
    classes = sorted(cls_count.keys())
    class_to_idx = {c: i for i, c in enumerate(classes)}
    (args.out / "classes.txt").write_text("\n".join(classes) + "\n", encoding="utf-8")
    print(f"  classes={len(classes)}, total annotations={sum(cls_count.values())}")

    # ---- train ----
    written = Counter()
    Xs, ys = [], []
    print(f"[2/4] extracting train tokens (cap {args.max_per_class}/class)...")
    for i, p in enumerate(metas):
        if i % 500 == 0:
            print(f"  {i}/{len(metas)}  collected={len(Xs)}  per-class min={min(written.values()) if written else 0} max={max(written.values()) if written else 0}")
        stem = p.name.replace("_meta.json", "")
        dxf_path = args.synth / f"{stem}.dxf"
        if not dxf_path.exists():
            continue
        for tok, cls_idx, n in process_drawing(dxf_path, p, args.max_len, class_to_idx):
            cls = classes[cls_idx]
            if written[cls] >= args.max_per_class:
                continue
            Xs.append(tok)
            ys.append(cls_idx)
            written[cls] += 1

    X_train = np.stack(Xs).astype(np.float32) if Xs else np.zeros((0, args.max_len, F))
    y_train = np.array(ys, dtype=np.int64)
    np.save(args.out / "X_train.npy", X_train)
    np.save(args.out / "y_train.npy", y_train)
    print(f"  X_train.shape={X_train.shape}, y_train.shape={y_train.shape}")
    print(f"  per-class train written:")
    for c in classes:
        print(f"    {written[c]:>5}  {c}")

    # ---- val (real D1/D2/D3) ----
    print(f"[3/4] extracting val tokens from real D1/D2/D3...")
    val_X, val_y, val_src = [], [], []
    real_dxf_map = {
        "D1": "SSAFY학습용데이터(1).dxf",
        "D2": "SSAFY학습용데이터(2).dxf",
        "D3": "SSAFY학습용데이터(3).dxf",
    }
    for d, dxf_name in real_dxf_map.items():
        dxf_path = args.real_dxf / dxf_name
        meta_path = args.real_renders / d / f"{d}_meta.json"
        if not dxf_path.exists() or not meta_path.exists():
            print(f"  [skip] {d}: missing {dxf_path} or {meta_path}")
            continue
        n_d = 0
        for tok, cls_idx, _n in process_drawing(dxf_path, meta_path, args.max_len, class_to_idx):
            val_X.append(tok)
            val_y.append(cls_idx)
            val_src.append(d)
            n_d += 1
        print(f"  {d}: {n_d} val tokens")
    X_val = np.stack(val_X).astype(np.float32) if val_X else np.zeros((0, args.max_len, F))
    y_val = np.array(val_y, dtype=np.int64)
    np.save(args.out / "X_val.npy", X_val)
    np.save(args.out / "y_val.npy", y_val)
    np.save(args.out / "val_src.npy", np.array(val_src))
    print(f"  X_val.shape={X_val.shape}")

    manifest = {
        "classes": classes,
        "max_len": args.max_len,
        "feature_dim": F,
        "n_train": int(X_train.shape[0]),
        "n_val": int(X_val.shape[0]),
        "train_per_class": dict(written),
    }
    json.dump(manifest, open(args.out / "manifest.json", "w"), indent=2)
    print(f"[4/4] done. manifest: {args.out / 'manifest.json'}")


if __name__ == "__main__":
    main()
