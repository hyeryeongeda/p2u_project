"""P1 — Nearest Neighbor 매칭. 1심볼 ↔ N텍스트 + 카테고리별 cardinality 제한.

전략:
  - 모든 (텍스트, 심볼) 후보 쌍을 거리 오름차순으로 정렬.
  - 박스 내부(anchor 가 심볼 박스 안)면 거리 -1 로 절대 우선.
  - greedy 로 가까운 쌍부터 할당하되, 카테고리별 cardinality 룰을 어기는 매칭은 건너뜀.
  - max_dist 초과 후보, 카테고리 필터 외 텍스트는 사전 제외.
"""
from __future__ import annotations

import math


def _center(box):
    x1, y1, x2, y2 = box
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def _dist(c1, c2):
    return math.hypot(c1[0] - c2[0], c1[1] - c2[1])


def _box_contains_point(box, pt):
    x1, y1, x2, y2 = box
    px, py = pt
    return x1 <= px <= x2 and y1 <= py <= y2


def match_nn(symbols: list, texts: list[dict],
             max_dist: float = 200.0,
             category_filter: set | None = None,
             cardinality_rule: dict | None = None) -> dict:
    """1:N NN 매칭 (카테고리별 cap 적용 가능).

    Args:
        symbols: [[x1,y1,x2,y2], ...]
        texts:   각 dict 에 bbox_px, anchor_px, category 포함
        max_dist: 이 거리 초과는 매칭 안 함 (외부 케이스에만 적용; 내부는 무관)
        category_filter: 매칭 후보로 둘 카테고리 set. None 이면 전부 후보.
        cardinality_rule: {"TAG": 1, "SPEC": None, ...}.
            None 또는 미지정 카테고리는 무제한.

    Returns:
        {
          "per_symbol": [{symbol_id, symbol_bbox, texts:[...]}, ...],
          "unmatched_text_idx": [...],     # 후보였지만 매칭 못한 텍스트
          "filtered_out_text_idx": [...]   # 카테고리 필터로 제외된 텍스트
        }
    """
    cardinality_rule = cardinality_rule or {}

    # 1) 후보 후보군 만들기
    candidates = []  # (distance, ti, si, mode)
    sym_centers = [_center(s) for s in symbols]
    filtered_out = []

    for ti, t in enumerate(texts):
        if category_filter is not None and t.get("category") not in category_filter:
            filtered_out.append(ti)
            continue
        t_center = _center(t["bbox_px"])
        for si, s in enumerate(symbols):
            if _box_contains_point(s, t["anchor_px"]):
                # internal — 무조건 우선 (정렬에서 가장 먼저)
                candidates.append((-1.0, ti, si, "internal"))
            else:
                d = _dist(t_center, sym_centers[si])
                if d <= max_dist:
                    candidates.append((d, ti, si, "external"))

    # 거리 오름차순 (-1 인 internal 이 가장 먼저)
    candidates.sort(key=lambda x: x[0])

    # 2) greedy 할당
    per_symbol = [
        {"symbol_id": i, "symbol_bbox": list(s), "texts": []}
        for i, s in enumerate(symbols)
    ]
    sym_cat_count: dict[tuple[int, str], int] = {}
    text_assigned: set[int] = set()

    for d, ti, si, mode in candidates:
        if ti in text_assigned:
            continue
        cat = texts[ti].get("category", "UNKNOWN")
        cap = cardinality_rule.get(cat)  # None or int
        cur = sym_cat_count.get((si, cat), 0)
        if cap is not None and cur >= cap:
            continue   # 이 심볼은 같은 카테고리 cap 가득 — 다른 심볼 시도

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

    # 3) 같은 심볼 안 텍스트는 거리 오름차순으로 정렬 (가까운 게 메인일 가능성↑)
    for entry in per_symbol:
        entry["texts"].sort(key=lambda x: (x["distance"], x["text"]))

    # 4) 매칭 못한 후보 텍스트 (카테고리 필터엔 들어왔지만 cap 등으로 빠진 것)
    matchable_idx = {ti for ti, t in enumerate(texts)
                     if category_filter is None or t.get("category") in category_filter}
    unmatched_texts = sorted(matchable_idx - text_assigned)

    return {
        "per_symbol": per_symbol,
        "unmatched_text_idx": unmatched_texts,
        "filtered_out_text_idx": filtered_out,
    }
