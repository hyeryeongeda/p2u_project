"""§E — pipe ↔ pipe 기하학적 union-find.

세 가지 trigger 로 polyline 간 union:
1. endpoint-endpoint share — grid bucket (eps_endpoint) 안에 다른 polyline 의 endpoint 가 같이 있음
2. endpoint-on-interior — 한 polyline 의 endpoint 가 다른 polyline 의 interior 에 t_thr_px 이내 (T-junction signal)
3. open-end ↔ open-end (NEW) — degree=1 인 두 endpoint 가 wider eps (open_end_eps) 안에 있고, 두 polyline 방향이 자연 연속 (180° ± angle_thr) 일 때만 union. cross-over 위험 거의 없음 (cross-over 는 endpoint 가 거기 없음).

P2 chain_segments 가 segment-level 에서 endpoint-share 만 처리하고 결과를 polyline 으로 합쳐 폐기 → polyline 간 연결성은 다시 잃음. 본 모듈은 polyline-level 에서 셋 다 보고 동치 클래스를 명시.
"""
from __future__ import annotations

import math
from collections import defaultdict


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, x: int, y: int) -> bool:
        rx, ry = self.find(x), self.find(y)
        if rx == ry:
            return False
        if self.rank[rx] < self.rank[ry]:
            rx, ry = ry, rx
        self.parent[ry] = rx
        if self.rank[rx] == self.rank[ry]:
            self.rank[rx] += 1
        return True


def _node_key(p, eps: float):
    return (round(p[0] / eps), round(p[1] / eps))


def _direction_at_endpoint(pts, side: str) -> tuple[float, float]:
    """polyline 의 'a' (시작) 또는 'b' (끝) endpoint 에서 polyline 안쪽으로 향하는 단위벡터.

    natural continuation 판정용. 두 polyline 이 endpoint 끼리 만날 때 두 방향벡터가
    서로 반대 (180°) 면 = 같은 라인의 연속, 90° 면 = 직각 분기.
    """
    if len(pts) < 2:
        return (0.0, 0.0)
    if side == "a":
        p0, p1 = pts[0], pts[1]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    else:
        p0, p1 = pts[-2], pts[-1]
        dx, dy = p0[0] - p1[0], p0[1] - p1[1]
    L = math.hypot(dx, dy)
    return (dx / L, dy / L) if L > 1e-9 else (0.0, 0.0)


def _angle_deg(v1, v2) -> float:
    dot = max(-1.0, min(1.0, v1[0] * v2[0] + v1[1] * v2[1]))
    return math.degrees(math.acos(dot))


def _point_to_segment(p, a, b):
    px, py = p
    ax, ay = a
    bx, by = b
    dx = bx - ax
    dy = by - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-9:
        return math.hypot(px - ax, py - ay), 0.0
    t_raw = ((px - ax) * dx + (py - ay) * dy) / L2
    t = max(0.0, min(1.0, t_raw))
    qx = ax + t * dx
    qy = ay + t * dy
    return math.hypot(px - qx, py - qy), t


def union_polylines(polylines: list[dict],
                    eps_endpoint: float = 10.0,
                    t_thr_px: float = 2.0,
                    t_margin: float = 0.05,  # deprecated (사용 안 함)
                    open_end_eps: float = 25.0,
                    open_end_angle_thr: float = 30.0,
                    enable_open_end_collapse: bool = True) -> dict:
    """polyline 간 기하학적 connectivity 로 union-find.

    Args:
        polylines: 각 dict 에 points_px=[[x,y],...] (chain merge 후 polyline 형식)
        eps_endpoint: endpoint-endpoint share 를 묶는 grid bucket 크기 (trigger 1)
                      = trigger 2 의 endpoint-near-skip 임계도 겸함 (segment endpoint 까지 절대거리)
        t_thr_px: endpoint-on-interior 의 점-선 거리 threshold (trigger 2)
        t_margin: deprecated — 상대 비율 기반이라 긴 segment 에서 dead-zone 만들었음.
                  trigger 2 는 145-148 줄 의 절대 endpoint 거리 체크로 갈음.
        open_end_eps: open-end ↔ open-end 페어를 묶는 wider eps (trigger 3, eps_endpoint 보다 커야 의미 있음)
        open_end_angle_thr: trigger 3 의 각도 임계 — angle ≥ (180 - thr) 만 자연 연속으로 통과
        enable_open_end_collapse: trigger 3 활성화 여부

    Returns:
        {
          "polyline_pipe_group": [group_id per polyline],
          "n_groups": int,
          "stats": {n_endpoint_unions, n_t_unions, n_open_end_unions, ...}
        }
    """
    n = len(polylines)
    uf = _UnionFind(n)

    # 1) endpoint share via grid bucket — bucket 안 멤버 모두 union
    bucket_meta: dict = defaultdict(list)  # key → list of (poly_id, side, ep_xy)
    for i, p in enumerate(polylines):
        a = tuple(p["points_px"][0])
        b = tuple(p["points_px"][-1])
        bucket_meta[_node_key(a, eps_endpoint)].append((i, "a", a))
        bucket_meta[_node_key(b, eps_endpoint)].append((i, "b", b))
    n_endpoint_unions = 0
    for items in bucket_meta.values():
        if len(items) < 2:
            continue
        ids_unique = list({it[0] for it in items})
        root = ids_unique[0]
        for j in ids_unique[1:]:
            if uf.union(root, j):
                n_endpoint_unions += 1

    # 2) endpoint-on-interior (T-junction signal)
    endpoints = []  # (poly_id, ep_xy)
    for i, p in enumerate(polylines):
        endpoints.append((i, tuple(p["points_px"][0])))
        endpoints.append((i, tuple(p["points_px"][-1])))

    n_t_unions = 0
    for j, p in enumerate(polylines):
        pts = p["points_px"]
        if len(pts) < 2:
            continue
        for k in range(len(pts) - 1):
            a = tuple(pts[k])
            b = tuple(pts[k + 1])
            for (i, ep) in endpoints:
                if i == j:
                    continue
                # endpoint-share 는 위에서 처리됨 → 너무 가까우면 skip
                if math.hypot(ep[0] - a[0], ep[1] - a[1]) < eps_endpoint:
                    continue
                if math.hypot(ep[0] - b[0], ep[1] - b[1]) < eps_endpoint:
                    continue
                d, t = _point_to_segment(ep, a, b)
                # interior 판정: 점-선 거리만 본다. segment endpoint 너무 가까우면
                # 위 145-148 의 절대거리 check 가 이미 skip 했으므로 안전.
                # (이전: t_margin 비율 기반 → 긴 segment 에서 endpoint 23-64px 사각지대 발생)
                if d < t_thr_px:
                    if uf.union(i, j):
                        n_t_unions += 1

    # 3) open-end ↔ open-end (NEW) — degree=1 endpoint 끼리 wider eps + 각도 자연연속만
    n_open_end_unions = 0
    n_open_end_rejected_angle = 0
    if enable_open_end_collapse:
        # bucket size == 1 인 endpoint 만 = degree 1 (open end)
        open_eps_list: list = []
        for items in bucket_meta.values():
            if len(items) == 1:
                open_eps_list.append(items[0])  # (poly_id, side, ep_xy)

        # pair-wise — degree=1 끼리만, eps_endpoint < d ≤ open_end_eps 인 페어
        for ii in range(len(open_eps_list)):
            pi, si, ep_i = open_eps_list[ii]
            pts_i = polylines[pi]["points_px"]
            di = _direction_at_endpoint(pts_i, si)
            for jj in range(ii + 1, len(open_eps_list)):
                pj, sj, ep_j = open_eps_list[jj]
                if pi == pj:
                    continue
                d = math.hypot(ep_i[0] - ep_j[0], ep_i[1] - ep_j[1])
                if d <= eps_endpoint or d > open_end_eps:
                    continue
                pts_j = polylines[pj]["points_px"]
                dj = _direction_at_endpoint(pts_j, sj)
                ang = _angle_deg(di, dj)
                if ang < 180 - open_end_angle_thr:
                    n_open_end_rejected_angle += 1
                    continue
                if uf.union(pi, pj):
                    n_open_end_unions += 1

    # group_id remap to compact 0..G-1
    roots = [uf.find(i) for i in range(n)]
    root_to_gid: dict = {}
    poly_group: list[int] = []
    for r in roots:
        if r not in root_to_gid:
            root_to_gid[r] = len(root_to_gid)
        poly_group.append(root_to_gid[r])

    groups: dict = defaultdict(list)
    for i, g in enumerate(poly_group):
        groups[g].append(i)

    sizes = sorted((len(v) for v in groups.values()), reverse=True)

    return {
        "polyline_pipe_group": poly_group,
        "n_groups": len(groups),
        "stats": {
            "n_polylines": n,
            "n_groups": len(groups),
            "n_endpoint_unions": n_endpoint_unions,
            "n_t_unions": n_t_unions,
            "n_open_end_unions": n_open_end_unions,
            "n_open_end_rejected_angle": n_open_end_rejected_angle,
            "n_isolated": sum(1 for sz in sizes if sz == 1),
            "largest_group": sizes[0] if sizes else 0,
            "top5_sizes": sizes[:5],
        },
    }
