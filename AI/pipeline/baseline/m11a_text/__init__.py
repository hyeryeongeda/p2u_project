"""m11a_text — DXF TEXT/MTEXT entity 추출 + symbol-text nearest match.

원본: strict (yh) `web/services/dxf_structure.extract_texts` 이식.
v22 (baseline) 가 텍스트 추출 stage 가 없어서 추가.

흐름:
    ctx.doc, ctx.info, ctx.syms → ctx.texts (px-bbox + content)
                                  ctx.text_symbol_matches ({sym_id: text})

좌표 매핑:
    DXF world 좌표 → AI/lib/sd/dxf_render.dxf_bbox_to_px (Y-flip 자동)
    매칭은 image px 공간에서 nearest centroid (1:1 greedy).

threshold:
    text-symbol 매칭 거리 = image diagonal × 0.04 (이전 omni 측정 동일).
"""
from __future__ import annotations

import math

from dxf_render import dxf_bbox_to_px  # AI/lib/sd (core 가 sys.path 처리)

from ..core import PipelineContext


CHAR_WIDTH_RATIO = 0.6  # 폰트 평균 가로/세로 비율
MATCH_THRESHOLD_RATIO = 0.04  # 이미지 대각선 대비 매칭 거리 임계


def _extract_dxf_texts(doc) -> list[dict]:
    """ezdxf modelspace 에서 TEXT + MTEXT entity → world bbox + content."""
    out: list[dict] = []
    if doc is None:
        return out
    msp = doc.modelspace()
    for t in msp.query("TEXT MTEXT"):
        try:
            if t.dxftype() == "TEXT":
                content = str(t.dxf.text).strip()
                h_world = float(getattr(t.dxf, "height", 2.5))
            else:  # MTEXT
                content = str(t.text).strip() if hasattr(t, "text") \
                    else str(getattr(t.dxf, "text", "")).strip()
                h_world = float(getattr(t.dxf, "char_height",
                                         getattr(t.dxf, "height", 2.5)))
            if not content:
                continue
            ix, iy = float(t.dxf.insert.x), float(t.dxf.insert.y)
            w_world = len(content) * h_world * CHAR_WIDTH_RATIO
            out.append({
                "text": content,
                "world_bbox": (ix, iy, ix + w_world, iy + h_world),
                "world_height": h_world,
            })
        except Exception:
            continue
    return out


def _world_to_pixel(raw_texts: list[dict], info) -> list[dict]:
    """world bbox → pixel bbox (Y-flip 자동, dxf_bbox_to_px)."""
    items: list[dict] = []
    for t in raw_texts:
        try:
            px_bbox = dxf_bbox_to_px(t["world_bbox"], info)
            items.append({
                "text": t["text"],
                "bbox_px": list(px_bbox),  # [x1, y1, x2, y2]
                "world_bbox": list(t["world_bbox"]),
                "world_height": t["world_height"],
            })
        except Exception:
            continue
    return items


def _match_text_to_symbols(syms: list, texts: list[dict],
                           img_w: int, img_h: int) -> dict:
    """1:1 greedy nearest matching by centroid.

    distance threshold = diagonal * MATCH_THRESHOLD_RATIO.
    return {sym_id: text_str}.
    """
    matches: dict = {}
    if not syms or not texts:
        return matches
    diagonal = math.hypot(img_w, img_h) if img_w > 0 and img_h > 0 else 1e9
    thr = diagonal * MATCH_THRESHOLD_RATIO

    sym_centers = [
        ((s["bbox"][0] + s["bbox"][2]) / 2, (s["bbox"][1] + s["bbox"][3]) / 2)
        for s in syms
    ]
    txt_centers = [
        ((t["bbox_px"][0] + t["bbox_px"][2]) / 2,
         (t["bbox_px"][1] + t["bbox_px"][3]) / 2)
        for t in texts
    ]

    pairs: list[tuple[float, int, int]] = []
    for si, (cx, cy) in enumerate(sym_centers):
        for ti, (tx, ty) in enumerate(txt_centers):
            d = math.hypot(cx - tx, cy - ty)
            if d <= thr:
                pairs.append((d, si, ti))
    pairs.sort()

    sym_used = [False] * len(syms)
    txt_used = [False] * len(texts)
    for _, si, ti in pairs:
        if sym_used[si] or txt_used[ti]:
            continue
        sym_used[si] = True
        txt_used[ti] = True
        sid = syms[si].get("id")
        if sid is None:
            sid = f"sym_{si}"
        matches[sid] = texts[ti]["text"]
    return matches


def run(ctx: PipelineContext) -> None:
    print("── [m11a_text] 시작 ──")
    if ctx.doc is None or ctx.info is None:
        print("  [warn] ctx.doc / ctx.info 없음 — text extraction skip")
        ctx.texts = []
        ctx.text_symbol_matches = {}
        return

    raw = _extract_dxf_texts(ctx.doc)
    texts = _world_to_pixel(raw, ctx.info)
    matches = _match_text_to_symbols(ctx.syms or [], texts, ctx.W, ctx.H)

    ctx.texts = texts
    ctx.text_symbol_matches = matches
    print(f"  texts={len(texts)}, matched={len(matches)} / "
          f"{len(ctx.syms or [])} symbols")
