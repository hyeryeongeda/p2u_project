"""P3 — Hungarian + 거리·방향 비용. P2 위에 P&ID 관행 방향 가중치만 추가.

방향 정의 (텍스트 중심 위치를 심볼 중심 기준 분류):
  - up    : 텍스트가 심볼 **위**     ← P&ID 표준상 가장 자연스러움
  - side  : 텍스트가 심볼 **좌/우**   ← 자연스러움
  - down  : 텍스트가 심볼 **아래**   ← 상대적으로 드뭄, 페널티

비용 = distance × direction_factor
TAG 만 Hungarian 1:1, SPEC/UNKNOWN 은 P1 NN 그대로 (방향 무관).
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import linear_sum_assignment


_INTERNAL_BONUS = -1e6
_INF = 1e9

# default — α=거리는 그대로, β=방향 곱연산 (단순)
DEFAULT_DIRECTION_WEIGHTS = {
    "up":   1.0,
    "side": 1.2,
    "down": 1.8,
}


def _center(box):
    x1, y1, x2, y2 = box
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def _dist(c1, c2):
    return math.hypot(c1[0] - c2[0], c1[1] - c2[1])


def _box_contains_point(box, pt):
    x1, y1, x2, y2 = box
    px, py = pt
    return x1 <= px <= x2 and y1 <= py <= y2


def _direction_factor(symbol_center, text_center, weights):
    """픽셀 좌표 (y 가 아래로 증가) 기준."""
    dx = text_center[0] - symbol_center[0]
    dy = text_center[1] - symbol_center[1]
    if abs(dx) > abs(dy):
        return weights["side"]
    elif dy < 0:
        return weights["up"]
    else:
        return weights["down"]


def _build_cost_matrix(tag_texts, symbols, sym_centers, max_dist, dir_weights):
    n_t = len(tag_texts)
    n_s = len(symbols)
    cost = np.full((n_t, n_s), _INF, dtype=np.float64)
    for ri, (_, t) in enumerate(tag_texts):
        t_center = _center(t["bbox_px"])
        for si, s in enumerate(symbols):
            if _box_contains_point(s, t["anchor_px"]):
                cost[ri, si] = _INTERNAL_BONUS + _dist(t_center, sym_centers[si])
            else:
                d = _dist(t_center, sym_centers[si])
                if d <= max_dist:
                    factor = _direction_factor(sym_centers[si], t_center, dir_weights)
                    cost[ri, si] = d * factor
    return cost


def match_directional(symbols: list, texts: list[dict],
                      max_dist: float = 200.0,
                      category_filter: set | None = None,
                      cardinality_rule: dict | None = None,
                      direction_weights: dict | None = None) -> dict:
    cardinality_rule = cardinality_rule or {}
    dir_weights = direction_weights or DEFAULT_DIRECTION_WEIGHTS
    sym_centers = [_center(s) for s in symbols]
    per_symbol = [
        {"symbol_id": i, "symbol_bbox": list(s), "texts": []}
        for i, s in enumerate(symbols)
    ]

    filtered_out = [
        ti for ti, t in enumerate(texts)
        if category_filter is not None and t.get("category") not in category_filter
    ]
    matchable_idx = {ti for ti, t in enumerate(texts)
                     if category_filter is None or t.get("category") in category_filter}

    # ── (1) TAG 만 Hungarian + directional cost ─────────────────
    tag_texts = [(ti, texts[ti]) for ti in sorted(matchable_idx)
                 if texts[ti].get("category") == "TAG"]

    text_assigned: set[int] = set()
    if tag_texts and symbols:
        cost = _build_cost_matrix(tag_texts, symbols, sym_centers, max_dist, dir_weights)
        row_ind, col_ind = linear_sum_assignment(cost)
        for r, c in zip(row_ind, col_ind):
            if cost[r, c] >= _INF:
                continue
            ti, t = tag_texts[r]
            si = c
            t_center = _center(t["bbox_px"])
            real_dist = _dist(t_center, sym_centers[si])
            if cost[r, c] < 0:
                mode = "internal"
            else:
                mode = "external"
            per_symbol[si]["texts"].append({
                "text_idx": ti,
                "text": t["text"],
                "text_bbox": t["bbox_px"],
                "category": "TAG",
                "distance": round(real_dist, 1),
                "direction_factor": round(_direction_factor(sym_centers[si], t_center, dir_weights), 2)
                                    if mode == "external" else 1.0,
                "mode": mode,
            })
            text_assigned.add(ti)

    # ── (2) SPEC / UNKNOWN — P1 NN greedy 그대로 (방향 무관) ─────
    other_idx = [ti for ti in sorted(matchable_idx)
                 if texts[ti].get("category") != "TAG" and ti not in text_assigned]

    candidates = []
    for ti in other_idx:
        t = texts[ti]
        t_center = _center(t["bbox_px"])
        for si, s in enumerate(symbols):
            if _box_contains_point(s, t["anchor_px"]):
                candidates.append((-1.0, ti, si, "internal"))
            else:
                d = _dist(t_center, sym_centers[si])
                if d <= max_dist:
                    candidates.append((d, ti, si, "external"))
    candidates.sort(key=lambda x: x[0])

    sym_cat_count: dict[tuple[int, str], int] = {}
    for entry in per_symbol:
        for tt in entry["texts"]:
            key = (entry["symbol_id"], tt["category"])
            sym_cat_count[key] = sym_cat_count.get(key, 0) + 1

    for d, ti, si, mode in candidates:
        if ti in text_assigned:
            continue
        cat = texts[ti].get("category", "UNKNOWN")
        cap = cardinality_rule.get(cat)
        cur = sym_cat_count.get((si, cat), 0)
        if cap is not None and cur >= cap:
            continue
        per_symbol[si]["texts"].append({
            "text_idx": ti,
            "text": texts[ti]["text"],
            "text_bbox": texts[ti]["bbox_px"],
            "category": cat,
            "distance": 0.0 if d < 0 else round(d, 1),
            "mode": mode,
        })
        sym_cat_count[(si, cat)] = cur + 1
        text_assigned.add(ti)

    for entry in per_symbol:
        entry["texts"].sort(key=lambda x: (x["distance"], x["text"]))

    unmatched_texts = sorted(matchable_idx - text_assigned)
    return {
        "per_symbol": per_symbol,
        "unmatched_text_idx": unmatched_texts,
        "filtered_out_text_idx": filtered_out,
    }
