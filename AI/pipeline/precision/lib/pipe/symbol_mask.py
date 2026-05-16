"""P1 — v7 검출 bbox + M5 텍스트 bbox 으로 polyline segment 마스킹.

알고리즘 (segment 단위 처리):
- polyline 을 (P_i, P_{i+1}) segment 들로 분해
- 각 segment 를 bbox 들과 비교:
  - 양 끝점 모두 안   → drop
  - 양 끝점 모두 밖 + 교차 → bbox 진입/탈출 점 두 개 → 외부 두 segment
  - 한 점만 안     → 외부 한 segment 만 남김
  - 양 끝점 모두 밖 + 비교차 → 통과
- 여러 bbox 는 순차 적용 (각 bbox 로 segment 리스트 갱신)

Liang-Barsky 변형 — bbox 와의 교차 파라미터 t_enter, t_exit 계산.
"""
from __future__ import annotations


def _seg_box_clip(p0, p1, box):
    """선분 (p0, p1) 와 axis-aligned bbox 의 외부 부분 반환.

    Returns:
        list of (q0, q1) — bbox 외부에 있는 segment 들.
        bbox 와 무관하면 [(p0, p1)] 그대로.
        완전히 안에 있으면 [].
    """
    x1, y1, x2, y2 = box
    if x1 > x2: x1, x2 = x2, x1
    if y1 > y2: y1, y2 = y2, y1

    p0x, p0y = p0
    p1x, p1y = p1
    dx = p1x - p0x
    dy = p1y - p0y

    # Liang-Barsky t_enter, t_exit
    p = [-dx, dx, -dy, dy]
    q = [p0x - x1, x2 - p0x, p0y - y1, y2 - p0y]

    t_enter, t_exit = 0.0, 1.0
    for pi, qi in zip(p, q):
        if pi == 0:
            if qi < 0:
                # parallel & outside slab → no intersection
                return [(p0, p1)]
        else:
            t = qi / pi
            if pi < 0:
                if t > t_exit: return [(p0, p1)]
                if t > t_enter: t_enter = t
            else:
                if t < t_enter: return [(p0, p1)]
                if t < t_exit: t_exit = t

    if t_enter >= t_exit:
        # 교차 없음
        return [(p0, p1)]

    # bbox 안 구간: [t_enter, t_exit]
    out_segs = []
    if t_enter > 0:
        # 시작점 ~ t_enter
        ex = p0x + dx * t_enter
        ey = p0y + dy * t_enter
        out_segs.append((p0, (ex, ey)))
    if t_exit < 1:
        # t_exit ~ 끝점
        sx = p0x + dx * t_exit
        sy = p0y + dy * t_exit
        out_segs.append(((sx, sy), p1))
    return out_segs


def _polyline_to_segments(points):
    return list(zip(points, points[1:]))


def mask_segments(segments: list[tuple], boxes: list[tuple]) -> list[tuple]:
    """segments 를 box list 로 순차 마스킹. 각 box 로 외부만 남김."""
    cur = list(segments)
    for box in boxes:
        nxt = []
        for s0, s1 in cur:
            nxt.extend(_seg_box_clip(s0, s1, box))
        cur = nxt
    return cur


def _pt_in_sym_inner(pt, sym_boxes, margin: float = 5.0) -> bool:
    """점이 어떤 symbol bbox 의 inner (margin 들어간 영역) 에 있는지.
    bbox 의 가장자리 ≤margin 영역은 'pipe attachment 자리' 로 보고 False.
    """
    for bb in sym_boxes:
        x1, y1, x2, y2 = bb
        if x1 > x2: x1, x2 = x2, x1
        if y1 > y2: y1, y2 = y2, y1
        if x1+margin <= pt[0] <= x2-margin and y1+margin <= pt[1] <= y2-margin:
            return True
    return False


def mask_record(record: dict, boxes: list[tuple],
                sym_boxes: list[tuple] | None = None,
                extend_max_px: float = 50.0,
                inner_margin: float = 5.0) -> list[dict]:
    """LineRecord-dict 를 box 리스트로 마스킹. 결과는 0개 이상의 sub-segment dict.

    sym_boxes 가 주어지면 mask 후 추가 처리:
    - sub 1개 case 의 endpoint 를 원본 entity 양 끝까지 연장 (단 연장점이 symbol bbox
      inner_margin 안쪽에 들어가면 reject — valve 안 침범 방지).
    - 거리 > extend_max_px 면 reject — mask 가 너무 큰 영역 잘랐다는 뜻.
    → 텍스트 mask 로 인한 50-100px gap 회복 (사용자 ACV19 케이스).
    """
    pts = [tuple(p) for p in record["points_px"]]
    segs = _polyline_to_segments(pts)
    masked = mask_segments(segs, boxes)
    if not masked:
        return []

    # === A 안: sub 1개 case 의 endpoint 를 원본 끝까지 연장 ===
    # 보수: LINE entity (2 vertex) 만, gap < extend_max_px, symbol inner 침범 X.
    # zero-length sub 는 무시 (snap 으로 두 endpoint 가 같은 valve top 으로 흡착되는 경우).
    import math as _m
    valid_subs = [(a, b) for a, b in masked
                  if _m.hypot(b[0]-a[0], b[1]-a[1]) > 0.5]
    if (sym_boxes is not None and len(valid_subs) == 1
            and len(pts) == 2 and record.get("type") == "LINE"):
        s_a, s_b = valid_subs[0]
        s_a, s_b = list(s_a), list(s_b)
        src_a, src_b = pts[0], pts[-1]
        for orig in (src_a, src_b):
            if _pt_in_sym_inner(orig, sym_boxes, margin=inner_margin):
                continue  # symbol 안쪽 — 연장 X (false union 방지)
            d_a = _m.hypot(s_a[0]-orig[0], s_a[1]-orig[1])
            d_b = _m.hypot(s_b[0]-orig[0], s_b[1]-orig[1])
            d_min = min(d_a, d_b)
            if d_min > extend_max_px or d_min <= 0.5:
                continue  # 잘린 거 너무 큼 또는 이미 거의 일치
            if d_a < d_b:
                s_a = list(orig)
            else:
                s_b = list(orig)
        masked = [(tuple(s_a), tuple(s_b))]  # zero-length 제거 + 연장된 sub 만

    out = []
    for i, (a, b) in enumerate(masked):
        out.append({
            "src_entity_id": record["entity_id"],
            "src_type": record["type"],
            "layer": record["layer"],
            "linetype": record["linetype"],
            "color": record["color"],
            "lineweight": record["lineweight"],
            "points_px": [[round(a[0], 1), round(a[1], 1)],
                          [round(b[0], 1), round(b[1], 1)]],
            "sub_id": i,
        })
    return out
