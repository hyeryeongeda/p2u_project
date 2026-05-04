"""P1 — DXF entity 의 1차 필터.

- A5 layer name 블랙리스트 (P0 dump 분석 기반)
- A11 in_block=True drop
- A6 linetype: 일단 통계만, 필터엔 사용 X (BYLAYER 로 거의 통일됨)
- A15 길이/길이비 필터
"""
from __future__ import annotations

import math


# 명백히 비-pipe 인 layer 들.
# **주의**: layer "2" 는 진짜 process pipe layer (시각 검증 결과). dangling 70%+ 였던 것은
# noise 가 아니라 매칭 알고리즘이 못 잇는 진짜 pipe.
# 진단의 dangling 비율을 noise 지표로 삼은 건 잘못된 판단 — 진짜 원인은 snap/junction/port 부족.
DEFAULT_LAYER_BLACKLIST = {
    "TEXT", "MTEXT", "TEXTS", "DIMS", "DIMENSION",
    "Water Mark", "WATERMARK", "WaterMark", "WM",
    "DEFPOINTS",
    "Title Block", "TITLE", "TITLEBLOCK",
    # "2" 는 process pipe 라 제외 안 함
    # "레이어 1" 도 polyline 4개뿐이라 영향 미미
}


def _polyline_length(points_px) -> float:
    s = 0.0
    for a, b in zip(points_px, points_px[1:]):
        s += math.hypot(b[0] - a[0], b[1] - a[1])
    return s


def filter_records(records: list[dict],
                   layer_blacklist: set[str] | None = None,
                   drop_in_block: bool = True,
                   drop_closed: bool = True,
                   min_length_px: float = 3.0) -> tuple[list[dict], dict]:
    """1차 필터. 통계 같이 반환."""
    blk = layer_blacklist if layer_blacklist is not None else DEFAULT_LAYER_BLACKLIST
    kept = []
    drops = {"in_block": 0, "blacklist_layer": 0, "closed": 0, "too_short": 0}
    for r in records:
        if drop_in_block and r["in_block"]:
            drops["in_block"] += 1
            continue
        if r["layer"] in blk:
            drops["blacklist_layer"] += 1
            continue
        if drop_closed and r.get("closed"):
            drops["closed"] += 1
            continue
        if _polyline_length(r["points_px"]) < min_length_px:
            drops["too_short"] += 1
            continue
        kept.append(r)
    return kept, {
        "n_in": len(records),
        "n_out": len(kept),
        "drops": drops,
    }
