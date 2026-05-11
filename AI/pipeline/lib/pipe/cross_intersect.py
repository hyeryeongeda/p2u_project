"""§A9 + §F7 — segment 끼리 교차하면 그 점에서 분할 (T-junction 가정).

매니폴드 격자에서 두 pipe 가 십자 교차할 때 cross-over jump (안 통함) 와 진짜 T 를
DXF 만으로 구분하기 어려우므로, **모든 교차를 T 로 가정** 하고 새 노드 추가.
over-connect 위험은 있지만 dangling 회복 효과가 더 큰 가정 (dxf3 같은 격자 도면).

알고리즘:
- 각 segment 쌍 (i, j) 에 대해 line-line 교차 검사
- 교차점이 두 segment 의 strict interior 일 때만 분할 (endpoint 공유 = 이미 chain 단계에서 처리)
- 한 segment 가 여러 곳에서 교차하면 모든 교차점에서 분할

복잡도: O(N^2). N=수백~천 정도면 충분히 빠름.
"""
from __future__ import annotations

import math
from collections import defaultdict


_EPS = 1e-6


def _seg_seg_intersection(p1, p2, p3, p4):
    """두 선분 (p1-p2) 와 (p3-p4) 의 교차점.

    Returns:
        (t, u, (x, y)) — t in (0,1) on segment 1, u in (0,1) on segment 2,
        교차점이 strict interior 일 때만 반환. endpoint 공유 / 평행 / 비교차 → None.
    """
    x1, y1 = p1; x2, y2 = p2
    x3, y3 = p3; x4, y4 = p4
    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < _EPS:
        return None  # 평행 또는 동일 직선
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
    u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / denom
    # strict interior — endpoint 공유 (t∈{0,1} 또는 u∈{0,1}) 제외
    margin = 0.005   # 양쪽 끝 0.5% 는 endpoint 로 간주 (이미 chain 처리됨)
    if not (margin < t < 1 - margin and margin < u < 1 - margin):
        return None
    px = x1 + t * (x2 - x1)
    py = y1 + t * (y2 - y1)
    return (t, u, (px, py))


def split_segments_at_intersections(segments: list[dict]) -> tuple[list[dict], dict]:
    """segments 의 양쪽 endpoint 만 본 line segment 들에 대해 교차점에서 분할.

    Args:
        segments: 각 dict 에 points_px=[[x1,y1],[x2,y2]] (정확히 2점) 포함

    Returns:
        (new_segments, stats) — 분할된 새 segment 리스트 + 통계
    """
    n = len(segments)
    splits: dict[int, list[float]] = defaultdict(list)
    n_intersections = 0

    for i in range(n):
        si = segments[i]
        if len(si["points_px"]) != 2:
            continue
        p1, p2 = si["points_px"][0], si["points_px"][1]
        for j in range(i + 1, n):
            sj = segments[j]
            if len(sj["points_px"]) != 2:
                continue
            p3, p4 = sj["points_px"][0], sj["points_px"][1]
            r = _seg_seg_intersection(p1, p2, p3, p4)
            if r is None:
                continue
            t, u, _ = r
            splits[i].append(t)
            splits[j].append(u)
            n_intersections += 1

    new_segs: list[dict] = []
    n_split_segs = 0
    for k, seg in enumerate(segments):
        ts = splits.get(k, [])
        if not ts or len(seg["points_px"]) != 2:
            new_segs.append(seg)
            continue
        ts = sorted(set([0.0] + ts + [1.0]))
        a, b = seg["points_px"][0], seg["points_px"][1]
        n_sub = 0
        for t1, t2 in zip(ts, ts[1:]):
            if t2 - t1 < _EPS:
                continue
            x1 = a[0] + t1 * (b[0] - a[0])
            y1 = a[1] + t1 * (b[1] - a[1])
            x2 = a[0] + t2 * (b[0] - a[0])
            y2 = a[1] + t2 * (b[1] - a[1])
            new_segs.append({
                **seg,
                "points_px": [[round(x1, 1), round(y1, 1)],
                              [round(x2, 1), round(y2, 1)]],
                "src_split_of": seg.get("src_entity_id"),
            })
            n_sub += 1
        if n_sub > 1:
            n_split_segs += 1

    return new_segs, {
        "n_intersections": n_intersections,
        "n_segs_in": len(segments),
        "n_segs_out": len(new_segs),
        "n_split": n_split_segs,
    }


def _point_to_segment_t(p, a, b):
    px, py = p
    ax, ay = a
    bx, by = b
    dx = bx - ax
    dy = by - ay
    L2 = dx * dx + dy * dy
    if L2 < _EPS:
        return math.hypot(px - ax, py - ay), 0.0
    t = ((px - ax) * dx + (py - ay) * dy) / L2
    if t < 0 or t > 1:
        return float("inf"), t  # outside segment span
    qx = ax + t * dx
    qy = ay + t * dy
    return math.hypot(px - qx, py - qy), t


def split_segments_at_endpoint_touches(segments: list[dict],
                                       touch_thr_px: float = 1.5,
                                       interior_margin: float = 0.01
                                       ) -> tuple[list[dict], dict]:
    """§B 타겟 T-split: 한 segment 의 endpoint 가 **다른 segment 의 interior 에 닿으면**
    그 다른 segment 를 닿은 점에서 분할. 모든 line-line 교차를 분할하는 §A9 와 달리,
    cross-over (선이 교차하지만 어느 쪽도 endpoint 가 거기 없음) 는 건드리지 않음.

    Args:
        segments: 각 dict 에 points_px=[[x1,y1],[x2,y2]] 2점.
        touch_thr_px: 점-선 거리 이 이하면 "닿음" 판정 (P&ID 정확 정렬 가정 ≤ 2px).
        interior_margin: t∈(margin, 1-margin) 만 interior 로 간주 (endpoint 공유 제외).

    Returns:
        (new_segments, stats)
    """
    n = len(segments)
    # 각 segment 의 endpoints 수집
    eps = []
    for i, s in enumerate(segments):
        if len(s["points_px"]) != 2:
            continue
        a, b = s["points_px"][0], s["points_px"][1]
        eps.append((i, "a", tuple(a)))
        eps.append((i, "b", tuple(b)))

    # 각 segment 마다 분할 t 누적
    splits: dict[int, list[float]] = defaultdict(list)
    n_touches = 0
    for j, sj in enumerate(segments):
        if len(sj["points_px"]) != 2:
            continue
        a, b = sj["points_px"][0], sj["points_px"][1]
        for (i, _side, ep) in eps:
            if i == j:
                continue
            d, t = _point_to_segment_t(ep, a, b)
            if d > touch_thr_px:
                continue
            if not (interior_margin < t < 1 - interior_margin):
                continue
            splits[j].append(t)
            n_touches += 1

    new_segs: list[dict] = []
    n_split_segs = 0
    for k, seg in enumerate(segments):
        ts = splits.get(k, [])
        if not ts or len(seg["points_px"]) != 2:
            new_segs.append(seg)
            continue
        # 중복 제거 (같은 점 다중 endpoint)
        ts_sorted = sorted({round(t, 4) for t in ts})
        ts_full = sorted([0.0] + ts_sorted + [1.0])
        a, b = seg["points_px"][0], seg["points_px"][1]
        n_sub = 0
        for t1, t2 in zip(ts_full, ts_full[1:]):
            if t2 - t1 < _EPS:
                continue
            x1 = a[0] + t1 * (b[0] - a[0])
            y1 = a[1] + t1 * (b[1] - a[1])
            x2 = a[0] + t2 * (b[0] - a[0])
            y2 = a[1] + t2 * (b[1] - a[1])
            new_segs.append({
                **seg,
                "points_px": [[round(x1, 1), round(y1, 1)],
                              [round(x2, 1), round(y2, 1)]],
                "src_t_split_of": seg.get("src_entity_id"),
            })
            n_sub += 1
        if n_sub > 1:
            n_split_segs += 1

    return new_segs, {
        "n_endpoint_touches": n_touches,
        "n_segs_in": len(segments),
        "n_segs_out": len(new_segs),
        "n_split": n_split_segs,
    }
