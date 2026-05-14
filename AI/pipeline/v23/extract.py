#!/usr/bin/env python
"""eval_v23_plus_vecclf.py — v23-kfold YOLO detector + Phase 3 vector classifier on D1/D2/D3.

Combination never tested before. v23-kfold has best image-only OOD F1 (0.789).
Phase 3 vector classifier has cls_acc 0.961 on GT bboxes.
Combine: detector finds bboxes, classifier overrides class via DXF primitives.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import ezdxf
import torch
from ultralytics import YOLO

# 본 디렉토리 안의 helper 모듈 (이식: ~/MJ-AI/{build_vector_dataset, train_vector_clf,
# eval_v24_real, eval_v24_combined}.py → primitives, vec_clf, utils_v24_real, utils_v24_combined).
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from primitives import extract_primitives_one, tokenize, F as VEC_F  # noqa: E402
from vec_clf import VectorClassifier  # noqa: E402
from utils_v24_real import iou_xyxy, greedy_match, draw_overlay  # noqa: E402
from utils_v24_combined import (  # noqa: E402
    pixel_bbox_to_world, load_render_info, extract_prims_in_world_bbox,
)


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
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--conf", type=float, default=0.40)
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--iou-thr", type=float, default=0.3)
    ap.add_argument("--device", type=str, default="cuda:0")
    ap.add_argument("--no-classifier", action="store_true",
                    help="if set, use detector class only (skip vector classifier)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    # vector classifier
    clf = None
    classes_clf = None
    max_len = None
    if not args.no_classifier:
        ckpt = torch.load(args.clf, map_location=args.device)
        classes_clf = ckpt["classes"]
        max_len = ckpt["max_len"]
        feat_dim = ckpt["feature_dim"]
        clf = VectorClassifier(len(classes_clf), max_len, feat_dim).to(args.device)
        clf.load_state_dict(ckpt["model_state"])
        clf.eval()
        print(f"vec classifier: {len(classes_clf)} classes, max_len={max_len}")

    # v23 kfold per-drawing
    pairs = [
        ("v22_v23kfold_f1", "D1", "SSAFY학습용데이터(1).dxf"),
        ("v22_v23kfold_f2", "D2", "SSAFY학습용데이터(2).dxf"),
        ("v22_v23kfold_f3", "D3", "SSAFY학습용데이터(3).dxf"),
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

        gts = []
        for ann in meta_full.get("annotation_pixel_boxes", []):
            b = ann["pixel_bbox_xyxy"]
            gts.append({"bbox": [b["x_min"], b["y_min"], b["x_max"], b["y_max"]],
                        "cls": ann["class"]})

        # YOLO detector
        det = YOLO(str(weights))
        det_names = det.names
        results = det.predict(source=str(img_path), conf=args.conf,
                              imgsz=args.imgsz, verbose=False, save=False)
        r = results[0]

        # DXF + render info for vector classifier
        if not args.no_classifier:
            render_info = load_render_info(meta_path)
            doc = ezdxf.readfile(str(dxf_path))
            msp_ents = list(doc.modelspace())

        preds = []
        for box in r.boxes:
            xyxy = box.xyxy[0].cpu().numpy().tolist()
            conf_v = float(box.conf[0].cpu().item())
            det_cls_id = int(box.cls[0].cpu().item())
            det_cls = det_names[det_cls_id]
            pred_cls = det_cls
            n_prims = 0
            if not args.no_classifier:
                wb = pixel_bbox_to_world(xyxy, render_info)
                prims = extract_prims_in_world_bbox(msp_ents, wb)
                n_prims = len(prims)
                if n_prims > 0:
                    tok = tokenize(prims, wb, max_len)
                    with torch.no_grad():
                        x = torch.from_numpy(tok[None]).to(args.device)
                        logit = clf(x)
                        pred_idx = int(logit.argmax(-1).item())
                    pred_cls = classes_clf[pred_idx]
            preds.append({"bbox": xyxy, "cls": pred_cls, "conf": conf_v,
                          "det_cls": det_cls, "n_prims": n_prims})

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

    md = ["# v23 detector + Phase 3 vector classifier — D1/D2/D3 OOD",
          "",
          f"detector: v23-kfold (yolov8 / yolov11)",
          f"classifier: {args.clf if not args.no_classifier else 'NONE'}",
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
    md.append("- v23-kfold raw (image-only): F1 0.789, cls_acc 0.811")
    md.append("- v24-kfold + vec clf: F1 0.642, cls_acc 0.849")
    md.append(f"- **v23-kfold + vec clf: F1 {F1:.3f}, cls_acc {CA:.3f}**")
    (args.out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print(f"summary written to {args.out / 'summary.md'}")


if __name__ == "__main__":
    main()
