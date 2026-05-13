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


# class_name (소문자) → (type, template_key, symbol_asset_key)
# v21 / SSAFY 결과에서 MapLegacyNode 가 필요한 template_key 를 미리 부착.
_CLASS_TO_TEMPLATE: dict[str, tuple[str, str, str]] = {
    # v21 generic classes
    "vessel":          ("tank",                "tank",                "tank"),
    "pump":            ("pump",                "pump",                "pump"),
    "gate_valve":      ("valve",               "valve",               "valve"),
    "globe_valve":     ("valve",               "valve",               "valve"),
    "check_valve":     ("valve",               "valve",               "valve"),
    "control_valve":   ("valve",               "valve",               "valve"),
    "instrument":      ("instrument",          "instrument",          ""),
    # SSAFY/exec_v3 10-class (class_name 소문자 변환 후 매핑)
    "tank":                    ("tank",                  "tank",                  "tank"),
    "heater":                  ("heater",                "heater",                "Heaters/Heater_h_gray.png"),
    "bellows pump":            ("pump",                  "pump",                  "pump"),
    "bellows_pump":            ("pump",                  "pump",                  "pump"),
    "normal open air valve":   ("normal-open-air-valve", "valve",                 "valve"),
    "normal_open_air_valve":   ("normal-open-air-valve", "valve",                 "valve"),
    "normal close air valve":  ("normal-close-air-valve","valve",                 "valve"),
    "normal_close_air_valve":  ("normal-close-air-valve","valve",                 "valve"),
    "4way_value":              ("4way_value",             "valve",                 "Valves/Valve_4way.png"),
    "3way_value":              ("3way_value",             "valve",                 "Valves/Valve_3way.png"),
    "chemical filter":         ("chemical-filter",        "filter",                "Filters/Filter.png"),
    "chemical_filter":         ("chemical-filter",        "filter",                "Filters/Filter.png"),
    "bubble cutter":           ("bubble-cutter",          "mixer",                 "Mixers/BubbleCutter_h_gray.png"),
    "bubble_cutter":           ("bubble-cutter",          "mixer",                 "Mixers/BubbleCutter_h_gray.png"),
    "concentrator":            ("concentrator",           "instrument",            "Sensors/ConcentrationInstrument.png"),
}

# category → (type, template_key, symbol_asset_key) — class_name 미매핑 시 폴백
_CATEGORY_TO_TEMPLATE: dict[str, tuple[str, str, str]] = {
    "VALVE":      ("valve",      "valve",      "valve"),
    "ROTATING":   ("pump",       "pump",       "pump"),
    "EQUIPMENT":  ("tank",       "tank",       "tank"),
    "INSTRUMENT": ("instrument", "instrument", ""),
}


def _assign_template_keys(result: dict[str, Any]) -> dict[str, Any]:
    """각 노드에 template_key / symbol_asset_key 부착.

    MapLegacyNode 는 dto.TemplateKeySnake 를 최우선으로 사용하므로
    template_key 가 없으면 renderer 가 type="symbol" 로 처리해 버린다.
    이미 template_key 가 설정된 노드(pid engine 등)는 건드리지 않는다.
    """
    nodes = result.get("nodes")
    if not nodes:
        return result

    patched: list[dict[str, Any]] = []
    for node in nodes:
        if node.get("template_key"):
            patched.append(node)
            continue

        cls_key = (node.get("class_name") or node.get("type") or "").lower()
        alias = _CLASS_TO_TEMPLATE.get(cls_key)
        if alias is None:
            category = (node.get("category") or "").upper()
            alias = _CATEGORY_TO_TEMPLATE.get(category)

        if alias:
            out = dict(node)
            out["type"]             = alias[0]
            out["template_key"]     = alias[1]
            if alias[2]:
                out["symbol_asset_key"] = alias[2]
            patched.append(out)
        else:
            patched.append(node)

    return {**result, "nodes": patched}


def _ensure_landscape_scene(result: dict[str, Any]) -> dict[str, Any]:
    """세로(portrait) 씬을 90° CW 회전해 가로(landscape)로 변환.

    프론트엔드 ShouldApplyInitialLandscapeRotation 은 ContentBounds.H > W 일 때
    자동으로 +90° 회전을 적용한다. 백엔드에서 미리 데이터를 landscape 로
    변환해 두면 이 자동 회전이 발동하지 않는다.

    변환 (90° CW, 이미지 좌표계 Y-down):
        씬  : W_new = H_old,  H_new = W_old
        노드 : new_x = H_old - old_y - old_h,  new_y = old_x
               new_w = old_h,                   new_h = old_w
        파이프 포인트 (px, py) → (H_old - py,  px)
    """
    scene = result.get("scene")
    if not scene:
        return result
    H = float(scene.get("height", 0))
    W = float(scene.get("width", 0))
    if H <= W or H <= 0 or W <= 0:
        return result  # 이미 landscape 또는 정방형

    new_scene = {"width": H, "height": W}

    def _rotate_node(node: dict[str, Any]) -> dict[str, Any]:
        nx = float(node.get("x", 0))
        ny = float(node.get("y", 0))
        nw = float(node.get("width", 0))
        nh = float(node.get("height", 0))
        out = dict(node)
        out["x"]      = H - ny - nh
        out["y"]      = nx
        out["width"]  = nh
        out["height"] = nw
        return out

    def _rotate_segments(segs: list) -> list:
        rotated = []
        for seg in segs:
            if isinstance(seg, (list, tuple)) and len(seg) >= 2:
                rotated.append([H - float(seg[1]), float(seg[0])])
            else:
                rotated.append(seg)
        return rotated

    new_nodes = [_rotate_node(n) for n in result.get("nodes", [])]

    new_edges = []
    for edge in result.get("edges", []):
        e = dict(edge)
        if "pipe_segments" in e:
            e["pipe_segments"] = _rotate_segments(e["pipe_segments"])
        new_edges.append(e)

    return {**result, "scene": new_scene, "nodes": new_nodes, "edges": new_edges}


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

    # SSAFY 39-class 모델이 아닌 결과(v21 generic 등)는 template_key 만 부착 후 반환
    if not kept_ids:
        return _ensure_landscape_scene(_assign_template_keys(result))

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

    return _ensure_landscape_scene(_assign_template_keys({
        **result,
        "nodes": kept_nodes,
        "edges": new_edges,
    }))
