"""I/O helpers — YAML, JSON, path resolution, ${var} interpolation."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

_INTERP_RE = re.compile(r"\$\{([^}]+)\}")


def load_yaml(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_yaml(path: str | Path, data: dict) -> None:
    ensure_dir(Path(path).parent)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)


def load_json(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str | Path, data: Any) -> None:
    ensure_dir(Path(path).parent)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, default=_json_default)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "tolist"):
        return obj.tolist()
    if hasattr(obj, "__float__"):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def experiment_id(index: int, repeat: int | None = None) -> str:
    base = f"exp_{index:04d}"
    if repeat is not None:
        return f"{base}_r{repeat}"
    return base


_SAFE_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_id_segment(s: str, max_len: int = 32) -> str:
    """Squash arbitrary text into a filesystem-safe id segment."""
    s = _SAFE_CHARS_RE.sub("_", str(s)).strip("_")
    return s[:max_len] if s else "unnamed"


def combo_hash(combo: dict) -> str:
    """Deterministic short hash of a combination dict.

    The hash depends on the full model_config AND param values, so two
    different parameter sets yield different ids, but re-running the same
    combo is idempotent (overwrites its own prior result rather than
    colliding with another run).
    """
    payload = json.dumps(combo, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.md5(payload.encode("utf-8")).hexdigest()[:8]


def combo_run_id(combo: dict, repeat: int | None = None) -> str:
    """Stable, human-readable run id: ``exp_<model_display>_<hash>``."""
    model = combo.get("model") or {}
    display = model.get("display") or model.get("name") or "model"
    segment = sanitize_id_segment(display, max_len=28)
    h = combo_hash(combo)
    base = f"exp_{segment}_{h}"
    if repeat is not None:
        return f"{base}_r{repeat}"
    return base


def safe_path(p: str | Path) -> str:
    """Return absolute path string with forward slashes (Windows-friendly for ultralytics)."""
    return str(Path(p).resolve()).replace("\\", "/")


def interpolate(value: Any, variables: dict) -> Any:
    """Recursively expand ${a.b.c} references in strings against variables dict."""
    if isinstance(value, str):
        def _sub(m: re.Match) -> str:
            key = m.group(1)
            cur: Any = variables
            for part in key.split("."):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    return m.group(0)
            return str(cur)
        return _INTERP_RE.sub(_sub, value)
    if isinstance(value, dict):
        return {k: interpolate(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [interpolate(v, variables) for v in value]
    return value


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
