"""P1.5 — segment endpoint 를 인근 심볼 bbox 의 외곽선으로 snap.

마스킹으로 잘린 endpoint 가 심볼 모서리에서 5~30px 떨어져 있는 경우,
가까운 bbox 변의 가장 가까운 점으로 좌표를 옮긴다.
같은 심볼에 닿는 여러 segment 의 endpoint 가 같은 점으로 모이면
P2 chain 단계에서 자연스럽게 같은 node 로 묶임 (junction 회복).

snap 범위 안에 심볼이 없으면 좌표 유지.
점이 이미 bbox 내부면 snap 안 함 (드물지만 가능 — 짧은 segment 가 마스킹 살아남음).
"""
from __future__ import annotations

import math


def _closest_point_on_box(p, box):
    """점 p 에서 axis-aligned bbox 외곽선까지 가장 가까운 점.

    p 가 bbox 외부면 clamp 결과 = boundary 위 점.
    p 가 bbox 내부면 p 그대로 반환 (거리 0).
    """
    x, y = p
    x1, y1, x2, y2 = box
    if x1 > x2: x1, x2 = x2, x1
    if y1 > y2: y1, y2 = y2, y1
    cx = max(x1, min(x, x2))
    cy = max(y1, min(y, y2))
    return (cx, cy), math.hypot(x - cx, y - cy)


def snap_point(p, symbols: list, snap_range: float):
    """점 p 를 가장 가까운 bbox 모서리로 snap. snap_range 초과면 원점."""
    best_target = tuple(p)
    best_d = float("inf")
    for box in symbols:
        cp, d = _closest_point_on_box(p, box)
        if d == 0:
            return tuple(p), False    # bbox 내부 — snap 안 함
        if d < best_d:
            best_d = d
            best_target = cp
    if 0 < best_d < snap_range:
        return best_target, True
    return tuple(p), False


def snap_segments(segments: list[dict], symbols: list,
                  snap_range: float = 25.0) -> tuple[list[dict], dict]:
    """segments 의 양 endpoint 를 snap. 통계 같이 반환."""
    out = []
    n_snapped_a = n_snapped_b = 0
    n_zero_prevented = 0
    for s in segments:
        a, b = s["points_px"]
        new_a, ca = snap_point(a, symbols, snap_range)
        new_b, cb = snap_point(b, symbols, snap_range)
        # zero-length 방지 — 두 endpoint 가 같은 점으로 snap 되면 원본 복원
        # (짧은 sub 의 양쪽이 같은 valve boundary 로 흡착되는 케이스)
        if math.hypot(new_a[0]-new_b[0], new_a[1]-new_b[1]) < 0.5:
            new_a, new_b = tuple(a), tuple(b)
            ca = cb = False
            n_zero_prevented += 1
        n_snapped_a += int(ca)
        n_snapped_b += int(cb)
        out.append({
            **s,
            "points_px": [[round(new_a[0], 1), round(new_a[1], 1)],
                          [round(new_b[0], 1), round(new_b[1], 1)]],
        })
    return out, {
        "n_snapped_a": n_snapped_a,
        "n_snapped_b": n_snapped_b,
        "n_zero_prevented": n_zero_prevented,
        "n_total": len(segments) * 2,
    }
