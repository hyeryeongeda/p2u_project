#!/usr/bin/env python
"""eval_v24_real.py — run v24 RT-DETR on D1/D2/D3 real drawings and score vs GT.

Outputs:
  runs/v24_rtdetr/eval_real/
    D{1,2,3}_pred.json
    D{1,2,3}_overlay.png   (TP green / FN+FP red / wrong-class yellow)
    summary.md             (per-drawing F1/cls-acc + total)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from ultralytics import RTDETR


def norm_cls(s: str) -> str:
    return " ".join(str(s).split()).strip().lower()


def iou_xyxy(a, b):
    inter_x1 = max(a[0], b[0]); inter_y1 = max(a[1], b[1])
    inter_x2 = min(a[2], b[2]); inter_y2 = min(a[3], b[3])
    iw = max(0.0, inter_x2 - inter_x1); ih = max(0.0, inter_y2 - inter_y1)
    inter = iw * ih
    aa = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    bb = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = aa + bb - inter
    return inter / union if union > 0 else 0.0


def greedy_match(preds, gts, iou_thr=0.3):
    """preds: list of dict {bbox, cls, conf}. gts: list of dict {bbox, cls}.
    Returns (tp, fp, fn, cls_correct_among_localized, matches)."""
    matched_gt = [False] * len(gts)
    tp = 0
    fp = 0
    cls_correct = 0
    matches = []
    pred_sorted = sorted(range(len(preds)), key=lambda i: preds[i]["conf"], reverse=True)
    for pi in pred_sorted:
        p = preds[pi]
        best_iou = 0
        best_gi = -1
        for gi, g in enumerate(gts):
            if matched_gt[gi]:
                continue
            iou = iou_xyxy(p["bbox"], g["bbox"])
            if iou > best_iou:
                best_iou = iou
                best_gi = gi
        if best_iou >= iou_thr and best_gi >= 0:
            matched_gt[best_gi] = True
            tp += 1
            if norm_cls(p["cls"]) == norm_cls(gts[best_gi]["cls"]):
                cls_correct += 1
                matches.append({"pred_idx": pi, "gt_idx": best_gi, "iou": best_iou, "kind": "tp_correct"})
            else:
                matches.append({"pred_idx": pi, "gt_idx": best_gi, "iou": best_iou, "kind": "tp_wrong_cls",
                                "pred_cls": p["cls"], "gt_cls": gts[best_gi]["cls"]})
        else:
            fp += 1
            matches.append({"pred_idx": pi, "gt_idx": -1, "kind": "fp"})
    fn = sum(1 for m in matched_gt if not m)
    for gi, m in enumerate(matched_gt):
        if not m:
            matches.append({"pred_idx": -1, "gt_idx": gi, "kind": "fn"})
    return tp, fp, fn, cls_correct, matches


def draw_overlay(img_path, preds, gts, matches, out_path):
    img = cv2.imread(str(img_path))
    if img is None:
        print(f"  [warn] cannot read {img_path}")
        return
    GREEN = (60, 200, 60)
    RED = (40, 40, 220)
    YELLOW = (40, 220, 220)
    BLUE = (220, 120, 40)
    for m in matches:
        if m["kind"] == "tp_correct":
            b = preds[m["pred_idx"]]["bbox"]
            x1, y1, x2, y2 = (int(v) for v in b)
            cv2.rectangle(img, (x1, y1), (x2, y2), GREEN, 2)
        elif m["kind"] == "tp_wrong_cls":
            b = preds[m["pred_idx"]]["bbox"]
            x1, y1, x2, y2 = (int(v) for v in b)
            cv2.rectangle(img, (x1, y1), (x2, y2), YELLOW, 2)
        elif m["kind"] == "fp":
            b = preds[m["pred_idx"]]["bbox"]
            x1, y1, x2, y2 = (int(v) for v in b)
            cv2.rectangle(img, (x1, y1), (x2, y2), RED, 2)
        elif m["kind"] == "fn":
            b = gts[m["gt_idx"]]["bbox"]
            x1, y1, x2, y2 = (int(v) for v in b)
            cv2.rectangle(img, (x1, y1), (x2, y2), BLUE, 2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), img)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", type=Path, required=True)
    ap.add_argument("--renders", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/v22_work/renders"))
    ap.add_argument("--out", type=Path,
                    default=Path("/home/j-k14s306/MJ-AI/runs/v24_rtdetr/eval_real"))
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--iou-thr", type=float, default=0.3)
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    model = RTDETR(str(args.weights))
    names = model.names

    summary_rows = []
    totals = dict(tp=0, fp=0, fn=0, cls_correct=0)

    for d in ("D1", "D2", "D3"):
        img_path = args.renders / d / f"{d}_ch0.png"
        meta_path = args.renders / d / f"{d}_meta.json"
        if not img_path.exists() or not meta_path.exists():
            print(f"[skip] {d}: missing {img_path} or {meta_path}")
            continue
        meta = json.load(open(meta_path, encoding="utf-8"))
        gts = []
        for ann in meta.get("annotation_pixel_boxes", []):
            b = ann["pixel_bbox_xyxy"]
            gts.append({
                "bbox": [b["x_min"], b["y_min"], b["x_max"], b["y_max"]],
                "cls": ann["class"],
            })

        results = model.predict(
            source=str(img_path),
            conf=args.conf,
            imgsz=args.imgsz,
            verbose=False,
            save=False,
        )
        r = results[0]
        preds = []
        for box in r.boxes:
            xyxy = box.xyxy[0].cpu().numpy().tolist()
            conf = float(box.conf[0].cpu().item())
            cls_id = int(box.cls[0].cpu().item())
            preds.append({
                "bbox": xyxy,
                "cls": names[cls_id],
                "conf": conf,
            })

        tp, fp, fn, cls_correct, matches = greedy_match(preds, gts, iou_thr=args.iou_thr)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        cls_acc = cls_correct / tp if tp else 0.0

        json.dump(
            {"drawing": d, "preds": preds, "gts": gts, "matches": matches,
             "tp": tp, "fp": fp, "fn": fn, "cls_correct": cls_correct,
             "P": precision, "R": recall, "F1": f1, "cls_acc": cls_acc},
            open(args.out / f"{d}_pred.json", "w"), indent=2,
        )
        draw_overlay(img_path, preds, gts, matches, args.out / f"{d}_overlay.png")
        print(f"{d}: TP={tp} FP={fp} FN={fn} P={precision:.3f} R={recall:.3f} F1={f1:.3f} cls_acc={cls_acc:.3f}")
        summary_rows.append((d, len(gts), len(preds), tp, fp, fn, precision, recall, f1, cls_acc))
        totals["tp"] += tp; totals["fp"] += fp; totals["fn"] += fn; totals["cls_correct"] += cls_correct

    tp = totals["tp"]; fp = totals["fp"]; fn = totals["fn"]
    P = tp / (tp + fp) if (tp + fp) else 0.0
    R = tp / (tp + fn) if (tp + fn) else 0.0
    F1 = 2 * P * R / (P + R) if (P + R) else 0.0
    CA = totals["cls_correct"] / tp if tp else 0.0
    print(f"TOTAL: TP={tp} FP={fp} FN={fn} P={P:.3f} R={R:.3f} F1={F1:.3f} cls_acc={CA:.3f}")

    md = ["# v24 RT-DETR — Real-drawing eval", "",
          "| drawing | GT | Pred | TP | FP | FN | P | R | F1 | cls_acc |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in summary_rows:
        md.append("| {} | {} | {} | {} | {} | {} | {:.3f} | {:.3f} | **{:.3f}** | {:.3f} |".format(*r))
    md.append("| **TOTAL** | {} | {} | {} | {} | {} | **{:.3f}** | **{:.3f}** | **{:.3f}** | **{:.3f}** |".format(
        sum(r[1] for r in summary_rows), sum(r[2] for r in summary_rows), tp, fp, fn, P, R, F1, CA))
    md.append("")
    md.append(f"weights: `{args.weights}`")
    md.append(f"conf: {args.conf}, imgsz: {args.imgsz}, iou_thr: {args.iou_thr}")
    (args.out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print(f"summary written to {args.out / 'summary.md'}")


if __name__ == "__main__":
    main()
