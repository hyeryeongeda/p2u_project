"""TrOCR fine-tuning trainer.

Uses HuggingFace ``VisionEncoderDecoderModel`` (TrOCR base) for OCR
fine-tuning on synthetic P&ID tag data. The synthetic data is generated
on demand by ``data_pipeline.synthetic_ocr.SyntheticOCRGenerator``.

Why TrOCR instead of fine-tuning EasyOCR:
  - EasyOCR's training pipeline is undocumented and hard to extend.
  - TrOCR is built on the standard transformers Trainer API.
  - The trained TrOCR model can later be added to experiments/registry/
    as a new OCR engine alongside EasyOCR (next round work).

Dependencies:
  - transformers (already in venv)
  - torch (already in venv)

Optional:
  - datasets (HF) — falls back to a tiny custom Dataset class if missing
"""
from __future__ import annotations

import _bootstrap  # noqa: F401

import json
from pathlib import Path
from typing import Any

from trainers.base import BaseTrainer, NotInstalledError, DataNotFoundError

TRAINING_ROOT = Path(__file__).resolve().parents[1]
RUNS_ROOT = TRAINING_ROOT / "runs"


class TrOCRTrainer(BaseTrainer):
    """Fine-tune TrOCR on (image, text) pairs.

    Config schema:
      experiment:
        name: m6_trocr_pid_v1
        module_type: m6_ocr
      model:
        name: trocr
        base_model: microsoft/trocr-base-printed
      dataset:
        synthetic:
          enabled: true
          count: 5000
          patterns: [valve, flow_indicator, ...]
          output_dir: runs/<exp>/synthetic_ocr
        real:
          enabled: false
          path: data/ocr_real
      training:
        epochs: 5
        batch_size: 8
        learning_rate: 5e-5
      device: cuda
      seed: 42
    """

    name = "trocr"
    install_hint = (
        "transformers not installed (or torch missing). "
        "Install: pip install transformers torch"
    )

    def __init__(self) -> None:
        super().__init__()
        self.processor: Any = None
        self.model: Any = None
        self.train_dataset: Any = None
        self.eval_dataset: Any = None

    def is_available(self) -> bool:
        try:
            import transformers  # noqa
            import torch  # noqa
            return True
        except ImportError:
            return False

    # -- lifecycle -----------------------------------------------------------

    def setup(self, config: dict) -> None:
        try:
            from transformers import TrOCRProcessor, VisionEncoderDecoderModel
            import torch  # noqa
        except ImportError as e:
            raise NotInstalledError(self.install_hint) from e

        self.config = config
        model_cfg = config.get("model", {})
        base_model = model_cfg.get("base_model", "microsoft/trocr-base-printed")

        # Heavy load — done in setup so dry-run skips it
        self.processor = TrOCRProcessor.from_pretrained(base_model)
        self.model = VisionEncoderDecoderModel.from_pretrained(base_model)

        # Match seq2seq config
        self.model.config.decoder_start_token_id = self.processor.tokenizer.cls_token_id
        self.model.config.pad_token_id = self.processor.tokenizer.pad_token_id
        self.model.config.vocab_size = self.model.config.decoder.vocab_size

        # Compute output paths
        exp_name = config.get("experiment", {}).get("name", "trocr_run")
        self.checkpoint_dir = RUNS_ROOT / exp_name

        # Generate synthetic data if requested
        ds_cfg = config.get("dataset", {})
        synth_cfg = ds_cfg.get("synthetic", {})
        if synth_cfg.get("enabled", False):
            from data_pipeline.synthetic_ocr import (
                SyntheticOCRGenerator, SyntheticOCRConfig,
            )
            synth_dir = self.checkpoint_dir / "synthetic_ocr"
            if not (synth_dir / "labels.jsonl").exists():
                gen = SyntheticOCRGenerator(SyntheticOCRConfig(
                    count=int(synth_cfg.get("count", 5000)),
                    patterns=list(synth_cfg.get("patterns", ["valve", "flow_indicator"])),
                    seed=int(config.get("seed", 42)),
                ))
                synth_dir.mkdir(parents=True, exist_ok=True)
                gen.generate(output_dir=synth_dir)
            self._build_datasets(synth_dir)
        elif ds_cfg.get("real", {}).get("enabled", False):
            real_path = TRAINING_ROOT / ds_cfg["real"]["path"]
            if not (real_path / "labels.jsonl").exists():
                raise DataNotFoundError(
                    f"Real OCR dataset not found at {real_path}/labels.jsonl. "
                    f"Provide a labels.jsonl with rows {{'file': ..., 'text': ...}}."
                )
            self._build_datasets(real_path)
        else:
            raise DataNotFoundError(
                "TrOCR config must enable either dataset.synthetic or dataset.real"
            )

    def _build_datasets(self, root: Path) -> None:
        """Build a torch Dataset from a labels.jsonl + images/ directory."""
        from torch.utils.data import Dataset

        processor = self.processor
        rows = []
        with open(root / "labels.jsonl", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))

        # 90/10 split
        n = len(rows)
        split_idx = int(n * 0.9)
        train_rows = rows[:split_idx]
        val_rows = rows[split_idx:]

        class _OCRDataset(Dataset):
            def __init__(self, rows_, root_, proc):
                self.rows = rows_
                self.root = root_
                self.proc = proc

            def __len__(self):
                return len(self.rows)

            def __getitem__(self, idx):
                from PIL import Image
                row = self.rows[idx]
                img = Image.open(self.root / "images" / row["file"]).convert("RGB")
                text = row["text"]
                pixel_values = self.proc(img, return_tensors="pt").pixel_values.squeeze(0)
                labels = self.proc.tokenizer(
                    text, padding="max_length", max_length=16, truncation=True,
                ).input_ids
                # Mask padding for loss
                labels = [-100 if token == self.proc.tokenizer.pad_token_id else token for token in labels]
                return {"pixel_values": pixel_values, "labels": labels}

        self.train_dataset = _OCRDataset(train_rows, root, processor)
        self.eval_dataset = _OCRDataset(val_rows, root, processor)

    def train(self) -> dict:
        try:
            from transformers import Seq2SeqTrainer, Seq2SeqTrainingArguments, default_data_collator
        except ImportError as e:
            raise NotInstalledError(self.install_hint) from e

        tc = self.config.get("training", {})
        out_dir = self.checkpoint_dir
        out_dir.mkdir(parents=True, exist_ok=True)

        args = Seq2SeqTrainingArguments(
            output_dir=str(out_dir),
            num_train_epochs=int(tc.get("epochs", 5)),
            per_device_train_batch_size=int(tc.get("batch_size", 8)),
            per_device_eval_batch_size=int(tc.get("batch_size", 8)),
            learning_rate=float(tc.get("learning_rate", 5e-5)),
            warmup_ratio=float(tc.get("warmup_ratio", 0.1)),
            logging_steps=20,
            save_strategy="epoch",
            eval_strategy="epoch",
            save_total_limit=2,
            load_best_model_at_end=True,
            metric_for_best_model="eval_loss",
            greater_is_better=False,
            seed=int(self.config.get("seed", 42)),
            report_to=[],  # disable wandb/tensorboard auto-discovery
        )

        trainer = Seq2SeqTrainer(
            model=self.model,
            args=args,
            train_dataset=self.train_dataset,
            eval_dataset=self.eval_dataset,
            data_collator=default_data_collator,
        )
        try:
            trainer.train()
        except RuntimeError as e:
            if "out of memory" in str(e).lower():
                raise RuntimeError(
                    f"CUDA OOM during TrOCR training. Reduce batch_size from {tc.get('batch_size', 8)}. "
                    f"Original: {e}"
                ) from e
            raise

        # Save the best model
        best_dir = out_dir / "best_model"
        trainer.save_model(str(best_dir))
        self.processor.save_pretrained(str(best_dir))

        return {
            "best_weights": str(best_dir),
            "last_weights": str(out_dir),
            "train_metrics": {
                "final_train_loss": float(trainer.state.log_history[-1].get("loss", 0))
                if trainer.state.log_history else 0.0,
            },
            "extras": {"hf_state": str(out_dir)},
        }

    def evaluate(self, weights: str) -> dict:
        try:
            from transformers import VisionEncoderDecoderModel, TrOCRProcessor
            import torch
        except ImportError as e:
            raise NotInstalledError(self.install_hint) from e

        if self.eval_dataset is None or len(self.eval_dataset) == 0:
            return {}

        model = VisionEncoderDecoderModel.from_pretrained(weights)
        processor = TrOCRProcessor.from_pretrained(weights)
        device = self.config.get("device", "cuda")
        model.to(device)
        model.eval()

        correct = 0
        total = 0
        with torch.no_grad():
            for i in range(min(len(self.eval_dataset), 100)):
                row = self.eval_dataset.rows[i]
                from PIL import Image
                img = Image.open(self.eval_dataset.root / "images" / row["file"]).convert("RGB")
                pixel_values = processor(img, return_tensors="pt").pixel_values.to(device)
                generated_ids = model.generate(pixel_values)
                pred = processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
                if pred.strip() == row["text"].strip():
                    correct += 1
                total += 1
        return {
            "accuracy": correct / max(1, total),
            "samples": total,
        }

    def export(self, weights: str, format: str = "onnx") -> str | None:
        # Out of scope for the first round
        return None
