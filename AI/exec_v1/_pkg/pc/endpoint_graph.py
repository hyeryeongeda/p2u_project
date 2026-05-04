"""P2 — segment endpoint 체이닝 / corner 복원 / junction 식별.

흐름:
  1. 모든 segment 의 endpoint 좌표를 grid bucket 으로 묶어 (≈KDTree 대용)
     ε 이내 끼리 같은 node id 부여.
  2. 각 node 의 degree 계산.
     - degree=2 (corner): 양쪽 segment 를 합쳐 polyline 으로 chain
     - degree=1 (open end): polyline 끝
     - degree≥3 (junction): T/cross/branch — polyline 분기점
  3. dedupe (A10): 두 segment 가 같은 endpoint pair 를 가지면 중복 → 하나만 유지.
"""
from __future__ import annotations

import math
from collections import defaultdict


def _grid_key(p, eps: float):
    return (round(p[0] / eps), round(p[1] / eps))


def _build_node_index(endpoints: list[tuple[float, float]], eps: float) -> list[int]:
    """endpoint 목록 → 같은 node id 리스트 (인덱스별 node_id).

    grid bucket + 이웃 9-cell 검색으로 ε 이내 endpoint 끼리 같은 id.
    """
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    node_id = [-1] * len(endpoints)
    next_id = 0
    eps2 = eps * eps

    for i, p in enumerate(endpoints):
        gx, gy = _grid_key(p, eps)
        # 이웃 9 cell 의 endpoint 들과 비교
        found = -1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    q = endpoints[j]
                    if (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 <= eps2:
                        found = node_id[j]
                        break
                if found >= 0:
                    break
            if found >= 0:
                break
        if found < 0:
            found = next_id
            next_id += 1
        node_id[i] = found
        grid[(gx, gy)].append(i)
    return node_id


def chain_segments(segments: list[dict], eps_px: float = 2.0) -> dict:
    """segment 리스트 → polyline 리스트 + node graph.

    Args:
        segments: [{points_px:[[x1,y1],[x2,y2]], ...}, ...]
        eps_px: endpoint 같은 node 로 묶을 거리

    Returns:
        {
          "polylines": [{points_px:[...], length_px, layers:set, src_segs:[...]}],
          "nodes": [{x,y,degree,polylines:[idx]}],
          "stats": {n_segments, n_nodes, n_polylines, n_junctions, n_dangling}
        }
    """
    # 1) endpoint 모음
    endpoints = []
    seg_endpoints = []  # (i, j) — i=시작 endpoint idx, j=끝 endpoint idx
    for s in segments:
        a, b = s["points_px"][0], s["points_px"][1]
        ai = len(endpoints); endpoints.append((a[0], a[1]))
        bi = len(endpoints); endpoints.append((b[0], b[1]))
        seg_endpoints.append((ai, bi))

    # 2) 같은 node 로 묶기
    ep_node = _build_node_index(endpoints, eps_px)

    # 3) seg endpoint → node id pair
    seg_nodes = [(ep_node[ai], ep_node[bi]) for ai, bi in seg_endpoints]

    # 4) dedupe — 같은 (n_a, n_b) 는 중복
    seen = {}
    uniq_segs = []
    uniq_nodes = []
    for k, (s, ns) in enumerate(zip(segments, seg_nodes)):
        if ns[0] == ns[1]:
            continue   # zero-length (loop)
        key = tuple(sorted(ns))
        if key in seen:
            continue
        seen[key] = k
        uniq_segs.append(s)
        uniq_nodes.append(ns)

    # 5) node degree + adjacency
    n_unique_nodes = max(max(a, b) for a, b in uniq_nodes) + 1 if uniq_nodes else 0
    adj: list[list[int]] = [[] for _ in range(n_unique_nodes)]
    for si, (a, b) in enumerate(uniq_nodes):
        adj[a].append(si)
        adj[b].append(si)

    def _other(seg_idx, node):
        a, b = uniq_nodes[seg_idx]
        return b if a == node else a

    # endpoint coordinates per node id
    node_pos: list[tuple[float, float] | None] = [None] * n_unique_nodes
    for i, (ai, bi) in enumerate(seg_endpoints):
        a_node = ep_node[ai]; b_node = ep_node[bi]
        if a_node < n_unique_nodes and node_pos[a_node] is None:
            node_pos[a_node] = endpoints[ai]
        if b_node < n_unique_nodes and node_pos[b_node] is None:
            node_pos[b_node] = endpoints[bi]

    # 6) chain merge — degree != 2 시작점에서 walk
    visited = [False] * len(uniq_segs)
    polylines: list[dict] = []

    def _walk(first_seg: int, start_node: int):
        """first_seg 에서 start_node 반대 방향으로 degree=2 따라 walk.
        Returns: (node_path, seg_path)."""
        node_path = [start_node]
        seg_path = []
        cur_seg = first_seg
        cur_node = start_node
        while True:
            visited[cur_seg] = True
            seg_path.append(cur_seg)
            next_node = _other(cur_seg, cur_node)
            node_path.append(next_node)
            if len(adj[next_node]) != 2:
                break
            others = [s for s in adj[next_node] if s != cur_seg and not visited[s]]
            if not others:
                break
            cur_seg = others[0]
            cur_node = next_node
        return node_path, seg_path

    def _layers_of(seg_path):
        layers = set()
        for k in seg_path:
            layer = uniq_segs[k].get("layer")
            if layer:
                layers.add(layer)
        return sorted(layers)

    # 6a) degree != 2 node 에서 시작
    for nid in range(n_unique_nodes):
        if len(adj[nid]) == 2:
            continue
        for first_seg in adj[nid]:
            if visited[first_seg]:
                continue
            node_path, seg_path = _walk(first_seg, nid)
            pts = [node_pos[n] for n in node_path]
            length = sum(math.hypot(pts[i+1][0]-pts[i][0], pts[i+1][1]-pts[i][1])
                         for i in range(len(pts)-1))
            polylines.append({
                "points_px": [[float(p[0]), float(p[1])] for p in pts],
                "length_px": round(length, 2),
                "node_a": node_path[0],
                "node_b": node_path[-1],
                "n_segments": len(seg_path),
                "layers": _layers_of(seg_path),
            })

    # 6b) cycle
    for si in range(len(uniq_segs)):
        if visited[si]:
            continue
        a, b = uniq_nodes[si]
        node_path, seg_path = _walk(si, a)
        pts = [node_pos[n] for n in node_path]
        length = sum(math.hypot(pts[i+1][0]-pts[i][0], pts[i+1][1]-pts[i][1])
                     for i in range(len(pts)-1))
        polylines.append({
            "points_px": [[float(p[0]), float(p[1])] for p in pts],
            "length_px": round(length, 2),
            "node_a": node_path[0],
            "node_b": node_path[-1],
            "n_segments": len(seg_path),
            "layers": _layers_of(seg_path),
            "is_cycle": True,
        })

    # node 정리
    nodes_out = []
    for nid in range(n_unique_nodes):
        deg = len(adj[nid])
        if deg == 0:
            continue
        pos = node_pos[nid] if node_pos[nid] is not None else (0, 0)
        nodes_out.append({
            "node_id": nid,
            "x": float(pos[0]),
            "y": float(pos[1]),
            "degree": deg,
        })

    n_junction = sum(1 for n in nodes_out if n["degree"] >= 3)
    n_endpoint = sum(1 for n in nodes_out if n["degree"] == 1)
    n_dedup = len(segments) - len(uniq_segs)

    return {
        "polylines": polylines,
        "nodes": nodes_out,
        "stats": {
            "n_segments_in": len(segments),
            "n_segments_unique": len(uniq_segs),
            "n_dedup": n_dedup,
            "n_nodes": len(nodes_out),
            "n_junction": n_junction,
            "n_endpoint": n_endpoint,
        },
    }
