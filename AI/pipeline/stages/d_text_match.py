"""Stage D — Text ↔ Symbol 매칭.

P3 directional (Hungarian + 방향 cost) 기본. P5 VLM hard-case 보강은 옵션.
"""
from __future__ import annotations

from pathlib import Path

from ..lib.text.match_directional import match_directional
from ..lib.common.io import save_json, StageTimer

import config as C


def run(render_out: dict, detect_out: dict, text_out: dict,
        out_dir: Path, use_vlm: bool = False) -> dict:
    with StageTimer("D_text_match") as _:
        out_dir.mkdir(parents=True, exist_ok=True)
        symbols = detect_out["detections"]
        texts = text_out["texts"]

        result = match_directional(
            symbols, texts,
            max_dist=C.MATCH_MAX_DIST,
            category_filter=C.MATCH_CATEGORY_FILTER,
            cardinality_rule=C.MATCH_CARDINALITY,
            direction_weights=C.MATCH_DIRECTION_WEIGHTS,
        )

        n_matched = sum(1 for e in result["per_symbol"] if e.get("texts"))
        n_unmatched = len(result.get("unmatched_text_idx", []))
        print(f"  symbols={len(symbols)} matched={n_matched} unmatched_texts={n_unmatched}")

        # P5 VLM (optional, hard-case 보강)
        if use_vlm:
            from ..lib.text.vlm_qwen import QwenVLMMatcher
            print(f"  P5 VLM 활성 — Qwen 27B 호출 (max {C.VLM_MAX_CALLS_PER_DXF})")
            # TODO: P5 hard-case 게이팅 + Qwen 호출 + 결과 머지
            # (기존 text_match/scripts/run_p5.py 의 gather_hard_cases + apply_vlm 패턴)
            # 일단 스켈레톤만, 사용 시 인터페이스 정리.

        out_json = out_dir / "match.json"
        save_json(out_json, {
            "method": "P3-directional",
            "max_dist": C.MATCH_MAX_DIST,
            "category_filter": sorted(C.MATCH_CATEGORY_FILTER),
            "cardinality_rule": C.MATCH_CARDINALITY,
            "direction_weights": C.MATCH_DIRECTION_WEIGHTS,
            "n_symbols": len(symbols),
            "n_texts": len(texts),
            "n_symbols_matched": n_matched,
            "n_unmatched_texts": n_unmatched,
            "per_symbol": result["per_symbol"],
            "unmatched_text_idx": result["unmatched_text_idx"],
            "filtered_out_text_idx": result["filtered_out_text_idx"],
        })

    return {
        "match_json": str(out_json),
        "per_symbol": result["per_symbol"],
        "unmatched_text_idx": result["unmatched_text_idx"],
    }
