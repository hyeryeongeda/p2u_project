"""SingleRun — execute one model × one parameter set on one eval dataset."""
from __future__ import annotations

import time
import traceback
from dataclasses import asdict
from pathlib import Path
from typing import Any

import experiments._bootstrap  # noqa: F401

from registry.base import (
    BaseDetector,
    BaseLineDetector,
    BaseOCR,
    BaseTopology,
    DetectionResult,
    LineResult,
    NotInstalledError,
    OCRResult,
    TopologyResult,
)
from runner.evaluator import (
    BaseEvaluator,
    DetectionEvaluator,
    LineEvaluator,
    OCREvaluator,
    TopologyEvaluator,
    YoloValEvaluator,
    load_eval_metadata,
    load_yolo_labels,
)
from runner.io_utils import ensure_dir, now_iso, safe_path, save_json, save_yaml


class SingleRun:
    """Run one model × one param set against one eval dataset.

    The runner picks the right evaluator based on module_type and the right
    registry getter. For YOLOv8 + m4_detection, it takes a fast path through
    ultralytics model.val() instead of iterating images one by one.
    """

    def __init__(
        self,
        run_id: str,
        module_type: str,
        model_config: dict,
        params: dict,
        eval_dataset_metadata: dict,
        output_root: Path,
        device: str = "cuda",
    ):
        self.run_id = run_id
        self.module_type = module_type
        self.model_config = dict(model_config)
        self.params = dict(params)
        self.eval_dataset_metadata = eval_dataset_metadata
        self.output_root = Path(output_root)
        self.device = device

    def execute(self) -> dict:
        started_at = now_iso()
        run_dir = ensure_dir(self.output_root / self.run_id)

        result: dict = {
            "run_id": self.run_id,
            "module_type": self.module_type,
            "model": self.model_config,
            "params": self.params,
            "started_at": started_at,
            "status": "pending",
            "error": None,
            "metrics": {},
        }

        try:
            if self.module_type == "m4_detection":
                metrics = self._run_detection()
            elif self.module_type == "m5_line":
                metrics = self._run_line()
            elif self.module_type == "m6_ocr":
                metrics = self._run_ocr()
            elif self.module_type == "m7_topology":
                metrics = self._run_topology()
            else:
                raise ValueError(f"Unsupported module_type: {self.module_type}")
            result["metrics"] = metrics
            result["status"] = "success"
        except NotInstalledError as e:
            result["status"] = "skipped"
            result["error"] = str(e)
        except Exception as e:
            result["status"] = "failed"
            result["error"] = f"{type(e).__name__}: {e}"
            result["traceback"] = traceback.format_exc()

        result["finished_at"] = now_iso()
        self._save_artifacts(run_dir, result)
        return result

    # ------------------------------------------------------------------
    # Module-specific runners
    # ------------------------------------------------------------------

    def _run_detection(self) -> dict:
        from registry.m4_detectors import get_detector

        model_name = self.model_config["name"]
        detector: BaseDetector = get_detector(model_name)
        load_kwargs = {k: v for k, v in self.model_config.items()
                       if k not in ("name", "display", "weights")}

        device = self._resolve_device()
        try:
            detector.load(
                weights=self.model_config.get("weights"),
                device=device,
                **load_kwargs,
            )
        except RuntimeError as e:
            # CUDA OOM at load time → fall back to CPU
            if "out of memory" in str(e).lower() or "cuda" in str(e).lower():
                device = "cpu"
                detector.load(
                    weights=self.model_config.get("weights"),
                    device=device,
                    **load_kwargs,
                )
            else:
                raise

        # Fast path: YOLOv8 + ultralytics model.val()
        use_yolo_val = (
            model_name in ("yolov8", "yolov8n")
            and self.eval_dataset_metadata.get("_data_yaml")
            and not self.params.get("force_diy_eval", False)
            and self.eval_dataset_metadata.get("use_full_val", True)
        )
        if use_yolo_val:
            yolo_eval = YoloValEvaluator(self.eval_dataset_metadata)
            yolo_metrics = yolo_eval.compute_from_ultralytics(
                ul_model=detector.model,
                data_yaml=self.eval_dataset_metadata["_data_yaml"],
                imgsz=int(self.params.get("imgsz", 640)),
                conf=float(self.params.get("conf_threshold", 0.001)),
                iou=float(self.params.get("nms_iou", 0.6)),
                device=device,
                project=safe_path(self.output_root / "ul_val"),
                name=self.run_id,
            )
            return yolo_metrics

        # DIY path: per-image inference + DIY mAP
        is_class_agnostic = model_name in ("grounding_dino",)
        evaluator = DetectionEvaluator(
            self.eval_dataset_metadata, class_agnostic=is_class_agnostic
        )

        per_image: list[dict] = []
        for idx, (img_path, gt) in enumerate(evaluator.iter_samples()):
            try:
                t0 = time.perf_counter()
                pred: DetectionResult = detector.predict(
                    image_path=str(img_path),
                    conf_threshold=float(self.params.get("conf_threshold", 0.25)),
                    nms_iou=float(self.params.get("nms_iou", 0.5)),
                    imgsz=int(self.params.get("imgsz", 640)),
                )
                elapsed = time.perf_counter() - t0
            except RuntimeError as e:
                if "out of memory" in str(e).lower():
                    # Skip this image, log and continue
                    per_image.append({
                        "image_id": idx,
                        "image_path": str(img_path),
                        "predictions": [],
                        "ground_truths": gt,
                        "inference_time_s": 0.0,
                        "image_size": (0, 0),
                        "error": "cuda_oom",
                    })
                    continue
                raise

            per_image.append({
                "image_id": idx,
                "image_path": str(img_path),
                "predictions": pred.boxes,
                "ground_truths": gt,
                "inference_time_s": pred.meta.inference_time_s or elapsed,
                "image_size": pred.image_size,
            })

        metrics = evaluator.compute(per_image, compute_50_95=False)
        return metrics

    def _run_line(self) -> dict:
        from registry.m5_pipe_detectors import get_line_detector

        line_det: BaseLineDetector = get_line_detector(self.model_config["name"])
        load_kwargs = {k: v for k, v in self.model_config.items()
                       if k not in ("name", "display", "weights")}
        line_det.load(**load_kwargs)

        evaluator = LineEvaluator(self.eval_dataset_metadata)
        per_image: list[dict] = []
        for idx, (img_path, _) in enumerate(evaluator.iter_samples()):
            t0 = time.perf_counter()
            pred: LineResult = line_det.predict(
                image_path=str(img_path),
                symbols=[],
                **self.params,
            )
            elapsed = time.perf_counter() - t0
            per_image.append({
                "image_id": idx,
                "image_path": str(img_path),
                "predictions": pred.lines,
                "inference_time_s": pred.meta.inference_time_s or elapsed,
            })

        return evaluator.compute(per_image)

    def _run_ocr(self) -> dict:
        from registry.m6_ocr_engines import get_ocr_engine

        ocr: BaseOCR = get_ocr_engine(self.model_config["name"])
        load_kwargs = {k: v for k, v in self.model_config.items()
                       if k not in ("name", "display", "weights")}
        ocr.load(**load_kwargs)

        evaluator = OCREvaluator(self.eval_dataset_metadata)
        per_image: list[dict] = []
        for idx, (img_path, _) in enumerate(evaluator.iter_samples()):
            t0 = time.perf_counter()
            pred: OCRResult = ocr.predict(
                image_path=str(img_path),
                **self.params,
            )
            elapsed = time.perf_counter() - t0
            per_image.append({
                "image_id": idx,
                "image_path": str(img_path),
                "predictions": pred.texts,
                "inference_time_s": pred.meta.inference_time_s or elapsed,
            })

        return evaluator.compute(per_image)

    def _run_topology(self) -> dict:
        # Topology requires upstream M4+M5+M6 outputs. For grid search, we use
        # a fixed upstream pipeline (YOLOv8n + Hough + EasyOCR) and only vary
        # topology params. This is a Phase 4 nicety; Phase 1 stub returns empty.
        from registry.m7_topology import get_topology_engine
        from registry.m4_detectors import get_detector
        from registry.m5_pipe_detectors import get_line_detector
        from registry.m6_ocr_engines import get_ocr_engine

        topology: BaseTopology = get_topology_engine(self.model_config["name"])
        load_kwargs = {k: v for k, v in self.model_config.items()
                       if k not in ("name", "display", "weights")}

        # Use baseline upstream models
        device = self._resolve_device()
        det = get_detector("yolov8")
        det.load(weights=self.params.get("upstream_weights", "../mockup/yolov8n.pt"), device=device)
        line = get_line_detector("hough")
        line.load()
        ocr = get_ocr_engine("easyocr")
        ocr.load(use_gpu=(device != "cpu"))

        evaluator = TopologyEvaluator(self.eval_dataset_metadata)
        per_image: list[dict] = []
        for idx, img_path in enumerate(self.eval_dataset_metadata["_image_files"]):
            try:
                t0 = time.perf_counter()
                d = det.predict(str(img_path), conf_threshold=0.25)
                # Convert detector boxes back to mockup symbol format for line detector
                symbols = [
                    {
                        "id": f"SYM_{i:03d}",
                        "bbox": {
                            "x": int(b["bbox_xyxy"][0]),
                            "y": int(b["bbox_xyxy"][1]),
                            "width": int(b["bbox_xyxy"][2] - b["bbox_xyxy"][0]),
                            "height": int(b["bbox_xyxy"][3] - b["bbox_xyxy"][1]),
                        },
                        "center": {
                            "x": int((b["bbox_xyxy"][0] + b["bbox_xyxy"][2]) / 2),
                            "y": int((b["bbox_xyxy"][1] + b["bbox_xyxy"][3]) / 2),
                        },
                        "class": b["class_name"],
                        "class_id": b["class_id"],
                        "confidence": b["confidence"],
                    }
                    for i, b in enumerate(d.boxes, 1)
                ]
                ln = line.predict(str(img_path), symbols=symbols)
                pipes = ln.lines
                ot = ocr.predict(str(img_path))
                texts = ot.texts
                t: TopologyResult = topology.build(
                    symbols=symbols, pipes=pipes, texts=texts, **self.params, **load_kwargs
                )
                elapsed = time.perf_counter() - t0
            except Exception:
                continue
            per_image.append({
                "image_id": idx,
                "image_path": str(img_path),
                "topology": {
                    "num_nodes": t.num_nodes,
                    "num_edges": t.num_edges,
                    "isolated_nodes": t.isolated_nodes,
                },
                "inference_time_s": elapsed,
            })

        return evaluator.compute(per_image)

    # ------------------------------------------------------------------

    def _resolve_device(self) -> str:
        if self.device == "cpu":
            return "cpu"
        try:
            import torch
            if torch.cuda.is_available():
                return "cuda"
        except ImportError:
            pass
        return "cpu"

    def _save_artifacts(self, run_dir: Path, result: dict) -> None:
        save_json(run_dir / "metrics.json", result)
        save_yaml(run_dir / "config.yaml", {
            "run_id": self.run_id,
            "module_type": self.module_type,
            "model": self.model_config,
            "params": self.params,
            "eval_dataset": str(self.eval_dataset_metadata.get("_data_dir", "")),
            "device": self.device,
        })
