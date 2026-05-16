"""PipelineContext — m1~m11 모듈 간 데이터 흐름 캐리어.

각 m_X 모듈은 ctx 를 받아서 자신의 출력 필드를 갱신. orchestrator 가 ctx 하나
만들어 m1 → m11 순차 전달.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class PipelineContext:
    # ── CLI / 설정 ──────────────────────────────
    args: Any = None                              # argparse Namespace
    out_dir: Path | None = None                   # 출력 디렉토리

    # ── m1_render 출력 ──────────────────────────
    doc: Any = None                                # ezdxf Document
    png_path: Path | None = None
    info: Any = None                               # FullRenderInfo
    W: int = 0
    H: int = 0

    # ── m2_yolo 출력 ────────────────────────────
    syms: list = field(default_factory=list)
    sym_bboxes: list = field(default_factory=list)
    sym_classes: list = field(default_factory=list)
    sym_class_conf: list = field(default_factory=list)

    # ── m3_collect 출력 ─────────────────────────
    raw_records: list = field(default_factory=list)

    # ── m4_filter 출력 ──────────────────────────
    kept: list = field(default_factory=list)
    fstat: dict = field(default_factory=dict)

    # ── m5_mask 출력 ────────────────────────────
    segments: list = field(default_factory=list)

    # ── m6_cross_split 출력 ─────────────────────
    ci_stats: dict = field(default_factory=dict)

    # ── m7_snap 출력 ────────────────────────────
    snap_stats: dict = field(default_factory=dict)

    # ── m8_chain 출력 ───────────────────────────
    chain_out: dict = field(default_factory=dict)
    polylines: list = field(default_factory=list)

    # ── m9_union 출력 ───────────────────────────
    pu: dict = field(default_factory=dict)
    poly_group: list = field(default_factory=list)

    # ── m10_assoc 출력 ──────────────────────────
    assoc: dict = field(default_factory=dict)
    raw_edges: list = field(default_factory=list)

    # ── m11a_text 출력 ──────────────────────────
    texts: list = field(default_factory=list)              # [{text, bbox_px, world_bbox, world_height}]
    text_symbol_matches: dict = field(default_factory=dict)  # {sym_id: text}

    # ── m11_export 출력 ─────────────────────────
    sym_records: list = field(default_factory=list)
    pipes_out: list = field(default_factory=list)
    edges_out: list = field(default_factory=list)
    connections_out: list = field(default_factory=list)
    reach_connections: list = field(default_factory=list)
    result: dict = field(default_factory=dict)    # 최종 ai.json
    backend_result: dict = field(default_factory=dict)  # backend.json

    # ── 진단 로그 ───────────────────────────────
    log: dict = field(default_factory=dict)
