"""Training report generator — markdown only.

Reads ``results.csv`` (ultralytics output) or ``metrics.csv`` (custom
trainers via MetricLogger) and produces a markdown report with:

  1. Summary table
  2. Training curve description (text — image links to actual PNGs)
  3. Final eval metrics
  4. Per-class AP if available
  5. Failure cases (image links if val_batch*_pred exist)
  6. Comparison vs baseline (if ``baseline_metrics`` provided)
  7. Recommendations (heuristic rules)

No HTML / no plotly — keep it scan-able and git-friendly.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any


class TrainingReportGenerator:
    """Build a markdown report from a finished training run directory."""

    def __init__(self, run_dir: str | Path) -> None:
        self.run_dir = Path(run_dir).resolve()
        if not self.run_dir.exists():
            raise FileNotFoundError(f"run_dir not found: {self.run_dir}")

    def write(
        self,
        train_result: dict | None = None,
        baseline_metrics: dict | None = None,
        output_path: str | Path | None = None,
    ) -> Path:
        output_path = Path(output_path or self.run_dir / "report.md")
        sections = [
            self._section_header(train_result),
            self._section_summary(train_result),
            self._section_training_curves(),
            self._section_eval(train_result),
            self._section_per_class_ap(train_result),
            self._section_failure_cases(),
            self._section_comparison(train_result, baseline_metrics),
            self._section_recommendations(train_result),
        ]
        text = "\n\n".join(s for s in sections if s)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        return output_path

    # -- sections ------------------------------------------------------------

    def _section_header(self, tr: dict | None) -> str:
        name = (tr or {}).get("experiment_name", self.run_dir.name)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        return f"# Training report — {name}\n\n_Generated: {ts}_"

    def _section_summary(self, tr: dict | None) -> str:
        if tr is None:
            return ""
        rows = [
            ("trainer", tr.get("trainer_name", "?")),
            ("status", tr.get("status", "?")),
            ("elapsed", f"{tr.get('elapsed_s', 0):.1f}s"),
            ("best_weights", tr.get("best_weights") or "—"),
            ("checkpoint_dir", tr.get("checkpoint_dir") or str(self.run_dir)),
        ]
        lines = ["## Summary", "", "| field | value |", "|---|---|"]
        for k, v in rows:
            lines.append(f"| {k} | `{v}` |")
        return "\n".join(lines)

    def _section_training_curves(self) -> str:
        """Read results.csv (ultralytics) or metrics.csv (custom)."""
        candidates = ["results.csv", "metrics.csv"]
        history: list[dict] = []
        source = ""
        for c in candidates:
            p = self.run_dir / c
            if p.exists():
                try:
                    with open(p, encoding="utf-8") as f:
                        reader = csv.DictReader(f)
                        history = list(reader)
                    source = c
                    break
                except Exception:
                    pass

        if not history:
            return "## Training curves\n\n_No metric history found._"

        # Surface only key columns we recognize
        keys_of_interest = [
            "epoch",
            "metrics/mAP50(B)", "metrics/mAP50-95(B)",
            "metrics/precision(B)", "metrics/recall(B)",
            "train/box_loss", "val/box_loss",
            "val/mAP50",
        ]
        present = [k for k in keys_of_interest if any(k in row for row in history)]

        lines = [f"## Training curves\n\n_Source: `{source}`, {len(history)} epochs_", ""]
        if present:
            header = "| " + " | ".join(present) + " |"
            sep = "|" + "|".join(["---"] * len(present)) + "|"
            lines.append(header)
            lines.append(sep)
            # Show first, mid, last
            n = len(history)
            indices = sorted({0, n // 2, n - 1})
            for i in indices:
                row = history[i]
                cells = []
                for k in present:
                    v = row.get(k, "")
                    try:
                        v = f"{float(v):.4f}"
                    except (ValueError, TypeError):
                        pass
                    cells.append(str(v))
                lines.append("| " + " | ".join(cells) + " |")

        # Plot links if available
        plot_files = []
        for ext in ("png", "jpg"):
            plot_files.extend(self.run_dir.glob(f"*.{ext}"))
        if plot_files:
            lines.append("\n### Plots")
            for p in sorted(plot_files):
                rel = p.relative_to(self.run_dir).as_posix()
                lines.append(f"- ![{p.stem}]({rel})")
        return "\n".join(lines)

    def _section_eval(self, tr: dict | None) -> str:
        if not tr or not tr.get("eval_metrics"):
            return ""
        m = tr["eval_metrics"]
        lines = ["## Evaluation metrics", "", "| metric | value |", "|---|---|"]
        for k, v in m.items():
            try:
                vs = f"{float(v):.4f}"
            except (ValueError, TypeError):
                vs = str(v)
            lines.append(f"| {k} | {vs} |")
        return "\n".join(lines)

    def _section_per_class_ap(self, tr: dict | None) -> str:
        # Per-class AP isn't surfaced by default; ultralytics writes a separate
        # results.json that we could parse if present.
        results_json = self.run_dir / "results.json"
        if not results_json.exists():
            return ""
        try:
            data = json.loads(results_json.read_text(encoding="utf-8"))
        except Exception:
            return ""
        per_class = data.get("per_class") or data.get("class_metrics")
        if not per_class:
            return ""
        lines = ["## Per-class AP", "", "| class | AP |", "|---|---|"]
        for cls, ap in (per_class.items() if isinstance(per_class, dict) else per_class):
            lines.append(f"| {cls} | {ap} |")
        return "\n".join(lines)

    def _section_failure_cases(self) -> str:
        # ultralytics dumps val_batch*_pred.jpg / val_batch*_labels.jpg
        pred_files = sorted(self.run_dir.glob("val_batch*_pred.jpg"))
        if not pred_files:
            return ""
        lines = ["## Validation samples", ""]
        for p in pred_files[:6]:
            rel = p.relative_to(self.run_dir).as_posix()
            lines.append(f"- ![{p.stem}]({rel})")
        return "\n".join(lines)

    def _section_comparison(self, tr: dict | None, baseline: dict | None) -> str:
        if not tr or not baseline or not tr.get("eval_metrics"):
            return ""
        cur = tr["eval_metrics"]
        common = sorted(set(cur.keys()) & set(baseline.keys()))
        if not common:
            return ""
        lines = ["## Comparison vs baseline", "",
                 "| metric | baseline | trained | delta |", "|---|---|---|---|"]
        for k in common:
            try:
                b = float(baseline[k])
                c = float(cur[k])
                delta = c - b
                lines.append(f"| {k} | {b:.4f} | {c:.4f} | {delta:+.4f} |")
            except (ValueError, TypeError):
                lines.append(f"| {k} | {baseline[k]} | {cur[k]} | — |")
        return "\n".join(lines)

    def _section_recommendations(self, tr: dict | None) -> str:
        if not tr:
            return ""
        rules: list[str] = []
        m = tr.get("eval_metrics", {})
        elapsed = float(tr.get("elapsed_s", 0))

        try:
            mAP50 = float(m.get("mAP_50", 0))
            if mAP50 < 0.3:
                rules.append("- **mAP@50 < 0.3** — consider larger model, more epochs, or data quality check.")
            elif mAP50 < 0.7:
                rules.append("- **mAP@50 < 0.7** — try increasing epochs or imgsz.")

            mAP95 = float(m.get("mAP_50_95", 0))
            if mAP95 < 0.4 and mAP50 > 0.7:
                rules.append("- High mAP@50 but low mAP@50-95 — localization quality issue, try imgsz=1280.")

            if elapsed > 3600:
                rules.append("- Training took >1h — consider reducing epochs or using smaller model for iteration.")
        except (ValueError, TypeError):
            pass

        if tr.get("status") != "success":
            rules.append(f"- Status was `{tr.get('status')}` — check error/skipped_reason in result.")

        if not rules:
            rules.append("- Looks healthy. Run grid eval next: `python ../experiments/run.py grid --config configs/grid/m4_symbol.yaml`")

        lines = ["## Recommendations", ""] + rules
        return "\n".join(lines)
