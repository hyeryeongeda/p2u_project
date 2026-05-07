"""P0 — DXF 의 line geometry entity 전수 dump.

LINE, LWPOLYLINE, POLYLINE, ARC, CIRCLE 을 한 형식으로 통일해 dict 리스트 반환.
이후 phase (filter / mask / chain) 의 입력.

좌표는 두 가지 같이 보존:
  - dxf:    원본 DXF world 좌표 (벡터 정확도)
  - px:     symbol_detect 의 dxf_render meta 로 변환한 픽셀 좌표

각 entity 에 layer / linetype / lineweight / color 메타도 같이 — 후속 단계에서 필터 단서.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import ezdxf

# symbol_detect 의 좌표 변환 함수 재사용. exec_v1 에선 config.py 가 _pkg/sd 를 sys.path 에 추가.
from dxf_render import FullRenderInfo, dxf_point_to_px  # noqa: E402


@dataclass
class LineRecord:
    """통일된 line geometry 표현."""
    entity_id: int
    type: str           # "LINE" | "LWPOLYLINE" | "POLYLINE" | "ARC" | "CIRCLE"
    layer: str
    linetype: str
    lineweight: int     # -1 = BYLAYER, -2 = BYBLOCK
    color: int          # ACI color
    closed: bool
    in_block: bool      # block instance 내부 entity 여부
    points_dxf: list[tuple[float, float]]   # (x, y) sequence
    points_px: list[tuple[int, int]]        # 픽셀 변환

    def to_dict(self) -> dict:
        return {
            "entity_id": self.entity_id,
            "type": self.type,
            "layer": self.layer,
            "linetype": self.linetype,
            "lineweight": self.lineweight,
            "color": self.color,
            "closed": self.closed,
            "in_block": self.in_block,
            "points_dxf": [list(p) for p in self.points_dxf],
            "points_px": [list(p) for p in self.points_px],
        }


def _dxf_to_px(pt, info: FullRenderInfo) -> tuple[int, int]:
    px, py = dxf_point_to_px(pt[0], pt[1], info)
    return int(round(px)), int(round(py))


def _arc_to_polyline(center, radius, start_angle_deg, end_angle_deg, n_segments: int = 16):
    """ARC 를 polyline 으로 샘플링 (각 segment 단위로 후속 처리 일관성)."""
    import math
    a0 = math.radians(start_angle_deg)
    a1 = math.radians(end_angle_deg)
    if a1 < a0:
        a1 += 2 * math.pi
    pts = []
    for i in range(n_segments + 1):
        t = i / n_segments
        a = a0 + (a1 - a0) * t
        x = center[0] + radius * math.cos(a)
        y = center[1] + radius * math.sin(a)
        pts.append((x, y))
    return pts


def _circle_to_polyline(center, radius, n_segments: int = 24):
    import math
    pts = []
    for i in range(n_segments + 1):
        a = 2 * math.pi * i / n_segments
        pts.append((center[0] + radius * math.cos(a),
                    center[1] + radius * math.sin(a)))
    return pts


def collect_lines(dxf_path: Path, info: FullRenderInfo,
                  arc_as_jump: bool = True,
                  arc_mode: str | None = None) -> list[LineRecord]:
    """DXF 의 모든 line-like entity 를 수집해 LineRecord 리스트로.

    Args:
        arc_as_jump: 호환용 (True 면 arc_mode='jump' 와 동일).
        arc_mode: 'jump' (default, 양 끝점만 사용), 'polyline' (16-sample),
            'drop' (ARC 제거). 지정 시 arc_as_jump 무시.
    """
    if arc_mode is None:
        arc_mode = "jump" if arc_as_jump else "polyline"
    assert arc_mode in {"jump", "polyline", "drop"}
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    out: list[LineRecord] = []
    eid = 0

    def _push(t, layer, linetype, lw, color, closed, in_block, pts_dxf):
        nonlocal eid
        if len(pts_dxf) < 2:
            return
        pts_px = [_dxf_to_px(p, info) for p in pts_dxf]
        out.append(LineRecord(
            entity_id=eid, type=t, layer=layer, linetype=linetype,
            lineweight=lw, color=color, closed=closed, in_block=in_block,
            points_dxf=[(float(p[0]), float(p[1])) for p in pts_dxf],
            points_px=pts_px,
        ))
        eid += 1

    def _meta(e):
        return (
            getattr(e.dxf, "layer", "0"),
            getattr(e.dxf, "linetype", "BYLAYER"),
            int(getattr(e.dxf, "lineweight", -1) or -1),
            int(getattr(e.dxf, "color", 256)),
        )

    def _walk(entities, in_block: bool):
        nonlocal eid
        for e in entities:
            t = e.dxftype()
            layer, linetype, lw, color = _meta(e)

            if t == "LINE":
                _push("LINE", layer, linetype, lw, color, False, in_block,
                      [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)])
            elif t == "LWPOLYLINE":
                pts = [(p[0], p[1]) for p in e.get_points("xy")]
                _push("LWPOLYLINE", layer, linetype, lw, color,
                      bool(getattr(e, "closed", False)), in_block, pts)
            elif t == "POLYLINE":
                pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
                _push("POLYLINE", layer, linetype, lw, color,
                      bool(getattr(e.dxf, "flags", 0) & 1), in_block, pts)
            elif t == "ARC":
                if arc_mode == "drop":
                    continue  # cross-over marker 가정 — 완전 제거 (양 끝점 연결 안 함)
                if arc_mode == "jump":
                    # §F7 — cross-over jump: 양 끝점 잇는 직선 1개로 단순화.
                    import math as _m
                    cx, cy = e.dxf.center.x, e.dxf.center.y
                    r = e.dxf.radius
                    a0 = _m.radians(e.dxf.start_angle)
                    a1 = _m.radians(e.dxf.end_angle)
                    pts = [(cx + r * _m.cos(a0), cy + r * _m.sin(a0)),
                           (cx + r * _m.cos(a1), cy + r * _m.sin(a1))]
                else:  # polyline
                    pts = _arc_to_polyline(
                        (e.dxf.center.x, e.dxf.center.y),
                        e.dxf.radius, e.dxf.start_angle, e.dxf.end_angle,
                    )
                _push("ARC", layer, linetype, lw, color, False, in_block, pts)
            elif t == "CIRCLE":
                pts = _circle_to_polyline((e.dxf.center.x, e.dxf.center.y),
                                          e.dxf.radius)
                _push("CIRCLE", layer, linetype, lw, color, True, in_block, pts)
            elif t == "INSERT":
                # block 내부 entity 도 dump (in_block=True 마킹) — A11 필터에 활용
                try:
                    block = doc.blocks.get(e.dxf.name)
                    if block is not None:
                        # NOTE: insert 의 위치/회전은 미반영 (raw geometry 만).
                        # 후속 phase 에서 in_block=True 는 보통 drop 하므로 여기선 단순 walk.
                        _walk(block, in_block=True)
                except Exception:
                    pass
            # DIMENSION / LEADER / TEXT / MTEXT / HATCH 는 P0 에선 제외 (line geometry 아님)

    _walk(msp, in_block=False)
    return out


def stats(records: list[LineRecord]) -> dict:
    """layer / linetype / type 분포 통계."""
    from collections import Counter
    layers = Counter(r.layer for r in records)
    linetypes = Counter(r.linetype for r in records)
    types = Counter(r.type for r in records)
    in_block = sum(1 for r in records if r.in_block)
    return {
        "n_total": len(records),
        "n_in_block": in_block,
        "n_free": len(records) - in_block,
        "by_type": dict(types),
        "by_layer": dict(layers.most_common()),
        "by_linetype": dict(linetypes.most_common()),
    }
