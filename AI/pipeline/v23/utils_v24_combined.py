#!/usr/bin/env python
"""eval_v24_combined.py — detector (RT-DETR) + vector classifier.

Pipeline per drawing:
  1. RT-DETR predicts boxes (in pixel coords)
  2. For each pixel bbox, convert to world bbox using D{N}_meta.json render_info
  3. Extract DXF primitives in world bbox
  4. Vector classifier predicts class
  5. Replace detector class with classifier class
  6. Score TP/FP/FN vs GT (greedy IoU >= 0.3)

Uses kfold weights (fold_i for D_i held-out) for honest OOD eval.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import ezdxf
import numpy as np
import torch
from ultralytics import RTDETR

# 본 디렉토리 안의 helper 모듈
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from primitives import (  # noqa: E402
    extract_primitives_one, tokenize, F as VEC_F, norm_cls,
)
from vec_clf import VectorClassifier  # noqa: E402
from utils_v24_real import iou_xyxy, greedy_match, draw_overlay  # noqa: E402


def pixel_bbox_to_world(px_bbox, render_info):
    """Convert pixel bbox xyxy to world bbox xyxy."""
    wxl, wyl, wxh, wyh = render_info["world_bbox_xyxy"]
    W = render_info["image_size_px"][0]
    H = render_info["image_size_px"][1]
    # x: pixel_x = (world_x - wxl) / (wxh - wxl) * W
    # invert
    def px2w_x(px): return wxl + (px / W) * (wxh - wxl)
    def px2w_y(py): return wyh - (py / H) * (wyh - wyl)  # y is flipped
    x1, y1, x2, y2 = px_bbox
    wx1 = px2w_x(x1); wx2 = px2w_x(x2)
    wy1 = px2w_y(y2); wy2 = px2w_y(y1)
    return (min(wx1, wx2), min(wy1, wy2), max(wx1, wx2), max(wy1, wy2))


def load_render_info(meta_path):
    """Construct render_info from real D{N}_meta.json (has world_bbox_xyxy + ch0 size)."""
    m = json.load(open(meta_path, encoding="utf-8"))
    wb = m["world_bbox_xyxy"]
    if isinstance(wb, dict):
        wb = (wb["x_min"], wb["y_min"], wb["x_max"], wb["y_max"])
    ch0 = m["channels"]["ch0"]
    return {
        "world_bbox_xyxy": wb,
        "image_size_px": (ch0["width"], ch0["height"]),
    }


def extract_prims_in_world_bbox(msp_ents, world_bbox, max_len=64):
    """Mirror of build_vector_dataset.extract_primitives but with virtualization."""
    out = []
    for e in msp_ents:
        if e.dxftype() == "INSERT":
            try:
                for ve in e.virtual_entities():
                    out.extend(extract_primitives_one(ve, world_bbox))
            except Exception:
                continue
        else:
            out.extend(extract_primitives_one(e, world_bbox))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clf", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/runs/v24_vecclf/best.pt"))
    ap.add_argument("--runs-root", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/runs"))
    ap.add_argument("--renders", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/v22_work/renders"))
    ap.add_argument("--real-dxf", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/inputs"))
    ap.add_argument("--out", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/runs/v24_combined_eval"))
    ap.add_argument("--conf", type=float, default=0.40)
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--iou-thr", type=float, default=0.3)
    ap.add_argument("--device", type=str, default="cuda:0")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    # load classifier
    ckpt = torch.load(args.clf, map_location=args.device)
    classes = ckpt["classes"]
    max_len = ckpt["max_len"]
    feat_dim = ckpt["feature_dim"]
    clf = VectorClassifier(len(classes), max_len, feat_dim).to(args.device)
    clf.load_state_dict(ckpt["model_state"])
    clf.eval()
    print(f"vec classifier loaded: {len(classes)} classes, max_len={max_len}")

    pairs = [
        ("v24_kfold_fold1", "D1", "SSAFY학습용데이터(1).dxf"),
        ("v24_kfold_fold2", "D2", "SSAFY학습용데이터(2).dxf"),
        ("v24_kfold_fold3", "D3", "SSAFY학습용데이터(3).dxf"),
    ]

    rows = []
    totals = dict(tp=0, fp=0, fn=0, cls_correct=0)

    for run_name, d, dxf_name in pairs:
        weights = args.runs_root / run_name / "exp" / "weights" / "best.pt"
        if not weights.exists():
            print(f"[skip] {d}: missing {weights}")
            continue
        img_path = args.renders / d / f"{d}_ch0.png"
        meta_path = args.renders / d / f"{d}_meta.json"
        dxf_path = args.real_dxf / dxf_name
        meta_full = json.load(open(meta_path, encoding="utf-8"))

        # GT
        gts = []
        for ann in meta_full.get("annotation_pixel_boxes", []):
            b = ann["pixel_bbox_xyxy"]
            gts.append({"bbox": [b["x_min"], b["y_min"], b["x_max"], b["y_max"]],
                        "cls": ann["class"]})

        # detector
        det = RTDETR(str(weights))
        results = det.predict(source=str(img_path), conf=args.conf,
                              imgsz=args.imgsz, verbose=False, save=False)
        r = results[0]
        det_names = det.names

        # render info + dxf
        render_info = load_render_info(meta_path)
        doc = ezdxf.readfile(str(dxf_path))
        msp_ents = list(doc.modelspace())

        preds = []
        for box in r.boxes:
            xyxy = box.xyxy[0].cpu().numpy().tolist()
            conf_v = float(box.conf[0].cpu().item())
            det_cls_id = int(box.cls[0].cpu().item())
            det_cls = det_names[det_cls_id]
            # convert to world bbox
            wb = pixel_bbox_to_world(xyxy, render_info)
            # extract primitives + tokenize
            prims = extract_prims_in_world_bbox(msp_ents, wb)
            if len(prims) == 0:
                # fall back to detector class
                pred_cls = det_cls
            else:
                tok = tokenize(prims, wb, max_len)
                with torch.no_grad():
                    x = torch.from_numpy(tok[None]).to(args.device)
                    logit = clf(x)
                    pred_idx = int(logit.argmax(-1).item())
                pred_cls = classes[pred_idx]
            preds.append({"bbox": xyxy, "cls": pred_cls,
                          "conf": conf_v, "det_cls": det_cls,
                          "n_prims": len(prims)})

        tp, fp, fn, cls_correct, matches = greedy_match(preds, gts, iou_thr=args.iou_thr)
        P = tp / (tp + fp) if (tp + fp) else 0.0
        R = tp / (tp + fn) if (tp + fn) else 0.0
        F1 = 2 * P * R / (P + R) if (P + R) else 0.0
        CA = cls_correct / tp if tp else 0.0

        json.dump({"drawing": d, "fold": run_name, "preds": preds, "gts": gts,
                   "matches": matches, "tp": tp, "fp": fp, "fn": fn,
                   "cls_correct": cls_correct, "P": P, "R": R, "F1": F1, "cls_acc": CA},
                  open(args.out / f"{d}_pred.json", "w"), indent=2)
        draw_overlay(img_path, preds, gts, matches, args.out / f"{d}_overlay.png")
        print(f"{d} ({run_name}): TP={tp} FP={fp} FN={fn} P={P:.3f} R={R:.3f} F1={F1:.3f} cls_acc={CA:.3f}")
        rows.append((d, len(gts), len(preds), tp, fp, fn, P, R, F1, CA))
        totals["tp"] += tp; totals["fp"] += fp; totals["fn"] += fn; totals["cls_correct"] += cls_correct

    tp = totals["tp"]; fp = totals["fp"]; fn = totals["fn"]
    P = tp / (tp + fp) if (tp + fp) else 0.0
    R = tp / (tp + fn) if (tp + fn) else 0.0
    F1 = 2 * P * R / (P + R) if (P + R) else 0.0
    CA = totals["cls_correct"] / tp if tp else 0.0
    print(f"TOTAL: TP={tp} FP={fp} FN={fn} P={P:.3f} R={R:.3f} F1={F1:.3f} cls_acc={CA:.3f}")

    md = ["# v24 — Combined detector + vector classifier (Phase 3)", "",
          "Pipeline: kfold RT-DETR detect → DXF primitive extract → transformer classify",
          "",
          "| drawing | fold | GT | Pred | TP | FP | FN | P | R | F1 | cls_acc |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r, (run_name, _, _) in zip(rows, pairs):
        md.append("| {} | {} | {} | {} | {} | {} | {} | {:.3f} | {:.3f} | **{:.3f}** | {:.3f} |".format(
            r[0], run_name, r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]))
    md.append("| **TOTAL** | — | {} | {} | {} | {} | {} | **{:.3f}** | **{:.3f}** | **{:.3f}** | **{:.3f}** |".format(
        sum(r[1] for r in rows), sum(r[2] for r in rows), tp, fp, fn, P, R, F1, CA))
    md.append("")
    md.append("Comparison:")
    md.append("- v23-kfold (image-only): F1 0.789, cls_acc 0.811")
    md.append("- v24-kfold (RT-DETR alone): F1 0.642, cls_acc 0.785")
    md.append(f"- **v24-combined (Phase 3): F1 {F1:.3f}, cls_acc {CA:.3f}**")
    (args.out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print(f"summary written to {args.out / 'summary.md'}")


if __name__ == "__main__":
    main()
