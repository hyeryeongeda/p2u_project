"""v23 PipelineContext — m1~m6 데이터 흐름 캐리어."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class PipelineContext:
    # ── CLI / 설정 ──────────────────────────────
    args: Any = None
    out_dir: Path | None = None

    # ── m1_render 출력 ──────────────────────────
    input_path: Path | None = None              # 원본 입력 경로
    dxf_path: Path | None = None                # DXF 동반 (raster 모드 시)
    png_path: Path | None = None                # 작업용 PNG
    img: Any = None                              # RGB numpy array
    world_bbox: Any = None                       # (fx0, fy0, fx1, fy1)
    img_hw: tuple = (0, 0)                       # (H, W)

    # ── m2_detect 출력 ──────────────────────────
    preds: list = field(default_factory=list)
    detector_fused: list = field(default_factory=list)

    # ── m3_connection 출력 ──────────────────────
    edges: list = field(default_factory=list)
    connection_mode: str = ""                    # "dxf_bfs" / "skeleton"

    # ── m4_text 출력 ────────────────────────────
    tags: list = field(default_factory=list)

    # ── m5_viz 출력 ─────────────────────────────
    overlay_path: Path | None = None

    # ── m6_export 출력 ──────────────────────────
    graph: dict = field(default_factory=dict)
    graph_path: Path | None = None

    # ── 진단 로그 ───────────────────────────────
    log: dict = field(default_factory=dict)
