"""Metric logger — append CSV/JSON rows during training for live monitoring.

The GUI Train tab tails the CSV via the existing job manager (subprocess
stdout). This callback writes to disk so the data persists after the
process exits, which the report generator can later read.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


class MetricLogger:
    """Per-epoch metric writer.

    Writes to ``<save_dir>/metrics.csv`` and ``<save_dir>/metrics.jsonl``.
    Schema is dynamic: keys discovered on first call become column headers.
    Subsequent rows with new keys cause a header rewrite (rare).

    Usage:
        log = MetricLogger("runs/exp1")
        log.log_epoch(0, {"train/loss": 1.2, "val/mAP50": 0.4})
        log.log_epoch(1, {"train/loss": 0.9, "val/mAP50": 0.5})
        log.close()
    """

    def __init__(self, save_dir: str | Path) -> None:
        self.save_dir = Path(save_dir)
        self.save_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = self.save_dir / "metrics.csv"
        self.jsonl_path = self.save_dir / "metrics.jsonl"
        self._columns: list[str] = []
        self._rows: list[dict] = []

    def log_epoch(self, epoch: int, metrics: dict[str, Any]) -> None:
        row = {"epoch": int(epoch)}
        for k, v in metrics.items():
            try:
                row[k] = float(v)
            except (TypeError, ValueError):
                row[k] = str(v)

        # JSONL append (always works)
        with open(self.jsonl_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

        # CSV — discover columns on first row, append subsequently
        new_keys = [k for k in row.keys() if k not in self._columns]
        if new_keys:
            self._columns.extend(new_keys)
            self._rows.append(row)
            # Rewrite full CSV with the expanded header
            with open(self.csv_path, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=self._columns)
                w.writeheader()
                for r in self._rows:
                    w.writerow({c: r.get(c, "") for c in self._columns})
        else:
            self._rows.append(row)
            with open(self.csv_path, "a", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=self._columns)
                w.writerow({c: row.get(c, "") for c in self._columns})

    def close(self) -> None:
        """No-op for now (no buffered writes), kept for API symmetry."""
        pass

    def get_history(self) -> list[dict]:
        return list(self._rows)
