"""DXF → 1~3층 심볼 분류기 (self-contained).

inference/core/classify_symbols.py 의 이식본. 함수/클래스 시그니처 동일.

  Layer 1: INSERT 단독
  Layer 2: closed 4-pt LWPOLYLINE + 내부 TEXT (FT/PT 박스 등)
  Layer 3: Layer 1 중 주변에 orphan LINE extension 이 붙은 것 (FP 많음 — with_l3=False 권장)

Usage:
    from lib.dxf_classify import classify
    result = classify(Path("some.dxf"), with_l3=False)
    for sym in result.symbols:
        print(sym.layer, sym.class_hint, sym.bbox)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from collections import Counter

import ezdxf
from ezdxf import bbox as ezbbox


# ── 데이터 모델 ──────────────────────────────────────

@dataclass
class SymbolInstance:
    id: str
    layer: int                    # 1 | 2 | 3
    bbox: tuple                   # (xmin, ymin, xmax, ymax) DXF world
    inserts: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    lwpolylines: list = field(default_factory=list)
    class_hint: str = ""

    @property
    def center(self):
        return ((self.bbox[0] + self.bbox[2]) / 2,
                (self.bbox[1] + self.bbox[3]) / 2)

    @property
    def size(self):
        return (self.bbox[2] - self.bbox[0], self.bbox[3] - self.bbox[1])

    def to_dict(self) -> dict:
        cx, cy = self.center
        w, h = self.size
        return {
            "id": self.id,
            "layer": self.layer,
            "bbox": {"xmin": self.bbox[0], "ymin": self.bbox[1],
                     "xmax": self.bbox[2], "ymax": self.bbox[3],
                     "width": w, "height": h},
            "center": {"x": cx, "y": cy},
            "class_hint": self.class_hint,
            "inserts": self.inserts,
            "lines": self.lines,
            "texts": self.texts,
            "lwpolylines": self.lwpolylines,
        }


@dataclass
class ClassifyResult:
    symbols: list[SymbolInstance]
    residuals: list[dict]
    stats: dict

    def to_dict(self) -> dict:
        return {
            "symbols": [s.to_dict() for s in self.symbols],
            "residuals": self.residuals,
            "stats": self.stats,
        }


# ── 헬퍼 ──────────────────────────────────────────

def _entity_ref(e) -> dict:
    out = {"handle": e.dxf.handle, "type": e.dxftype(), "layer": e.dxf.layer}
    t = e.dxftype()
    try:
        if t == "INSERT":
            out["name"] = e.dxf.name
            out["insert"] = [e.dxf.insert.x, e.dxf.insert.y]
            out["rotation"] = getattr(e.dxf, "rotation", 0.0)
        elif t == "LINE":
            out["start"] = [e.dxf.start.x, e.dxf.start.y]
            out["end"] = [e.dxf.end.x, e.dxf.end.y]
        elif t == "LWPOLYLINE":
            out["points"] = [(p[0], p[1]) for p in e.get_points()]
            out["closed"] = e.closed
        elif t == "TEXT":
            out["text"] = e.dxf.text
            out["insert"] = [e.dxf.insert.x, e.dxf.insert.y]
        elif t == "MTEXT":
            out["text"] = e.text
            out["insert"] = [e.dxf.insert.x, e.dxf.insert.y]
        elif t == "CIRCLE":
            out["center"] = [e.dxf.center.x, e.dxf.center.y]
            out["radius"] = e.dxf.radius
    except Exception:
        pass
    return out


def _insert_bbox(insert) -> tuple | None:
    try:
        box = ezbbox.extents([insert])
        if box is None or not box.has_data:
            return None
        return (box.extmin.x, box.extmin.y, box.extmax.x, box.extmax.y)
    except Exception:
        return None


def _expand(bb, m):
    return (bb[0] - m, bb[1] - m, bb[2] + m, bb[3] + m)


def _contains_point(bb, x, y):
    return bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3]


def _union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _line_bb(line):
    sx, sy = line.dxf.start.x, line.dxf.start.y
    ex, ey = line.dxf.end.x, line.dxf.end.y
    return (min(sx, ex), min(sy, ey), max(sx, ex), max(sy, ey))


# ── 층별 탐지 ──────────────────────────────────────

def _auto_detect_l2_layers(msp, min_count: int = 3) -> set:
    counts = Counter()
    for p in msp.query("LWPOLYLINE"):
        if not p.closed:
            continue
        pts = list(p.get_points())
        if len(pts) == 4:
            counts[p.dxf.layer] += 1
    return {l for l, c in counts.items() if c >= min_count}


def _detect_layer2(msp, claimed: set, l2_layers: set | None = None) -> list[SymbolInstance]:
    if l2_layers is None:
        l2_layers = _auto_detect_l2_layers(msp)
    symbols = []
    all_texts = list(msp.query("TEXT")) + list(msp.query("MTEXT"))

    for poly in msp.query("LWPOLYLINE"):
        if not poly.closed:
            continue
        pts = list(poly.get_points())
        if len(pts) != 4:
            continue
        if poly.dxf.layer not in l2_layers:
            continue

        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bb = (min(xs), min(ys), max(xs), max(ys))
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w < 1 or h < 1 or w > 20 or h > 20:
            continue

        contained = []
        for t in all_texts:
            if t.dxf.handle in claimed:
                continue
            tx, ty = t.dxf.insert.x, t.dxf.insert.y
            if _contains_point(bb, tx, ty):
                contained.append(t)
        if not (1 <= len(contained) <= 3):
            continue

        rep = min(contained, key=lambda t:
                  len(t.dxf.text if t.dxftype() == "TEXT" else t.text))
        hint = (rep.dxf.text if rep.dxftype() == "TEXT" else rep.text).strip()

        sym = SymbolInstance(
            id=f"L2_{poly.dxf.handle}",
            layer=2, bbox=bb,
            lwpolylines=[_entity_ref(poly)],
            texts=[_entity_ref(t) for t in contained],
            class_hint=hint,
        )
        claimed.add(poly.dxf.handle)
        for t in contained:
            claimed.add(t.dxf.handle)
        symbols.append(sym)
    return symbols


def _detect_layer1(msp, claimed: set) -> list[SymbolInstance]:
    symbols = []
    for ins in msp.query("INSERT"):
        if ins.dxf.handle in claimed:
            continue
        bb = _insert_bbox(ins)
        if bb is None:
            ix, iy = ins.dxf.insert.x, ins.dxf.insert.y
            bb = (ix - 2, iy - 2, ix + 2, iy + 2)
        sym = SymbolInstance(
            id=f"L1_{ins.dxf.handle}",
            layer=1, bbox=bb,
            inserts=[_entity_ref(ins)],
            class_hint=ins.dxf.name,
        )
        claimed.add(ins.dxf.handle)
        symbols.append(sym)
    return symbols


def _upgrade_to_layer3(symbols: list[SymbolInstance], msp, claimed: set,
                       margin: float, max_sym_size: float = 50.0) -> int:
    all_lines = list(msp.query("LINE"))
    upgraded = 0
    candidates = [s for s in symbols if s.layer == 1]
    candidates.sort(key=lambda s: (s.bbox[2] - s.bbox[0]) * (s.bbox[3] - s.bbox[1]))

    for sym in candidates:
        w = sym.bbox[2] - sym.bbox[0]
        h = sym.bbox[3] - sym.bbox[1]
        if w > max_sym_size or h > max_sym_size:
            continue
        expanded = _expand(sym.bbox, margin)
        attached = []
        for line in all_lines:
            if line.dxf.handle in claimed:
                continue
            sx, sy = line.dxf.start.x, line.dxf.start.y
            ex, ey = line.dxf.end.x, line.dxf.end.y
            if _contains_point(expanded, sx, sy) or _contains_point(expanded, ex, ey):
                attached.append(line)
        if attached:
            sym.layer = 3
            sym.id = f"L3_{sym.inserts[0]['handle']}"
            sym.lines = [_entity_ref(l) for l in attached]
            sym.bbox = _union([sym.bbox] + [_line_bb(l) for l in attached])
            for l in attached:
                claimed.add(l.dxf.handle)
            upgraded += 1
    return upgraded


def _collect_residuals(msp, claimed: set) -> list[dict]:
    out = []
    for e in msp:
        if e.dxf.handle in claimed:
            continue
        out.append(_entity_ref(e))
    return out


# ── 공개 API ──────────────────────────────────────

def classify(dxf_path: Path, margin: float = 5.0,
             with_l3: bool = True) -> ClassifyResult:
    """DXF → (L1, L2, [L3]) 심볼 + 잔여 엔티티.

    with_l3=False 권장 — naive L3 휴리스틱은 false positive 가 많음.
    """
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    claimed: set = set()
    symbols: list[SymbolInstance] = []

    symbols.extend(_detect_layer2(msp, claimed))
    symbols.extend(_detect_layer1(msp, claimed))
    if with_l3:
        _upgrade_to_layer3(symbols, msp, claimed, margin)

    residuals = _collect_residuals(msp, claimed)
    by_layer = Counter(s.layer for s in symbols)
    total = sum(1 for _ in msp)
    stats = {
        "layer1": by_layer.get(1, 0),
        "layer2": by_layer.get(2, 0),
        "layer3": by_layer.get(3, 0),
        "total_symbols": len(symbols),
        "residuals": len(residuals),
        "total_entities": total,
        "claimed_entities": len(claimed),
        "coverage": len(claimed) / total if total else 0.0,
        "margin": margin,
    }
    return ClassifyResult(symbols=symbols, residuals=residuals, stats=stats)
