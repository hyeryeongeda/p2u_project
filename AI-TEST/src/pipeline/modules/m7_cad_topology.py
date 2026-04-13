"""
M7-CAD. 연결성 해석 모듈 (포트-배관 스냅 기반)
- 블록 정의에서 포트 좌표 추출
- INSERT의 scale/rotation 적용 → 월드 좌표 포트
- 배관 끝점 ↔ 심볼 포트 스냅
- NetworkX 그래프 조립
"""
import math
import networkx as nx


def _extract_block_ports(block):
    """블록 정의에서 포트 후보 좌표 추출 (경계 LINE 끝점 휴리스틱)"""
    entities = block.get("entities", [])
    base = block.get("base_point", {"x": 0, "y": 0})

    if not entities:
        return []

    # 모든 LINE 끝점 수집
    all_points = []
    for ent in entities:
        if ent["type"] == "LINE":
            all_points.append((ent["start"]["x"] - base["x"], ent["start"]["y"] - base["y"]))
            all_points.append((ent["end"]["x"] - base["x"], ent["end"]["y"] - base["y"]))

    if not all_points:
        return []

    # 블록 범위 계산
    xs = [p[0] for p in all_points]
    ys = [p[1] for p in all_points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    w = max_x - min_x
    h = max_y - min_y

    if w < 0.01 and h < 0.01:
        return []

    # 경계에 가까운 점들을 포트로 선정 (범위의 10% 이내)
    threshold = max(w, h) * 0.15
    ports = set()
    for px, py in all_points:
        at_boundary = (
            abs(px - min_x) < threshold or
            abs(px - max_x) < threshold or
            abs(py - min_y) < threshold or
            abs(py - max_y) < threshold
        )
        if at_boundary:
            ports.add((round(px, 4), round(py, 4)))

    return list(ports)


def _transform_port(port, insert):
    """포트의 로컬 좌표를 월드 좌표로 변환 (scale + rotation + translate)"""
    lx, ly = port
    sx = insert.get("xscale", 1.0) if isinstance(insert, dict) else 1.0
    sy = insert.get("yscale", 1.0) if isinstance(insert, dict) else 1.0
    rot = math.radians(insert.get("rotation", 0.0) if isinstance(insert, dict) else 0.0)

    # 스케일
    lx *= sx
    ly *= sy

    # 회전
    cos_r, sin_r = math.cos(rot), math.sin(rot)
    wx = lx * cos_r - ly * sin_r
    wy = lx * sin_r + ly * cos_r

    # 이동
    pos = insert["position"] if isinstance(insert, dict) else {"x": 0, "y": 0}
    return (wx + pos["x"], wy + pos["y"])


def _snap_endpoint_to_port(point, symbol_ports, tolerance):
    """배관 끝점에 가장 가까운 심볼 포트를 찾는다.
    Returns: (symbol_id, distance) 또는 (None, inf)
    """
    px, py = point["x"], point["y"]
    best_id = None
    best_dist = float("inf")

    for sym_id, ports in symbol_ports.items():
        for port_x, port_y in ports:
            d = math.hypot(px - port_x, py - port_y)
            if d < best_dist:
                best_dist = d
                best_id = sym_id

    if best_dist <= tolerance:
        return best_id, best_dist
    return None, best_dist


def _snap_endpoint_to_center(point, symbols, tolerance):
    """포트 정보 없을 때 심볼 중심점 기반 폴백 스냅"""
    px, py = point["x"], point["y"]
    best_id = None
    best_dist = float("inf")

    for sym in symbols:
        cx, cy = sym["center"]["x"], sym["center"]["y"]
        d = math.hypot(px - cx, py - cy)
        if d < best_dist:
            best_dist = d
            best_id = sym["id"]

    if best_dist <= tolerance:
        return best_id
    return None


def _point_in_bbox(px, py, bbox, margin=2.0):
    """점이 bbox 영역 내에 있는지 확인 (margin 포함)"""
    return (bbox["x"] - margin <= px <= bbox["x"] + bbox["width"] + margin and
            bbox["y"] - margin <= py <= bbox["y"] + bbox["height"] + margin)


def _line_passes_through_bbox(start, end, bbox, margin=2.0):
    """선분이 bbox를 관통하는지 확인 (Liang-Barsky 알고리즘, O(1) 정확 판정)"""
    x1, y1 = start["x"], start["y"]
    x2, y2 = end["x"], end["y"]
    bx1 = bbox["x"] - margin
    by1 = bbox["y"] - margin
    bx2 = bbox["x"] + bbox["width"] + margin
    by2 = bbox["y"] + bbox["height"] + margin

    dx = x2 - x1
    dy = y2 - y1
    p = [-dx, dx, -dy, dy]
    q = [x1 - bx1, bx2 - x1, y1 - by1, by2 - y1]
    t0, t1 = 0.0, 1.0

    for pi, qi in zip(p, q):
        if abs(pi) < 1e-10:
            if qi < 0:
                return False
        else:
            t = qi / pi
            if pi < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        if t0 > t1:
            return False

    return True


def _find_passthrough_symbols(pipe, symbols, from_id, to_id):
    """배관이 관통하는 중간 심볼을 찾는다 (from/to 제외)"""
    result = []
    for sym in symbols:
        if sym["id"] in (from_id, to_id):
            continue
        if _line_passes_through_bbox(pipe["start"], pipe["end"], sym["bbox"]):
            result.append(sym["id"])
    return result


def build_cad_topology(symbols, pipes, texts, blocks, snap_tolerance=3.0):
    """
    포트-배관 스냅 기반 연결성 그래프를 구축한다.

    Args:
        symbols: m4_cad_symbol의 심볼 리스트
        pipes: m5_cad_pipe의 배관 리스트
        texts: m6_cad_text의 텍스트 리스트
        blocks: m2_cad_parse의 blocks dict
        snap_tolerance: 포트 스냅 허용 거리 (CAD 단위)

    Returns:
        G: NetworkX Graph
        connections: 연결 리스트 [{from, to, via}]
        stats: 토폴로지 통계
    """
    G = nx.Graph()

    # 1. 심볼 노드 추가
    for sym in symbols:
        # ATTRIB에서 태그 추출
        tag = None
        for txt in texts:
            if txt.get("mapped_to") == sym["id"]:
                tag = txt["content"]
                break

        G.add_node(sym["id"], **{
            "cls": sym["class"],
            "confidence": sym["confidence"],
            "center": sym["center"],
            "tag": tag,
        })

        if tag:
            sym["tag"] = tag

    # 2. 블록별 포트 좌표 추출 + 월드 좌표 변환
    symbol_ports = {}
    port_found_count = 0

    for sym in symbols:
        block = blocks.get(sym["block_name"])
        if block is None:
            continue

        local_ports = _extract_block_ports(block)
        if local_ports:
            # INSERT 변환 정보
            ins_data = {
                "position": sym["center"],
                "xscale": sym.get("xscale", 1.0),
                "yscale": sym.get("yscale", 1.0),
                "rotation": sym.get("rotation", 0.0),
            }
            world_ports = [_transform_port(p, ins_data) for p in local_ports]
            symbol_ports[sym["id"]] = world_ports
            port_found_count += 1

    # 3. 배관 끝점 → 심볼 포트 스냅 + 중간 관통 심볼 탐지
    connections = []
    edges_added = 0
    center_tolerance = snap_tolerance * 5  # 중심점 폴백은 더 넓은 허용치
    passthrough_edges = 0

    for pipe in pipes:
        from_id = None
        to_id = None

        if symbol_ports:
            from_id, _ = _snap_endpoint_to_port(pipe["start"], symbol_ports, snap_tolerance)
            to_id, _ = _snap_endpoint_to_port(pipe["end"], symbol_ports, snap_tolerance)

        # 포트 스냅 실패 시 중심점 폴백
        if from_id is None:
            from_id = _snap_endpoint_to_center(pipe["start"], symbols, center_tolerance)
        if to_id is None:
            to_id = _snap_endpoint_to_center(pipe["end"], symbols, center_tolerance)

        # 3.5 중간 관통 심볼 탐지: 배관이 심볼 bbox를 통과하면 연결 추가
        mid_syms = _find_passthrough_symbols(pipe, symbols, from_id, to_id)

        pipe["connected_from"] = from_id
        pipe["connected_to"] = to_id

        # 관통 심볼이 있으면 체인 연결: from → mid1 → mid2 → ... → to
        chain = []
        if from_id:
            chain.append(from_id)
        chain.extend(mid_syms)
        if to_id:
            chain.append(to_id)

        for j in range(len(chain) - 1):
            a, b = chain[j], chain[j + 1]
            if a != b and not G.has_edge(a, b):
                G.add_edge(a, b, pipe_id=pipe["id"])
                connections.append({"from": a, "to": b, "via": pipe["id"]})
                edges_added += 1
                if j > 0 or len(mid_syms) > 0:
                    passthrough_edges += 1

    # 4. 텍스트→심볼 매핑 (ATTRIB이 아닌 독립 TEXT/MTEXT)
    text_mapped = 0
    for txt in texts:
        if txt.get("mapped_to"):
            text_mapped += 1
            continue
        # 가장 가까운 심볼 찾기
        best_sym = None
        best_dist = float("inf")
        tx, ty = txt["center"]["x"], txt["center"]["y"]
        for sym in symbols:
            cx, cy = sym["center"]["x"], sym["center"]["y"]
            d = math.hypot(tx - cx, ty - cy)
            if d < best_dist:
                best_dist = d
                best_sym = sym["id"]

        if best_sym and best_dist <= center_tolerance:
            txt["mapped_to"] = best_sym
            text_mapped += 1
            # 태그 업데이트
            if txt.get("tag_type") and best_sym in G:
                existing_tag = G.nodes[best_sym].get("tag")
                if not existing_tag:
                    G.nodes[best_sym]["tag"] = txt["content"]
                    for sym in symbols:
                        if sym["id"] == best_sym:
                            sym["tag"] = txt["content"]
                            break

    isolated = sum(1 for n in G.nodes if G.degree(n) == 0)

    stats = {
        "num_nodes": G.number_of_nodes(),
        "num_edges": G.number_of_edges(),
        "edges_added_from_pipes": edges_added,
        "passthrough_edges": passthrough_edges,
        "isolated_symbols": isolated,
        "symbols_with_ports": port_found_count,
        "text_mapped_to_symbols": text_mapped,
        "text_unmapped": len(texts) - text_mapped,
        "snap_tolerance": snap_tolerance,
    }

    return G, connections, stats
