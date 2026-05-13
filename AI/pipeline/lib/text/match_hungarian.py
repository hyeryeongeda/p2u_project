"""P2 — Hungarian (글로벌 최적) 매칭. 1심볼 ↔ N텍스트 가정 유지.

설계:
  - **TAG (cap=1) 만 Hungarian (1:1)** 으로 글로벌 비용 최소화 → P1 의 가로채기 문제 해결.
  - SPEC / UNKNOWN (cap=∞) 은 P1 NN 과 동일하게 가까운 심볼에 greedy 분배.
  - 박스 내부 anchor (internal) 는 거리 페널티를 -BIG 로 줘서 강제 우선.
  - max_dist 초과는 매우 큰 비용 (INF) 로 처리 → linear_sum_assignment 가 매칭 후 후필터.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import linear_sum_assignment


_INTERNAL_BONUS = -1e6   # internal 매칭 강력 우선
_INF = 1e9               # 매칭 불가


def _center(box):
    x1, y1, x2, y2 = box
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def _dist(c1, c2):
    return math.hypot(c1[0] - c2[0], c1[1] - c2[1])


def _box_contains_point(box, pt):
    x1, y1, x2, y2 = box
    px, py = pt
    return x1 <= px <= x2 and y1 <= py <= y2


def _build_cost_matrix(tag_texts: list[tuple[int, dict]],
                       symbols: list,
                       sym_centers: list,
                       max_dist: float) -> np.ndarray:
    """tag_texts × symbols 비용행렬. internal 은 -BIG 보너스, 그 외엔 거리(거리>max_dist 면 INF)."""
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
                    cost[ri, si] = d
    return cost


def match_hungarian(symbols: list, texts: list[dict],
                    max_dist: float = 200.0,
                    category_filter: set | None = None,
                    cardinality_rule: dict | None = None) -> dict:
    cardinality_rule = cardinality_rule or {}
    sym_centers = [_center(s) for s in symbols]
    per_symbol = [
        {"symbol_id": i, "symbol_bbox": list(s), "texts": []}
        for i, s in enumerate(symbols)
    ]

    # 카테고리 필터
    filtered_out = [
        ti for ti, t in enumerate(texts)
        if category_filter is not None and t.get("category") not in category_filter
    ]
    matchable_idx = {ti for ti, t in enumerate(texts)
                     if category_filter is None or t.get("category") in category_filter}

    # ── (1) TAG 만 Hungarian 1:1 ───────────────────────────
    tag_texts = [(ti, texts[ti]) for ti in sorted(matchable_idx)
                 if texts[ti].get("category") == "TAG"]

    text_assigned: set[int] = set()
    if tag_texts and symbols:
        cost = _build_cost_matrix(tag_texts, symbols, sym_centers, max_dist)
        # 직사각형이어도 OK. 비용 INF 인 매칭은 후필터.
        row_ind, col_ind = linear_sum_assignment(cost)
        for r, c in zip(row_ind, col_ind):
            if cost[r, c] >= _INF:
                continue
            ti, t = tag_texts[r]
            si = c
            real_dist = cost[r, c] - _INTERNAL_BONUS if cost[r, c] < 0 else cost[r, c]
            mode = "internal" if cost[r, c] < 0 else "external"
            per_symbol[si]["texts"].append({
                "text_idx": ti,
                "text": t["text"],
                "text_bbox": t["bbox_px"],
                "category": "TAG",
                "distance": round(real_dist, 1),
                "mode": mode,
            })
            text_assigned.add(ti)

    # ── (2) SPEC / UNKNOWN 등은 P1 NN greedy 와 동일 (cap=∞ 이라 단순) ──
    other_idx = [ti for ti in sorted(matchable_idx)
                 if texts[ti].get("category") != "TAG" and ti not in text_assigned]

    # 후보 (거리 정렬, internal 우선) 만들고 greedy 할당
    candidates = []  # (dist, ti, si, mode)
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
    # TAG 매칭으로 채워진 카운트도 반영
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

    # 정렬
    for entry in per_symbol:
        entry["texts"].sort(key=lambda x: (x["distance"], x["text"]))

    unmatched_texts = sorted(matchable_idx - text_assigned)
    return {
        "per_symbol": per_symbol,
        "unmatched_text_idx": unmatched_texts,
        "filtered_out_text_idx": filtered_out,
    }
