"""§D8 — line number / size text 를 가까운 pipe 에 부여.

M5 텍스트 추출 결과의 PIPE_ID, LINE_SIZE 카테고리 텍스트를 가까운 polyline 에 부여.
같은 line_number 의 pipe segments 는 같은 logical line 으로 그룹화 가능.
"""
from __future__ import annotations

import math
import re


# 같이 처리할 카테고리
LINE_TEXT_CATEGORIES = {"PIPE_ID", "LINE_SIZE"}


def _point_to_polyline_dist(p, points):
    """점 p 와 polyline (점들의 연속) 의 최소 거리."""
    best = float("inf")
    for a, b in zip(points, points[1:]):
        ax, ay = a; bx, by = b
        seg_len2 = (bx - ax) ** 2 + (by - ay) ** 2
        if seg_len2 < 1e-9:
            d = math.hypot(p[0] - ax, p[1] - ay)
        else:
            t = max(0.0, min(1.0, ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / seg_len2))
            qx = ax + t * (bx - ax)
            qy = ay + t * (by - ay)
            d = math.hypot(p[0] - qx, p[1] - qy)
        if d < best:
            best = d
    return best


def assign_line_text(polylines: list[dict], texts: list[dict],
                     max_dist_px: float = 30.0) -> dict:
    """텍스트를 가까운 polyline 에 부여.

    Returns:
      {
        "per_polyline": [{poly_idx, line_numbers:[...], line_sizes:[...]}],
        "unmatched_text_idx": [...],
        "stats": {n_pipes_with_label, n_pipes_with_size, ...}
      }
    """
    n_pipes = len(polylines)
    per_pipe = [{"line_numbers": [], "line_sizes": []} for _ in range(n_pipes)]
    unmatched = []

    for ti, t in enumerate(texts):
        cat = t.get("category")
        if cat not in LINE_TEXT_CATEGORIES:
            continue
        # 텍스트 중심
        bx = t["bbox_px"]
        tcx = (bx[0] + bx[2]) / 2
        tcy = (bx[1] + bx[3]) / 2

        # 가장 가까운 polyline 찾기
        best_i, best_d = -1, float("inf")
        for i, p in enumerate(polylines):
            pts = p["points_px"]
            if len(pts) < 2:
                continue
            d = _point_to_polyline_dist((tcx, tcy), pts)
            if d < best_d:
                best_d, best_i = d, i

        if best_i < 0 or best_d > max_dist_px:
            unmatched.append(ti)
            continue

        slot = "line_sizes" if cat == "LINE_SIZE" else "line_numbers"
        per_pipe[best_i][slot].append({
            "text": t["text"],
            "category": cat,
            "distance": round(best_d, 1),
            "text_idx": ti,
        })

    n_with_num = sum(1 for p in per_pipe if p["line_numbers"])
    n_with_size = sum(1 for p in per_pipe if p["line_sizes"])

    # logical line group: 같은 line_number text 끼리 같은 group
    groups = {}
    poly_group = [None] * n_pipes
    for i, p in enumerate(per_pipe):
        if not p["line_numbers"]:
            continue
        key = tuple(sorted(t["text"] for t in p["line_numbers"]))
        if key not in groups:
            groups[key] = len(groups)
        poly_group[i] = groups[key]

    return {
        "per_polyline": per_pipe,
        "polyline_group_id": poly_group,
        "unmatched_text_idx": unmatched,
        "stats": {
            "n_pipes": n_pipes,
            "n_pipes_with_line_number": n_with_num,
            "n_pipes_with_line_size": n_with_size,
            "n_logical_groups": len(groups),
        },
    }
