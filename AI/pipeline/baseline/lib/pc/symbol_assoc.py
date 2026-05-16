"""P3 — pipe segment endpoint 를 인근 심볼 bbox 와 NN 매칭 → graph.

D1 단순 모드: bbox 외곽선까지의 거리.
D2 정밀 모드: class_aware_ports 의 port 위치까지 거리. class confidence 낮으면 fallback.
"""
from __future__ import annotations

import math


def _point_to_box_dist(p, box) -> float:
    """점 p 와 axis-aligned bbox 의 최소 거리. 점이 bbox 내부면 0."""
    x, y = p
    x1, y1, x2, y2 = box
    if x1 > x2: x1, x2 = x2, x1
    if y1 > y2: y1, y2 = y2, y1
    dx = max(x1 - x, 0, x - x2)
    dy = max(y1 - y, 0, y - y2)
    return math.hypot(dx, dy)


def _nearest_symbol_box(p, symbols) -> tuple[int, float]:
    """점 p 와 가장 가까운 symbol idx + bbox 거리 (D1 mode)."""
    best_i, best_d = -1, float("inf")
    for i, b in enumerate(symbols):
        d = _point_to_box_dist(p, b)
        if d < best_d:
            best_d = d
            best_i = i
    return best_i, best_d


_nearest_symbol = _nearest_symbol_box  # 호환 alias


def _nearest_symbol_port(p, symbols, ports_per_sym):
    """점 p 와 가장 가까운 (symbol, port) idx + 거리 (D2 mode)."""
    best_i, best_port, best_d = -1, None, float("inf")
    for i, plist in enumerate(ports_per_sym):
        for port_name, (px, py) in plist:
            d = math.hypot(p[0] - px, p[1] - py)
            if d < best_d:
                best_d = d
                best_i = i
                best_port = port_name
    return best_i, best_port, best_d


def _is_near_boundary(p, image_size, margin_px=80) -> bool:
    """점이 이미지 가장자리 margin 안에 있는가."""
    w, h = image_size
    x, y = p
    return x < margin_px or x > w - margin_px or y < margin_px or y > h - margin_px


def associate(polylines: list[dict], symbols: list[list[float]],
              tolerance_px: float = 20.0,
              symbol_classes: list[str | None] | None = None,
              symbol_class_conf: list[float] | None = None,
              class_conf_threshold: float = 0.5,
              image_size: tuple[int, int] | None = None,
              boundary_margin_px: float = 80.0) -> dict:
    """polylines 의 endpoint 를 심볼 bbox 와 NN 매칭.

    Returns:
        {
          "edges": [{pipe_id, from_symbol, from_dist, to_symbol, to_dist}, ...]
                   심볼이 None 면 dangling
          "stats": {n_pipes, n_connected_both, n_one_dangling, n_both_dangling, ...}
        }
    """
    # D2 mode: class 별 port 위치 미리 계산
    use_ports = symbol_classes is not None
    ports_per_sym: list = []
    if use_ports:
        from symbol_ports import bbox_4ports, class_aware_ports  # type: ignore
        for i, b in enumerate(symbols):
            cls = symbol_classes[i] if i < len(symbol_classes) else None
            conf = (symbol_class_conf[i] if symbol_class_conf and i < len(symbol_class_conf) else 1.0)
            if cls is None or conf < class_conf_threshold:
                ports_per_sym.append(bbox_4ports(b))
            else:
                ports_per_sym.append(class_aware_ports(b, cls))

    edges = []
    stat = {
        "n_pipes": len(polylines),
        "n_both_connected": 0,
        "n_one_dangling": 0,
        "n_one_dangling_boundary": 0,    # 한쪽이 도면 가장자리
        "n_both_dangling": 0,
        "n_both_dangling_boundary": 0,   # 양쪽 가장자리 (외부 흐름)
        "n_self_loop": 0,
    }
    for i, p in enumerate(polylines):
        # polyline 의 양 끝 (chain 후엔 points_px 가 multi-point 가능)
        a = p["points_px"][0]
        b = p["points_px"][-1]
        if use_ports:
            ai, a_port, ad = _nearest_symbol_port(a, symbols, ports_per_sym)
            bi, b_port, bd = _nearest_symbol_port(b, symbols, ports_per_sym)
        else:
            ai, ad = _nearest_symbol_box(a, symbols)
            bi, bd = _nearest_symbol_box(b, symbols)
            a_port = b_port = None
        from_sym = ai if ad <= tolerance_px else None
        to_sym = bi if bd <= tolerance_px else None

        a_on_boundary = (image_size is not None
                         and from_sym is None
                         and _is_near_boundary(a, image_size, boundary_margin_px))
        b_on_boundary = (image_size is not None
                         and to_sym is None
                         and _is_near_boundary(b, image_size, boundary_margin_px))

        if from_sym is not None and to_sym is not None:
            if from_sym == to_sym:
                stat["n_self_loop"] += 1
            else:
                stat["n_both_connected"] += 1
        elif from_sym is None and to_sym is None:
            stat["n_both_dangling"] += 1
            if a_on_boundary and b_on_boundary:
                stat["n_both_dangling_boundary"] += 1
        else:
            stat["n_one_dangling"] += 1
            if a_on_boundary or b_on_boundary:
                stat["n_one_dangling_boundary"] += 1

        edges.append({
            "pipe_id": i,
            "endpoint_a": a, "from_symbol": from_sym, "from_port": a_port, "from_dist": round(ad, 1),
            "endpoint_b": b, "to_symbol": to_sym,     "to_port":   b_port, "to_dist":   round(bd, 1),
            "a_boundary": a_on_boundary, "b_boundary": b_on_boundary,
        })

    return {"edges": edges, "stats": stat}
