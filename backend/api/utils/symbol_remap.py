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


# pid 엔진은 fine_class 를 UPPER_SNAKE 로 정규화해 symbol_type 에 부착
# (예: "Bellows_Pump" → "BELLOWS_PUMP"). type 은 lossy ("pump") 이므로
# 10-class 식별은 symbol_type 우선.
_SYMBOL_TYPE_TO_FRONTEND: dict[str, str] = {
    "TANK":                    "Tank",
    "HEATER":                  "Heater",
    "BELLOWS_PUMP":            "Bellows pump",
    "NORMAL_OPEN_AIR_VALVE":   "Normal Open Air Valve",
    "NORMAL_CLOSE_AIR_VALVE":  "Normal Close Air Valve",
    "4WAY_VALVE":              "4way_value",
    "3WAY_VALVE":              "3way_value",
    "CHEMICAL_FILTER":         "Chemical Filter",
    "BUBBLE_CUTTER":           "Bubble Cutter",
    "CONCENTRATOR":            "Concentrator",
}

# exec_v3 raw fine_class (capitalized snake) → frontend class.
_FINE_CLASS_TO_FRONTEND: dict[str, str] = {
    "Tank":                    "Tank",
    "Heater":                  "Heater",
    "Bellows_Pump":            "Bellows pump",
    "Normal_Open_Air_Valve":   "Normal Open Air Valve",
    "Normal_Close_Air_Valve":  "Normal Close Air Valve",
    "4way_Valve":              "4way_value",
    "3way_Valve":              "3way_value",
    "Chemical_Filter":         "Chemical Filter",
    "Bubble_Cutter":           "Bubble Cutter",
    "Concentrator":            "Concentrator",
}


def _normalize_alias_key(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip().lower()
    text = text.replace("value", "valve")
    text = text.replace("vaccum", "vacuum")
    text = text.replace("[similar]", "")
    text = text.replace("(similar)", "")
    text = text.replace("similar", "")
    return "".join(ch for ch in text if ch.isalnum())


_TEXT_ONLY_KEYS = frozenset({
    "text",
    "ocr",
    "ocrtext",
    "label",
    "labeltext",
    "annotation",
    "note",
    "textbox",
    "textblock",
    "textsymbol",
    "danglingtext",
    "danglingtextsymbol",
})

_GENERIC_OR_PRESSURE_KEYS = frozenset({
    "symbol",
    "generic",
    "unknown",
    "pressuretransmitter",
    "pressuretransmitternoalarm",
    "pt",
})

_FRONTEND_ALIAS_KEYS = frozenset(
    _normalize_alias_key(value)
    for aliases in (FRONTEND_CLASS_INDEX, _SYMBOL_TYPE_TO_FRONTEND, _FINE_CLASS_TO_FRONTEND)
    for value in aliases
)


def _is_text_only_node(node: dict[str, Any]) -> bool:
    """OCR/text fallback nodes must not be promoted to frontend symbols."""
    for field in (
        "type",
        "category",
        "source",
        "kind",
        "role",
        "node_type",
        "object_type",
        "class_name",
        "class_final",
        "fine_class",
        "symbol_type",
    ):
        if _normalize_alias_key(node.get(field)) in _TEXT_ONLY_KEYS:
            return True

    return _has_text_match_evidence(node) and _is_text_match_promoted_node(node)


def _has_text_match_evidence(node: dict[str, Any]) -> bool:
    for field in ("source", "kind", "role", "rule", "stage"):
        key = _normalize_alias_key(node.get(field))
        if "text" in key or "ocr" in key:
            return True

    evidence = node.get("class_evidence")
    if isinstance(evidence, dict):
        if str(evidence.get("text_match") or "").strip():
            return True
        for field in ("rule", "source", "stage"):
            key = _normalize_alias_key(evidence.get(field))
            if "text" in key or "ocr" in key:
                return True

    return False


def _is_pressure_key(key: str) -> bool:
    return (
        key in _GENERIC_OR_PRESSURE_KEYS
        or "pressuretransmitter" in key
        or ("pressure" in key and "transmitter" in key)
    )


def _is_text_match_promoted_node(node: dict[str, Any]) -> bool:
    for field in ("class_name", "class_final", "fine_class", "symbol_type"):
        key = _normalize_alias_key(node.get(field))
        if not key:
            continue
        if key in _TEXT_ONLY_KEYS or _is_pressure_key(key):
            return True
        if key in _FRONTEND_ALIAS_KEYS:
            return False

    for field in ("type", "template_key", "templateKey"):
        key = _normalize_alias_key(node.get(field))
        if key in _GENERIC_OR_PRESSURE_KEYS or _is_pressure_key(key):
            return True

    return False


def _identify_frontend_class(node: dict[str, Any]) -> str | None:
    """엔진 종류 무관하게 노드의 10-class 소속을 식별. 비-10-class 면 None.

    조회 순서: symbol_type (UPPER_SNAKE, pid 의 lossless 키) → class_name/type
    (v21/SSAFY 매핑) → fine_class (raw exec_v3).
    """
    if _is_text_only_node(node):
        return None

    sym = (node.get("symbol_type") or "").strip().upper()
    if sym and sym in _SYMBOL_TYPE_TO_FRONTEND:
        return _SYMBOL_TYPE_TO_FRONTEND[sym]

    cls = _resolve_frontend_class(node)
    if cls is not None:
        return cls

    fine = (node.get("fine_class") or "").strip()
    if fine and fine in _FINE_CLASS_TO_FRONTEND:
        return _FINE_CLASS_TO_FRONTEND[fine]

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


def _reverse_segments(
    segs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Polyline 의 방향을 뒤집는다.

    Segments 는 graph_normalize 가 만든 ``[{"x1","y1","x2","y2",...}, ...]`` 형식.
    역순으로 뒤집으면서 각 segment 내부의 endpoint 도 swap 해, 결과 polyline 의
    방향이 반대가 되도록 한다. x1/y1/x2/y2 외 부수 필드는 보존.
    """
    if not segs:
        return []
    reversed_out: list[dict[str, Any]] = []
    for s in reversed(segs):
        if not isinstance(s, dict):
            # 비표준 entry — 형식 변환 없이 그대로 (순서만 뒤집힘)
            reversed_out.append(s)
            continue
        flipped = dict(s)
        flipped["x1"], flipped["x2"] = s.get("x2"), s.get("x1")
        flipped["y1"], flipped["y2"] = s.get("y2"), s.get("y1")
        reversed_out.append(flipped)
    return reversed_out


def _concat_path_segments(
    start: str,
    end: str,
    parent: dict[str, tuple[str, dict[str, Any]]],
) -> list[dict[str, Any]]:
    """BFS parent chain 을 따라 start→end 의 pipe_segments 를 순서대로 이어붙임.

    edge 의 ``from`` 이 walk 방향과 반대면 segments 를 reverse 해서 항상 start→end
    방향이 되도록 유지한다. (e.g. BFS 가 A→B→C 로 갔는데 input edge 는 B←A 로
    저장돼 있으면 그 hop 만 뒤집어 붙임.)

    parent 에 end 노드가 없거나 chain 이 깨져 있으면 빈 리스트 반환.
    """
    if end == start:
        return []
    # end 부터 거꾸로 (prev, cur, edge) 기록.
    steps: list[tuple[str, str, dict[str, Any]]] = []
    walker = end
    guard = 0
    while walker != start:
        if walker not in parent:
            return []
        prev_node, edge_used = parent[walker]
        steps.append((prev_node, walker, edge_used))
        walker = prev_node
        guard += 1
        if guard > 10000:  # 안전 가드 — parent dict 가 순환이 있으면 abort.
            return []
    steps.reverse()  # 이제 start→end 순.

    concatenated: list[dict[str, Any]] = []
    for prev_node, _cur_node, edge in steps:
        segs = edge.get("pipe_segments") or edge.get("polyline_px") or []
        if not isinstance(segs, list) or not segs:
            continue
        # polyline_px 의 [[x,y], ...] 형식은 점 리스트 → 무시 (graph_normalize 통과 후
        # 면 항상 segments dict 리스트가 들어옴. 만약 통과 안 한 raw edge 라면
        # 그건 보통 direct edge 경로라 여기 안 옴).
        if not isinstance(segs[0], dict):
            continue
        edge_src = (
            edge.get("from")
            or edge.get("from_node")
            or edge.get("source")
            or ""
        )
        # edge 의 src 가 우리 walk 의 prev_node 와 다르면 BFS 가 edge 를 반대로
        # 탔다는 뜻 → segments reverse 해서 prev→cur 방향에 맞춤.
        if edge_src != prev_node:
            segs = _reverse_segments(segs)
        concatenated.extend(segs)
    return concatenated


def remap_to_frontend_classes(result: dict[str, Any]) -> dict[str, Any]:
    """SSAFY 39-class 검출 결과를 프론트엔드 10-class 포맷으로 변환.

    Args:
        result: backend.json 포맷 dict
                (nodes[].class_name 또는 nodes[].type 에 SSAFY 클래스명이 있어야 함).

    Returns:
        변환된 result dict — nodes 는 10-class 소속 심볼만, edges 는 재배선 완료.
        nodes[].class_name, nodes[].class_index 필드가 추가된다.
    """
    # ai_graph_schema 준수 엔진(pid/v22/v23/yh)은 AiGraph 포맷을 직접 출력하므로
    # SSAFY 39-class 리매핑을 건너뛴다. 이 엔진들은 class_final 기반으로
    # FE AiGraphSceneMapper 가 직접 처리한다.
    engine = ((result.get("_meta") or {}).get("engine") or "").lower()
    if engine in ("precision", "baseline", "robust", "strict", "omni"):
        return result

    nodes: list[dict[str, Any]] = result.get("nodes", [])
    edges: list[dict[str, Any]] = result.get("edges", [])

    # 1. 유지 노드 결정 및 프론트 클래스 할당
    kept_ids: set[str] = set()
    frontend_class: dict[str, str] = {}  # node_id → frontend class name

    for node in nodes:
        if _is_text_only_node(node):
            continue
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
        src = edge.get("from") or edge.get("from_node") or edge.get("source", "")
        tgt = edge.get("to") or edge.get("to_node") or edge.get("target", "")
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


def filter_to_frontend_classes(result: dict[str, Any] | None) -> dict[str, Any] | None:
    """결과 dict 에서 10-class 가 아닌 노드를 제거하고 edge 를 재배선.

    API 응답 시점에 호출. remap_to_frontend_classes 와 달리 pid 결과도
    필터링한다 (pid 는 fine_class 비매핑 심볼을 type="symbol" 로 통과시키기 때문).

    rewiring 규칙:
      - 양 끝이 모두 10-class 인 edge → 원본 보존 (pipe_segments 유지)
      - 한쪽이 제거 노드면 BFS 로 같은 컴포넌트의 다른 10-class 노드를 찾아
        합성 edge 로 직접 연결 (예: tank ─ other ─ valve → tank ─ valve).
        합성 edge 는 pipe_segments=[] (geometry 소실).

    입력 dict 는 변경하지 않고 새 dict 반환.
    """
    if not result:
        return result
    nodes: list[dict[str, Any]] = result.get("nodes") or []
    edges: list[dict[str, Any]] = result.get("edges") or []
    if not nodes:
        return result

    # 1. 10-class 소속 식별 — 어느 엔진이든 동일 함수로 판별.
    kept_cls: dict[str, str] = {}
    removed_ids: set[str] = set()
    for node in nodes:
        nid = node.get("id") or node.get("node_id")
        if not nid:
            continue
        cls = _identify_frontend_class(node)
        if cls is not None:
            kept_cls[nid] = cls
        else:
            removed_ids.add(nid)

    # 빠른 경로: 제거 대상 없음 → class_name/class_index 만 부착해 반환.
    if not removed_ids:
        if not kept_cls:
            return result
        kept_nodes: list[dict[str, Any]] = []
        for node in nodes:
            nid = node.get("id") or node.get("node_id")
            if nid in kept_cls:
                out = dict(node)
                cls = kept_cls[nid]
                out["class_name"] = cls
                out["class_index"] = FRONTEND_CLASS_INDEX[cls]
                kept_nodes.append(out)
            else:
                kept_nodes.append(node)
        return {**result, "nodes": kept_nodes}

    # 2. 무방향 인접 그래프 + 원본 edge 매핑 (양 끝 보존 시 재사용).
    # from_node/to_node fallback — baseline/robust/strict/omni 등 AI graph 포맷
    # 엔진이 from_node/to_node 키를 쓰는데 normalize 우회 경로에서 그대로 들어올 때
    # 못 읽어서 BFS 재배선 실패 + 결과 edge 누락이 났던 버그 (cf. 088e40a remap 쪽 fix).
    # adj_edges 는 이웃과 함께 어떤 edge 로 갔는지도 들고 다닌다 — BFS path
    # 따라가며 pipe_segments 를 이어붙이기 위함.
    adj_edges: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    direct_edges: dict[tuple[str, str], dict[str, Any]] = {}
    for edge in edges:
        src = edge.get("from") or edge.get("from_node") or edge.get("source") or ""
        tgt = edge.get("to") or edge.get("to_node") or edge.get("target") or ""
        if not src or not tgt or src == tgt:
            continue
        adj_edges[src].append((tgt, edge))
        adj_edges[tgt].append((src, edge))
        pair = (src, tgt) if src < tgt else (tgt, src)
        # 동일 pair 중복이면 첫 번째 원본만 사용 (재현 가능).
        direct_edges.setdefault(pair, edge)

    # 3. 유지 노드 간 transitive 연결 — 제거 노드 체인을 통한 BFS.
    # parent chain 을 기록해 합성 edge 의 pipe_segments 를 BFS 경로의 edge 들
    # 좌표를 (방향 맞춰) 이어붙여 채운다. 이전엔 빈 리스트라 FE 가 그릴 선이 없어
    # silent drop 했음.
    edge_pairs: set[tuple[str, str]] = set()
    synth_segments: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for kept_id in kept_cls:
        visited: set[str] = {kept_id}
        # parent[node] = (prev_node, edge_used) — 도착 시 chain 역추적용.
        parent: dict[str, tuple[str, dict[str, Any]]] = {}
        queue: deque[str] = deque()

        for nb, edge in adj_edges[kept_id]:
            if nb in visited:
                continue
            visited.add(nb)
            parent[nb] = (kept_id, edge)
            if nb in kept_cls:
                # 1 hop direct — direct_edges 가 원본 geometry 보유. synth path 불필요.
                edge_pairs.add((kept_id, nb) if kept_id < nb else (nb, kept_id))
            elif nb in removed_ids:
                queue.append(nb)

        while queue:
            cur = queue.popleft()
            for nb, edge in adj_edges[cur]:
                if nb in visited:
                    continue
                visited.add(nb)
                parent[nb] = (cur, edge)
                if nb in kept_cls:
                    pair = (kept_id, nb) if kept_id < nb else (nb, kept_id)
                    edge_pairs.add(pair)
                    # transitive (≥2 hops) 만 경로 기록. direct edge 가 있으면 그쪽 우선.
                    # BFS = 최단 경로 보장, 첫 발견 path 만 저장.
                    if pair not in direct_edges and pair not in synth_segments:
                        synth_segments[pair] = _concat_path_segments(
                            kept_id, nb, parent,
                        )
                elif nb in removed_ids:
                    queue.append(nb)

    # 4. 새 edge 목록 — 직접 연결이면 원본 보존, transitive 면 합성.
    # 응답 schema 일관성: 모든 edge 가 {id, from, to, ...} 키만 갖도록 정규화.
    # source/target, from_node/to_node, edge_id 등 변형 키는 표준 키로 흡수.
    def _canonicalize_edge(e: dict[str, Any]) -> dict[str, Any]:
        out = dict(e)
        if "from" not in out:
            if "from_node" in out:   out["from"] = out.pop("from_node")
            elif "source" in out:    out["from"] = out.pop("source")
        else:
            out.pop("from_node", None); out.pop("source", None)
        if "to" not in out:
            if "to_node" in out:     out["to"]   = out.pop("to_node")
            elif "target" in out:    out["to"]   = out.pop("target")
        else:
            out.pop("to_node", None); out.pop("target", None)
        if "id" not in out and "edge_id" in out:
            out["id"] = out.pop("edge_id")
        return out

    new_edges: list[dict[str, Any]] = []
    synth_idx = 0
    for pair in sorted(edge_pairs):
        original = direct_edges.get(pair)
        if original is not None:
            new_edges.append(_canonicalize_edge(original))
        else:
            # 합성 edge — BFS 경로상 edge 들의 pipe_segments 를 방향 맞춰 이어붙임.
            # 경로 reconstruct 실패/segment 없는 hop 만 있는 경우엔 []. 그 경우 FE
            # 는 그릴 좌표가 없어 drop — 정상 동작 (애초에 visualize 할 geometry 없음).
            new_edges.append({
                "id": f"RE_{synth_idx:04d}",
                "from": pair[0],
                "to": pair[1],
                "pipe_segments": synth_segments.get(pair, []),
                "direction": "undirected",
            })
            synth_idx += 1

    # 5. 유지 노드 + class_name/class_index 부착.
    # node 도 id 키 통일 (id 우선, 없으면 node_id 흡수). 프론트 파서가 두 키 모두
    # 받는 fallback 있지만, 응답에서 통일된 키만 노출하는 게 안전.
    kept_nodes = []
    for node in nodes:
        nid = node.get("id") or node.get("node_id")
        if nid not in kept_cls:
            continue
        out = dict(node)
        if "id" not in out and "node_id" in out:
            out["id"] = out.pop("node_id")
        cls = kept_cls[nid]
        out["class_name"] = cls
        out["class_index"] = FRONTEND_CLASS_INDEX[cls]
        kept_nodes.append(out)

    return {**result, "nodes": kept_nodes, "edges": new_edges}
