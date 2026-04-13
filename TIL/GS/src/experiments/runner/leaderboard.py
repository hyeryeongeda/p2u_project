"""Leaderboard CSV write/read/sort utilities.

The leaderboard schema is union-typed: columns that don't apply to a given
module type are left blank. Each grid run produces one leaderboard.csv per
experiment_name (not a global one).
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from runner.io_utils import load_json

LEADERBOARD_COLUMNS = [
    "rank",
    "exp_id",
    "module_type",
    "model",
    "display",
    "weights",
    "metric_mode",
    "mAP_50",
    "mAP_50_95",
    "precision",
    "recall",
    "f1",
    "num_lines_mean",
    "num_texts_mean",
    "num_nodes_mean",
    "num_edges_mean",
    "top1_accuracy",
    "avg_inference_time_ms",
    "num_samples",
    "status",
    "error",
    "params_json",
]


def _row_from_result(result: dict, rank: int = 0) -> dict:
    metrics = result.get("metrics") or {}
    model = result.get("model") or {}
    avg_time_s = metrics.get("avg_inference_time_s")
    avg_time_ms = float(avg_time_s) * 1000.0 if isinstance(avg_time_s, (int, float)) else None

    return {
        "rank": rank,
        "exp_id": result.get("run_id", ""),
        "module_type": result.get("module_type", ""),
        "model": model.get("name", ""),
        "display": model.get("display", model.get("name", "")),
        "weights": model.get("weights", ""),
        "metric_mode": metrics.get("metric_mode", ""),
        "mAP_50": _fmt(metrics.get("mAP_50")),
        "mAP_50_95": _fmt(metrics.get("mAP_50_95")),
        "precision": _fmt(metrics.get("precision")),
        "recall": _fmt(metrics.get("recall")),
        "f1": _fmt(metrics.get("f1")),
        "num_lines_mean": _fmt(metrics.get("num_lines_mean")),
        "num_texts_mean": _fmt(metrics.get("num_texts_mean")),
        "num_nodes_mean": _fmt(metrics.get("num_nodes_mean")),
        "num_edges_mean": _fmt(metrics.get("num_edges_mean")),
        "top1_accuracy": _fmt(metrics.get("top1_accuracy")),
        "avg_inference_time_ms": _fmt(avg_time_ms),
        "num_samples": metrics.get("num_samples", ""),
        "status": result.get("status", ""),
        "error": (result.get("error") or "")[:200],
        "params_json": json.dumps(result.get("params") or {}, ensure_ascii=False),
    }


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.6f}"
    return str(v)


def write_leaderboard(path: Path, rows: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=LEADERBOARD_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def read_leaderboard(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader)


def regenerate_leaderboard(
    experiment_root: Path,
    sort_key: str = "mAP_50",
    descending: bool = True,
) -> Path:
    """Walk experiment_root for per-run metrics.json files and rebuild leaderboard."""
    experiment_root = Path(experiment_root)
    rows: list[dict] = []
    for metrics_path in experiment_root.glob("*/metrics.json"):
        try:
            data = load_json(metrics_path)
        except Exception:
            continue
        if "run_id" not in data:
            continue
        rows.append(_row_from_result(data))

    def _sort_key(r: dict) -> float:
        v = r.get(sort_key, "")
        try:
            return -float(v) if descending else float(v)
        except (TypeError, ValueError):
            return 1e18 if descending else -1e18

    rows.sort(key=_sort_key)
    for i, r in enumerate(rows, 1):
        r["rank"] = i

    out_path = experiment_root / "leaderboard.csv"
    write_leaderboard(out_path, rows)
    return out_path
