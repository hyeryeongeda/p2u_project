"""
M7. Topology 분석 모듈 (Mockup)
- 방식: NetworkX 규칙 기반 (Relationformer 등 AI는 제외)
- 심볼 bbox 근접 판정으로 배관-심볼 연결
"""
import math
import networkx as nx


def _distance(p1, p2):
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


def _find_symbol_at_point(symbols, x, y, buffer=15):
    """
    (x, y) 좌표가 어느 심볼의 bbox(+buffer) 안에 있는지 찾는다.
    """
    candidates = []
    for sym in symbols:
        bb = sym["bbox"]
        if (bb["x"] - buffer <= x <= bb["x"] + bb["width"] + buffer and
                bb["y"] - buffer <= y <= bb["y"] + bb["height"] + buffer):
            cx, cy = sym["center"]["x"], sym["center"]["y"]
            dist = _distance((x, y), (cx, cy))
            candidates.append((dist, sym["id"]))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][1]


def build_topology(symbols, pipes, texts,
                   text_map_threshold=80, pipe_buffer=15):
    """
    심볼·배관·텍스트를 종합하여 그래프를 구성한다.

    Args:
        symbols: M4 결과
        pipes: M5 결과
        texts: M6 결과

    Returns:
        graph: networkx.Graph
        connections: 연결 정보 리스트
        stats: 통계
    """
    G = nx.Graph()

    # 1. 심볼을 노드로 추가
    for sym in symbols:
        G.add_node(sym["id"],
                   cls=sym["class"],
                   confidence=sym["confidence"],
                   center=sym["center"])

    # 2. 텍스트를 가장 가까운 심볼에 매핑
    text_mapped = 0
    for txt in texts:
        if not symbols:
            break
        tx = txt["center"]["x"]
        ty = txt["center"]["y"]
        best_sym = None
        best_dist = float("inf")
        for sym in symbols:
            cx, cy = sym["center"]["x"], sym["center"]["y"]
            d = _distance((tx, ty), (cx, cy))
            if d < best_dist:
                best_dist = d
                best_sym = sym
        if best_sym and best_dist < text_map_threshold:
            txt["mapped_to"] = best_sym["id"]
            # 태그 패턴이면 우선 반영
            if txt.get("tag_type") and "tag" not in G.nodes[best_sym["id"]]:
                G.nodes[best_sym["id"]]["tag"] = txt["content"]
            text_mapped += 1
        else:
            txt["mapped_to"] = None

    # 3. 배관 끝점을 심볼에 매핑 → 엣지 생성
    connections = []
    edges_added = 0
    for pipe in pipes:
        sx, sy = pipe["start"]["x"], pipe["start"]["y"]
        ex, ey = pipe["end"]["x"], pipe["end"]["y"]

        sym_start = _find_symbol_at_point(symbols, sx, sy, buffer=pipe_buffer)
        sym_end = _find_symbol_at_point(symbols, ex, ey, buffer=pipe_buffer)

        pipe["connected_from"] = sym_start
        pipe["connected_to"] = sym_end

        if sym_start and sym_end and sym_start != sym_end:
            G.add_edge(sym_start, sym_end, pipe_id=pipe["id"])
            connections.append({
                "from": sym_start,
                "to": sym_end,
                "via": pipe["id"],
            })
            edges_added += 1

    # 4. 연결성 지표
    isolated_nodes = [n for n in G.nodes if G.degree(n) == 0]

    stats = {
        "num_nodes": G.number_of_nodes(),
        "num_edges": G.number_of_edges(),
        "edges_added_from_pipes": edges_added,
        "isolated_symbols": len(isolated_nodes),
        "text_mapped_to_symbols": text_mapped,
        "text_unmapped": len(texts) - text_mapped,
    }
    return G, connections, stats
