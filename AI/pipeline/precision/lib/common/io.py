"""JSON I/O helpers + 단순 로그."""
from __future__ import annotations

import json
import time
from pathlib import Path


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_json(path: Path, data: dict, indent: int = 2) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=indent, ensure_ascii=False), encoding="utf-8")
    return p


class StageTimer:
    """with StageTimer('stage_name') as t: ... 형태."""
    def __init__(self, name: str):
        self.name = name
        self.t0 = 0.0
        self.elapsed = 0.0

    def __enter__(self):
        self.t0 = time.time()
        print(f"\n── [{self.name}] 시작 ──")
        return self

    def __exit__(self, *a):
        self.elapsed = time.time() - self.t0
        print(f"── [{self.name}] 완료 ({self.elapsed:.1f}s) ──")
