"""SSAFY 39-class 검출 결과 → 프론트엔드 10-class 포맷 변환.

v21 모델이 SSAFY 학습 데이터(39개 클래스) 기반으로 검출한 결과를
프론트엔드가 표시할 수 있는 10개 클래스만 남기고,
제거된 노드를 통과하던 edge 를 유지 노드 간 직접 연결로 재배선한다.

Source classes (classes.md, 39개):
    Tank, Normal Close Air Valve, Bubble Cutter, Chemical Filter,
    Normal Open Air Valve, Bellows pump, Heater, 3way_value,
    Concentrator, 4way_value, (나머지 29개 → 제거)

Target classes (symbol_classes.md, 10개):
    idx 0  Tank
    idx 1  Heater
    idx 2  Bellows pump
    idx 3  Normal Open Air Valve
    idx 4  Normal Close Air Valve
    idx 5  4way_value
    idx 6  3way_value
    idx 7  Chemical Filter
    idx 8  Bubble Cutter
    idx 9  Concentrator
"""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

# 프론트엔드 10-class: 이름 → 인덱스
FRONTEND_CLASS_INDEX: dict[str, int] = {
    "Tank":                    0,
    "Heater":                  1,
    "Bellows pump":            2,
    "Normal Open Air Valve":   3,
    "Normal Close Air Valve":  4,
    "4way_value":              5,
    "3way_value":              6,
    "Chemical Filter":         7,
    "Bubble Cutter":           8,
    "Concentrator":            9,
}

# SSAFY 39-class 이름 → 프론트 10-class 이름 (매핑 없으면 None)
_SSAFY_39_TO_FRONTEND: dict[str, str | None] = {
    "Tank":                            "Tank",
    "Normal Close Air Valve":          "Normal Close Air Valve",
    "Bubble Cutter":                   "Bubble Cutter",
    "Chemical Filter":                 "Chemical Filter",
    "Normal Open Air Valve":           "Normal Open Air Valve",
    "Normal Open Manual Value":        None,
    "Normal Close Manual Value":       None,
    "DIW Gun":                         None,
    "Orifice":                         None,
    "Toggle Valve":                    None,
    "Trapezoid":                       None,
    "Damper(Air)":                     None,
    "Level Sensor":                    None,
    "triangle":                        None,
    "Triangle":                        None,
    "Flow Constant Valve":             None,
    "Pressure Transmitter (No Alarm)": None,
    "Leak Detector":                   None,
    "Bellows pump":                    "Bellows pump",
    "Supply System":                   None,
    "Normal Close Flow Value":         None,
    "Heater":                          "Heater",
    "3way_value":                      "3way_value",
    "PT similar":                      None,
    "Concentrator":                    "Concentrator",
    "Circle":                          None,
    "4way_value":                      "4way_value",
    "Check Valve":                     None,
    "Ractangle":                       None,
    "Level Sensor [similar]":          None,
    "Close Toggle Valve":              None,
    "Close Flow Constant Valve":       None,
    "DIW Gun 2":                       None,
    "Level Sensor 2":                  None,
    "PT [similar] 3":                  None,
    "Tank Heater":                     None,
    "Vaccum generator":                None,
    "PT [similar] 2":                  None,
    "Ball Valve":                      None,
}


def _resolve_frontend_class(node: dict[str, Any]) -> str | None:
    """노드에서 프론트엔드 클래스명을 결정.

    우선순위: class_name → type.
    - SSAFY 39-class 사전에 있으면 해당 매핑값 반환 (None 이면 제거 대상).
    - 이미 10-class 이름이면 그대로 반환.
    - 사전에 없으면 다음 필드로 넘어감.
    """
    _MISSING = object()  # dict.get 과 None 매핑을 구분하기 위한 sentinel

    for field in ("class_name", "type"):
        raw = node.get(field, "")
        if not raw:
            continue
        entry = _SSAFY_39_TO_FRONTEND.get(raw, _MISSING)  # type: ignore[arg-type]
        if entry is not _MISSING:
            return entry  # type: ignore[return-value]  # None → 제거 대상
        if raw in FRONTEND_CLASS_INDEX:
            return raw
        # 이 필드 값은 SSAFY/프론트 클래스 모두 아님 → 다음 필드 시도
    return None


def remap_to_frontend_classes(result: dict[str, Any]) -> dict[str, Any]:
    """SSAFY 39-class 검출 결과를 프론트엔드 10-class 포맷으로 변환.

    Args:
        result: backend.json 포맷 dict
                (nodes[].class_name 또는 nodes[].type 에 SSAFY 클래스명이 있어야 함).

    Returns:
        변환된 result dict — nodes 는 10-class 소속 심볼만, edges 는 재배선 완료.
        nodes[].class_name, nodes[].class_index 필드가 추가된다.
    """
    # exec_v3 pid engines already emit a topology graph with stitched
    # polyline geometry. The 39-class raster remapper would rebuild edges and
    # drop that geometry, so leave pid results intact.
    engine = ((result.get("_meta") or {}).get("engine") or "").lower()
    if engine == "pid":
        return result

    nodes: list[dict[str, Any]] = result.get("nodes", [])
    edges: list[dict[str, Any]] = result.get("edges", [])

    # 1. 유지 노드 결정 및 프론트 클래스 할당
    kept_ids: set[str] = set()
    frontend_class: dict[str, str] = {}  # node_id → frontend class name

    for node in nodes:
        cls = _resolve_frontend_class(node)
        if cls is not None:
            kept_ids.add(node["id"])
            frontend_class[node["id"]] = cls

    # SSAFY 39-class 모델이 아닌 결과(v21 generic 등)는 그대로 반환
    if not kept_ids:
        return result

    removed_ids: set[str] = {n["id"] for n in nodes} - kept_ids

    # 2. 무방향 인접 그래프 구성 (전체 노드 기준)
    adj: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        src = edge.get("from") or edge.get("source", "")
        tgt = edge.get("to") or edge.get("target", "")
        if src and tgt:
            adj[src].add(tgt)
            adj[tgt].add(src)

    # 3. 유지 노드 간 연결 계산 (제거 노드 체인을 통한 경로 포함)
    edge_pairs: set[tuple[str, str]] = set()

    for kept_id in kept_ids:
        # 제거 노드들을 통해 BFS — 도달 가능한 다른 유지 노드를 찾는다
        visited: set[str] = {kept_id}
        queue: deque[str] = deque()

        for nb in adj[kept_id]:
            if nb not in visited:
                visited.add(nb)
                if nb in kept_ids:
                    edge_pairs.add(tuple(sorted([kept_id, nb])))  # type: ignore[arg-type]
                elif nb in removed_ids:
                    queue.append(nb)

        while queue:
            cur = queue.popleft()
            for nb in adj[cur]:
                if nb in visited:
                    continue
                visited.add(nb)
                if nb in kept_ids:
                    edge_pairs.add(tuple(sorted([kept_id, nb])))  # type: ignore[arg-type]
                elif nb in removed_ids:
                    queue.append(nb)

    # 4. 새 edge 목록 생성 (정렬 보장으로 재현 가능)
    new_edges: list[dict[str, Any]] = []
    for i, (a, b) in enumerate(sorted(edge_pairs)):
        new_edges.append({
            "id": f"RE_{i:04d}",
            "from": a,
            "to": b,
            "pipe_segments": [],
            "direction": "undirected",
        })

    # 5. 유지 노드 필터 + class_name / class_index 부착
    kept_nodes: list[dict[str, Any]] = []
    for node in nodes:
        if node["id"] not in kept_ids:
            continue
        cls = frontend_class[node["id"]]
        out = dict(node)
        out["class_name"] = cls
        out["class_index"] = FRONTEND_CLASS_INDEX[cls]
        kept_nodes.append(out)

    return {
        **result,
        "nodes": kept_nodes,
        "edges": new_edges,
    }
