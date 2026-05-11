"""Valve subtype 결정 / 매칭 정정 (redistribute, absorb) 로직.

semes/symbol_classify/scripts/infer_hybrid_v3v5.py 에서 추출.
"""
from __future__ import annotations

import math
import re

from .class_map import (
    FINE_CLASSES,
    FINE_TO_FE_CATEGORY,
    TAG_PREFIX_TO_FINE_CANDIDATES,
    STANDALONE_TEXT_PREFIXES,
)

# 텍스트 → prefix 추출 ("*C01" 같은 leading * 허용, digit 옵션)
PREFIX_RE = re.compile(r"^\*?\d?([A-Z]{1,4})\d{0,5}[A-Z]{0,3}$")

VALVE_FINE_CLASSES = {c for c, fe in FINE_TO_FE_CATEGORY.items() if fe == "VALVE"}
VALVE_PREFIXES = {p for p, cands in TAG_PREFIX_TO_FINE_CANDIDATES.items()
                  if all(c in VALVE_FINE_CLASSES for c in cands)}


def extract_prefix(text: str | None) -> str | None:
    if not text:
        return None
    m = PREFIX_RE.match(text.strip().upper())
    return m.group(1) if m else None


def is_standalone(text: str | None) -> bool:
    pfx = extract_prefix(text)
    return pfx in STANDALONE_TEXT_PREFIXES if pfx else False


def pick_valve_subtype(tag_text: str | None, no_nc_hint: str | None) -> str:
    """text prefix + NO/NC hint 로 valve fine class 결정."""
    pfx = extract_prefix(tag_text)
    candidates = TAG_PREFIX_TO_FINE_CANDIDATES.get(pfx, [])
    if not candidates:
        return "Valve"
    if len(candidates) == 1:
        return candidates[0]
    if no_nc_hint == "NO":
        no_cand = [c for c in candidates if "Normal_Open" in c or c == "Toggle_Valve"]
        if no_cand:
            return no_cand[0]
    elif no_nc_hint == "NC":
        nc_cand = [c for c in candidates if "Normal_Close" in c or c.startswith("Close_")]
        if nc_cand:
            return nc_cand[0]
    nc_cand = [c for c in candidates if "Normal_Close" in c or c.startswith("Close_")]
    return nc_cand[0] if nc_cand else candidates[0]


def pick_non_valve_top(fine_result) -> tuple[str, float]:
    """v5 결과에서 valve 가 아닌 top1 추출 (충돌 폴백)."""
    probs = fine_result.probs.data
    top5 = [int(x) for x in fine_result.probs.top5]
    for cid in top5:
        cls = FINE_CLASSES[cid]
        if cls not in VALVE_FINE_CLASSES:
            return cls, float(probs[cid])
    cid = top5[0]
    return FINE_CLASSES[cid], float(probs[cid])


def get_main_tag_info(p5_per_sym: dict, bid: int) -> tuple[str | None, list | None]:
    """P5 매칭에서 박스 bid 의 가장 가까운 TAG. standalone 제외."""
    entry = p5_per_sym.get(bid)
    if not entry:
        return None, None
    tags = [t for t in entry.get("texts", [])
            if t.get("category") == "TAG" and not is_standalone(t.get("text"))]
    if not tags:
        return None, None
    tags.sort(key=lambda t: t.get("distance", 9999))
    return tags[0].get("text"), tags[0].get("text_bbox")


def spec_no_nc_hint(p5_per_sym: dict, bid: int) -> str | None:
    """SPEC 텍스트 (F.O)/(F.C)/(N.O)/(N.C) 로 NO/NC 추정."""
    entry = p5_per_sym.get(bid)
    if not entry:
        return None
    for t in entry.get("texts", []):
        if t.get("category") != "SPEC":
            continue
        txt = t.get("text", "").upper()
        if "N.O" in txt or "F.O" in txt:
            return "NO"
        if "N.C" in txt or "F.C" in txt:
            return "NC"
    return None


def redistribute_valve_texts(
    boxes: list, is_valve_flags: list[bool], initial_tags: dict, max_dist: float = 250.0
) -> tuple[dict, set]:
    """매칭 잘못된 valve-prefix text 를 인근 is_valve=True 박스로 재할당.

    Returns: (redistribution: {target_bid: {text, text_bbox, src_bid, distance}}, moved_from: set)
    """
    redistribution: dict[int, dict] = {}
    moved_from: set[int] = set()
    n_box = len(boxes)

    valve_box_centers = []
    for bid in range(n_box):
        if is_valve_flags[bid] and not initial_tags.get(bid):
            b = boxes[bid]
            valve_box_centers.append((bid, (b[0]+b[2])/2, (b[1]+b[3])/2))

    conflicts = []
    for src_bid in range(n_box):
        info = initial_tags.get(src_bid)
        if not info or is_valve_flags[src_bid]:
            continue
        text = info.get("text"); tbbox = info.get("text_bbox")
        if not text or not tbbox:
            continue
        pfx = extract_prefix(text)
        if pfx not in VALVE_PREFIXES:
            continue
        tcx = (tbbox[0] + tbbox[2]) / 2; tcy = (tbbox[1] + tbbox[3]) / 2
        conflicts.append((src_bid, text, tbbox, (tcx, tcy)))

    for src_bid, text, tbbox, (tcx, tcy) in conflicts:
        best = None; best_d = max_dist
        for target_bid, vx, vy in valve_box_centers:
            if target_bid in redistribution:
                continue
            d = math.hypot(vx - tcx, vy - tcy)
            if d < best_d:
                best_d = d; best = target_bid
        if best is not None:
            redistribution[best] = {
                "text": text, "text_bbox": tbbox,
                "src_bid": src_bid, "distance": round(best_d, 1),
            }
            moved_from.add(src_bid)
    return redistribution, moved_from


def absorb_dangling_valve_texts(
    boxes: list, is_valve_flags: list[bool], initial_tags: dict,
    redistribution: dict, dangling: list[dict], max_dist: float = 350.0,
) -> dict:
    """P5 unmatched valve text 를 인근 valve 박스에 흡수."""
    available = []
    for bid in range(len(boxes)):
        if not is_valve_flags[bid]:
            continue
        if initial_tags.get(bid):
            continue
        if bid in redistribution:
            continue
        b = boxes[bid]
        available.append([bid, (b[0]+b[2])/2, (b[1]+b[3])/2])

    absorbed: dict[int, dict] = {}
    for d in dangling:
        text = d.get("text"); pfx = extract_prefix(text)
        if pfx not in VALVE_PREFIXES:
            continue
        bbox = d.get("bbox_px")
        if not bbox:
            continue
        tcx = (bbox[0] + bbox[2]) / 2; tcy = (bbox[1] + bbox[3]) / 2
        best = None; best_d = max_dist
        for entry in available:
            bid = entry[0]
            if bid in absorbed:
                continue
            dd = math.hypot(entry[1] - tcx, entry[2] - tcy)
            if dd < best_d:
                best_d = dd; best = bid
        if best is not None:
            absorbed[best] = {
                "text": text, "text_bbox": bbox,
                "src_idx": d.get("text_idx"), "distance": round(best_d, 1),
            }
    return absorbed
