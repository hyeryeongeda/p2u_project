"""Evaluators per module type. Loads ground truth and computes metrics."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import numpy as np

from runner import eval_metrics
from runner.io_utils import load_json, safe_path


# ---------------------------------------------------------------------------
# Dataset loading helpers
# ---------------------------------------------------------------------------


def load_eval_metadata(data_path: str | Path) -> dict:
    """Load metadata.json from a data directory and resolve image/label paths."""
    data_dir = Path(data_path).resolve()
    meta_path = data_dir / "metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"metadata.json not found in {data_dir}")
    meta = load_json(meta_path)
    meta["_data_dir"] = data_dir

    images_dir = (data_dir / meta["images_dir"]).resolve()
    labels_dir = (data_dir / meta["labels_dir"]).resolve()
    meta["_images_dir"] = images_dir
    meta["_labels_dir"] = labels_dir

    if "image_files" in meta and meta["image_files"]:
        files = [images_dir / f for f in meta["image_files"]]
    else:
        glob_pat = meta.get("image_glob", "*.jpg")
        files = sorted(images_dir.glob(glob_pat))
    meta["_image_files"] = files

    if "data_yaml" in meta:
        meta["_data_yaml"] = safe_path((data_dir / meta["data_yaml"]).resolve())
    else:
        meta["_data_yaml"] = None

    return meta


def load_yolo_labels(label_path: Path, img_w: int, img_h: int) -> list[dict]:
    """Load YOLO-format labels (class_id cx cy w h, all normalized) and return xyxy boxes."""
    if not label_path.exists():
        return []
    out = []
    with open(label_path, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 5:
                continue
            cls_id = int(float(parts[0]))
            cx, cy, w, h = (float(p) for p in parts[1:5])
            x1 = (cx - w / 2) * img_w
            y1 = (cy - h / 2) * img_h
            x2 = (cx + w / 2) * img_w
            y2 = (cy + h / 2) * img_h
            out.append({"class_id": cls_id, "bbox_xyxy": [x1, y1, x2, y2]})
    return out


# ---------------------------------------------------------------------------
# Base evaluator
# ---------------------------------------------------------------------------


class BaseEvaluator:
    def __init__(self, dataset_metadata: dict):
        self.meta = dataset_metadata
        self.image_files: list[Path] = dataset_metadata["_image_files"]
        self.images_dir: Path = dataset_metadata["_images_dir"]
        self.labels_dir: Path = dataset_metadata["_labels_dir"]
        self.num_classes: int = int(dataset_metadata.get("num_classes", 0))
        self.class_names: list[str] = list(dataset_metadata.get("class_names", []))

    def iter_samples(self) -> Iterator[tuple[Path, list[dict]]]:
        raise NotImplementedError

    def compute(self, predictions: list[Any]) -> dict:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Detection evaluator (DIY mAP)
# ---------------------------------------------------------------------------


class DetectionEvaluator(BaseEvaluator):
    """Computes mAP@50, mAP@50-95, P, R, F1, per-class AP using DIY metrics."""

    def __init__(self, dataset_metadata: dict, class_agnostic: bool = False):
        super().__init__(dataset_metadata)
        self.class_agnostic = class_agnostic

    def iter_samples(self) -> Iterator[tuple[Path, list[dict]]]:
        # mockup utils handles non-ASCII paths safely
        from modules.utils import load_image_as_bgr  # type: ignore
        for img_path in self.image_files:
            img = load_image_as_bgr(str(img_path))
            if img is None:
                continue
            h, w = img.shape[:2]
            label_path = self.labels_dir / f"{img_path.stem}.txt"
            gt = load_yolo_labels(label_path, w, h)
            yield img_path, gt

    def compute(
        self,
        per_image_records: list[dict],
        compute_50_95: bool = True,
    ) -> dict:
        """per_image_records: list of {image_id, image_path, predictions, ground_truths,
        inference_time_s, image_size}"""
        all_preds: list[dict] = []
        all_gts: list[dict] = []
        total_inference = 0.0
        for rec in per_image_records:
            img_id = rec["image_id"]
            for p in rec["predictions"]:
                all_preds.append({
                    "image_id": img_id,
                    "class_id": p["class_id"],
                    "bbox_xyxy": p["bbox_xyxy"],
                    "confidence": p["confidence"],
                })
            for g in rec["ground_truths"]:
                all_gts.append({
                    "image_id": img_id,
                    "class_id": g["class_id"],
                    "bbox_xyxy": g["bbox_xyxy"],
                })
            total_inference += float(rec.get("inference_time_s", 0.0))

        out_50 = eval_metrics.compute_map(
            all_preds, all_gts,
            iou_thresh=0.5,
            num_classes=self.num_classes if self.num_classes else None,
            class_agnostic=self.class_agnostic,
        )

        result = {
            "metric_mode": "class_agnostic" if self.class_agnostic else "class_aware",
            "mAP_50": out_50["mAP"],
            "precision": out_50["precision"],
            "recall": out_50["recall"],
            "f1": out_50["f1"],
            "per_class_ap": out_50["per_class_ap"],
            "num_predictions": len(all_preds),
            "num_ground_truths": len(all_gts),
            "num_samples": len(per_image_records),
            "total_inference_time_s": total_inference,
            "avg_inference_time_s": total_inference / max(len(per_image_records), 1),
            "source": "diy_compute_map",
        }

        if compute_50_95:
            result["mAP_50_95"] = eval_metrics.compute_map_at_iou_range(
                all_preds, all_gts,
                num_classes=self.num_classes if self.num_classes else None,
                class_agnostic=self.class_agnostic,
            )
        else:
            result["mAP_50_95"] = None

        return result


class YoloValEvaluator(BaseEvaluator):
    """Fast path: delegate to ultralytics model.val(data=data.yaml).

    Used only for YOLOv8 detectors when a data.yaml is available — gives metrics
    that match training-time numbers exactly.
    """

    def iter_samples(self) -> Iterator[tuple[Path, list[dict]]]:
        # Not used — ultralytics handles iteration internally.
        return iter(())

    def compute_from_ultralytics(
        self,
        ul_model: Any,
        data_yaml: str,
        imgsz: int = 640,
        conf: float = 0.001,
        iou: float = 0.6,
        device: str = "cuda",
        project: str = "runs/ul_val",
        name: str = "exp",
    ) -> dict:
        """Run model.val and convert results to our schema."""
        try:
            metrics = ul_model.val(
                data=data_yaml,
                imgsz=imgsz,
                conf=conf,
                iou=iou,
                device=device,
                project=project,
                name=name,
                exist_ok=True,
                verbose=False,
                plots=False,
                save_json=False,
            )
        except Exception as e:
            return {
                "metric_mode": "class_aware",
                "mAP_50": 0.0,
                "mAP_50_95": 0.0,
                "precision": 0.0,
                "recall": 0.0,
                "f1": 0.0,
                "per_class_ap": {},
                "source": "ultralytics_val_failed",
                "error": str(e),
            }

        try:
            box = metrics.box
            map50 = float(box.map50)
            map50_95 = float(box.map)
            mp = float(box.mp)
            mr = float(box.mr)
            per_class = {}
            try:
                ap50_arr = np.asarray(box.ap50)
                names = ul_model.names if hasattr(ul_model, "names") else {}
                for i, ap in enumerate(ap50_arr):
                    cid = i
                    per_class[int(cid)] = float(ap)
            except Exception:
                pass
        except Exception as e:
            return {
                "metric_mode": "class_aware",
                "mAP_50": 0.0,
                "mAP_50_95": 0.0,
                "precision": 0.0,
                "recall": 0.0,
                "f1": 0.0,
                "per_class_ap": {},
                "source": "ultralytics_val_parse_failed",
                "error": str(e),
            }

        f1 = 2 * mp * mr / max(mp + mr, 1e-9)
        return {
            "metric_mode": "class_aware",
            "mAP_50": map50,
            "mAP_50_95": map50_95,
            "precision": mp,
            "recall": mr,
            "f1": float(f1),
            "per_class_ap": per_class,
            "num_samples": int(getattr(metrics, "seen", 0)) if hasattr(metrics, "seen") else None,
            "source": "ultralytics_val",
        }


# ---------------------------------------------------------------------------
# Stub evaluators (filled in Phase 4)
# ---------------------------------------------------------------------------


class LineEvaluator(BaseEvaluator):
    """Unsupervised statistics on detected lines (no GT line annotations)."""

    def iter_samples(self) -> Iterator[tuple[Path, list[dict]]]:
        from modules.utils import load_image_as_bgr  # type: ignore
        for img_path in self.image_files:
            img = load_image_as_bgr(str(img_path))
            if img is None:
                continue
            yield img_path, []

    def compute(self, per_image_records: list[dict]) -> dict:
        line_counts = []
        avg_lengths = []
        total_inference = 0.0
        for rec in per_image_records:
            lines = rec.get("predictions", [])
            line_counts.append(len(lines))
            if lines:
                lengths = [float(l.get("length", 0)) for l in lines]
                avg_lengths.append(float(np.mean(lengths)))
            total_inference += float(rec.get("inference_time_s", 0.0))
        return {
            "metric_mode": "unsupervised",
            "num_lines_mean": float(np.mean(line_counts)) if line_counts else 0.0,
            "num_lines_std": float(np.std(line_counts)) if line_counts else 0.0,
            "num_lines_total": int(np.sum(line_counts)) if line_counts else 0,
            "avg_line_length_mean": float(np.mean(avg_lengths)) if avg_lengths else 0.0,
            "num_samples": len(per_image_records),
            "total_inference_time_s": total_inference,
            "avg_inference_time_s": total_inference / max(len(per_image_records), 1),
            "source": "unsupervised_stats",
        }


class OCREvaluator(BaseEvaluator):
    """If text_gt.json exists in eval set: CER + tag accuracy.
    Otherwise: detection counts and tag pattern matches."""

    def iter_samples(self) -> Iterator[tuple[Path, list[dict]]]:
        from modules.utils import load_image_as_bgr  # type: ignore
        for img_path in self.image_files:
            img = load_image_as_bgr(str(img_path))
            if img is None:
                continue
            yield img_path, []

    def compute(self, per_image_records: list[dict]) -> dict:
        text_counts = []
        tag_match_counts = []
        confidences = []
        total_inference = 0.0
        for rec in per_image_records:
            texts = rec.get("predictions", [])
            text_counts.append(len(texts))
            tag_match_counts.append(sum(1 for t in texts if t.get("tag_type")))
            for t in texts:
                conf = t.get("confidence")
                if conf is not None:
                    confidences.append(float(conf))
            total_inference += float(rec.get("inference_time_s", 0.0))
        return {
            "metric_mode": "unsupervised",
            "num_texts_mean": float(np.mean(text_counts)) if text_counts else 0.0,
            "num_texts_total": int(np.sum(text_counts)) if text_counts else 0,
            "tag_match_count_mean": float(np.mean(tag_match_counts)) if tag_match_counts else 0.0,
            "tag_match_count_total": int(np.sum(tag_match_counts)) if tag_match_counts else 0,
            "avg_text_confidence": float(np.mean(confidences)) if confidences else 0.0,
            "num_samples": len(per_image_records),
            "total_inference_time_s": total_inference,
            "avg_inference_time_s": total_inference / max(len(per_image_records), 1),
            "source": "unsupervised_stats",
        }


class TopologyEvaluator(BaseEvaluator):
    """Topology summary statistics (no GT graph annotations available)."""

    def iter_samples(self) -> Iterator[tuple[Path, list[dict]]]:
        # Topology evaluator is run on results from M4+M5+M6, not directly on images
        return iter(())

    def compute(self, per_image_records: list[dict]) -> dict:
        node_counts = []
        edge_counts = []
        isolated_counts = []
        total_inference = 0.0
        for rec in per_image_records:
            topo = rec.get("topology", {})
            node_counts.append(int(topo.get("num_nodes", 0)))
            edge_counts.append(int(topo.get("num_edges", 0)))
            isolated_counts.append(len(topo.get("isolated_nodes", [])))
            total_inference += float(rec.get("inference_time_s", 0.0))
        return {
            "metric_mode": "unsupervised",
            "num_nodes_mean": float(np.mean(node_counts)) if node_counts else 0.0,
            "num_edges_mean": float(np.mean(edge_counts)) if edge_counts else 0.0,
            "num_isolated_mean": float(np.mean(isolated_counts)) if isolated_counts else 0.0,
            "num_samples": len(per_image_records),
            "total_inference_time_s": total_inference,
            "avg_inference_time_s": total_inference / max(len(per_image_records), 1),
            "source": "unsupervised_stats",
        }


class VLMEvaluator(BaseEvaluator):
    """Top-1 classification accuracy on VLM crops (requires labeled crops)."""

    def iter_samples(self) -> Iterator[tuple[Path, list[dict]]]:
        return iter(())

    def compute(self, per_image_records: list[dict]) -> dict:
        correct = 0
        total = 0
        total_inference = 0.0
        for rec in per_image_records:
            pred = rec.get("predicted_class")
            gt = rec.get("gt_class")
            if pred is not None and gt is not None:
                total += 1
                if pred == gt:
                    correct += 1
            total_inference += float(rec.get("inference_time_s", 0.0))
        return {
            "metric_mode": "class_aware",
            "top1_accuracy": correct / max(total, 1),
            "num_correct": correct,
            "num_samples": total,
            "total_inference_time_s": total_inference,
            "avg_inference_time_s": total_inference / max(total, 1),
            "source": "vlm_classification",
        }


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def get_evaluator(module_type: str, dataset_metadata: dict, **kwargs: Any) -> BaseEvaluator:
    if module_type == "m4_detection":
        return DetectionEvaluator(dataset_metadata, **kwargs)
    if module_type == "m4_detection_yolo_val":
        return YoloValEvaluator(dataset_metadata)
    if module_type == "m5_line":
        return LineEvaluator(dataset_metadata)
    if module_type == "m6_ocr":
        return OCREvaluator(dataset_metadata)
    if module_type == "m7_topology":
        return TopologyEvaluator(dataset_metadata)
    if module_type == "m10_vlm":
        return VLMEvaluator(dataset_metadata)
    raise KeyError(f"Unknown module_type: {module_type}")
