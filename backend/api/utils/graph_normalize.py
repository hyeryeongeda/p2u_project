"""5종 엔진 graph.json → DiagramScene contract (schema_version 0.4) 정규화.

각 AI 엔진(precision/baseline/robust/strict/omni)이 만든 graph.json 은 필드 이름·좌표계·
ID 포맷이 미묘하게 다르다. 이 모듈은 한 자리에서 다음을 통일한다.

  · 최상위 키:    schema_version, scene, nodes, edges, (_meta, dxf_bbox)
  · node ID:     S_XXXX 4자리 패딩
  · edge ID:     E_XXXX 4자리 패딩
  · node 좌표:    bbox_px → x, y, width, height (FE screen Y-down)
  · edge 좌표:    polyline_px [[x,y], ...] → pipe_segments [{x1,y1,x2,y2}, ...]
  · type/template/asset: class_final 기반 alias (FE DiagramSymbolAliasMapper 와 동일 매핑)
  · category:    엔진 값 우선, 비어있거나 OTHER 면 class_final 에서 휴리스틱 추론

좌표계:
  precision 만 graph.json 을 DXF Y-up 좌표로 저장 → 이 모듈이 scene_h - y 로 flip.
  baseline / robust / strict / omni 는 이미 image Y-down 좌표 → flip 없음.
"""
from __future__ import annotations

import re
from typing import Any


# fine_class → (NodeType, TemplateKey, SymbolAssetKey)
# FE 의 DiagramSymbolAliasMapper.cs 와 동일한 결과 — 정규화(소문자·non-alnum 제거)된 키로 매칭.
_PRIMARY_ALIAS: dict[str, tuple[str, str, str]] = {
    "tank":                   ("tank",                   "tank",       "tank"),
    "tankheater":             ("tank",                   "tank",       "tank"),
    "heater":                 ("heater",                 "heater",     "Heaters/Heater_h_gray.png"),
    "bellowspump":            ("pump",                   "pump",       "pump"),
    "normalopenairvalve":     ("normal-open-air-valve",  "valve",      "valve"),
    "normalcloseairvalve":    ("normal-close-air-valve", "valve",      "valve"),
    "4wayvalve":              ("4way_value",             "valve",      "Valves/Valve_4way.png"),
    "3wayvalve":              ("3way_value",             "valve",      "Valves/Valve_3way.png"),
    "chemicalfilter":         ("chemical-filter",        "filter",     "Filters/Filter.png"),
    "filter":                 ("chemical-filter",        "filter",     "Filters/Filter.png"),
    "bubblecutter":           ("bubble-cutter",          "mixer",      "Mixers/BubbleCutter_h_gray.png"),
    "concentrator":           ("concentrator",           "instrument", "Sensors/ConcentrationInstrument.png"),
}

# FE NormalizeAliasKey 동등: 소문자 + 영숫자만 남기기 + 알리아스 치환
_VALUE_SUBSTITUTIONS = (
    ("value", "valve"),  # DXF 어휘에 'value' 오타 다수
    ("vaccum", "vacuum"),
)


def _normalize_alias_key(value: str | None) -> str:
    if not value:
        return ""
    text = value.strip().lower()
    for src, dst in _VALUE_SUBSTITUTIONS:
        text = text.replace(src, dst)
    # 비교용 키는 영숫자만
    return "".join(ch for ch in text if ch.isalnum())


_VALVE_PREFIXES = (
    # 일반 2글자 약어
    "av", "mv", "bv", "cv", "fv", "hv", "lv", "sv", "xv",
    # 3글자 control / safety / relief / direction 계열
    "acv", "fcv", "tov", "pcv", "tcv", "lcv", "dcv", "psv", "prv",
)


def _is_valve_key(key: str) -> bool:
    """`MV(NC)`/`AV(F.O)` 같이 prefix 뒤에 변형 코드가 붙은 경우도 valve 로 인정."""
    if not key:
        return False
    if "valve" in key:
        return True
    if key in _VALVE_PREFIXES:
        return True
    # 변형 코드 (`MVNC`, `AVFO`) — 알려진 valve prefix 로 시작하면 valve 로 본다.
    return any(key.startswith(p) for p in _VALVE_PREFIXES)


def _resolve_alias(class_name: str | None) -> tuple[str, str, str] | None:
    """FE DiagramSymbolAliasMapper 와 동일 규칙으로 (NodeType, TemplateKey, AssetKey) 반환.

    매핑 실패하면 None. 호출자는 type="symbol"/template="generic"/asset="" 으로 fallback.
    """
    key = _normalize_alias_key(class_name)
    if not key:
        return None

    if key in _PRIMARY_ALIAS:
        return _PRIMARY_ALIAS[key]

    # prefix / substring 규칙 (FE 의 IsXxxAlias 동등)
    if key == "pt" or key.startswith("pt") or "pressure" in key:
        return ("pressure-transmitter", "instrument", "Sensors/Pressure.png")
    if key == "levelsensor" or key.startswith("levelsensor"):
        return ("level-sensor", "instrument", "Sensors/CommonSensor.png")
    if _is_valve_key(key):
        return ("valve", "valve", "valve")
    if key in {"diwgun", "diwgun2", "orifice", "damperair", "leakdetector", "supplysystem", "vacuumgenerator"}:
        return ("equipment", "equipment", "Units/ExternalUnit.png")

    return None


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


def _is_text_only_node(node: dict[str, Any]) -> bool:
    """Detect OCR/text-only boxes before class aliases promote them to symbols."""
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
        if _resolve_alias(str(node.get(field))) is not None:
            return False

    for field in ("type", "template_key", "templateKey"):
        key = _normalize_alias_key(node.get(field))
        if key in _GENERIC_OR_PRESSURE_KEYS or _is_pressure_key(key):
            return True

    return False


def _resolve_text_annotation(node: dict[str, Any]) -> str:
    for field in ("matched_tag_text", "tag", "label", "text", "content", "class_text"):
        value = node.get(field)
        if value is not None and str(value).strip():
            return str(value).strip()
    return str(node.get("node_id") or node.get("id") or "").strip()


# template_key → FE 7-카테고리. _resolve_alias 결과를 먼저 보고 fallback 으로 휴리스틱.
_TEMPLATE_TO_CATEGORY: dict[str, str] = {
    "valve":      "VALVE",
    "pump":       "PUMP",
    "tank":       "TANK",
    "heater":     "EQUIPMENT",
    "filter":     "EQUIPMENT",
    "mixer":      "EQUIPMENT",
    "equipment":  "EQUIPMENT",
    "instrument": "INSTRUMENT",
}


def _derive_category(class_name: str | None, fallback: str | None = None) -> str:
    """category 우선순위: 엔진이 의미있는 값 제공 → alias 매핑 → 휴리스틱 → OTHER."""
    if fallback and fallback.upper() not in ("", "OTHER", "UNKNOWN"):
        return fallback.upper()
    if not class_name:
        return fallback.upper() if fallback else "OTHER"

    alias = _resolve_alias(class_name)
    if alias and alias[1] in _TEMPLATE_TO_CATEGORY:
        return _TEMPLATE_TO_CATEGORY[alias[1]]

    key = _normalize_alias_key(class_name)
    if _is_valve_key(key):
        return "VALVE"
    if "tank" in key:
        return "TANK"
    if "pump" in key:
        return "PUMP"
    if ("pressure" in key or key.startswith("pt") or "transmitter" in key or "sensor" in key
            or "instrument" in key or "concentrator" in key or "level" in key
            or "indicator" in key or "gauge" in key):
        return "INSTRUMENT"
    if ("heater" in key or "filter" in key or "cutter" in key or "mixer" in key
            or "diwgun" in key or "supplysystem" in key or "vacuum" in key):
        return "EQUIPMENT"
    if ("orifice" in key or "damper" in key or "reducer" in key or "connector" in key
            or "drain" in key or "fitting" in key):
        return "FITTING"
    return fallback.upper() if fallback else "OTHER"


_ID_NUM_RE = re.compile(r"(\d+)")


def _unify_id(value: str | None, prefix: str, fallback_idx: int) -> str:
    """다양한 포맷의 ID (`S_0001`, `sym_5`, `N_0042`, `pipe_3`) 를 `{prefix}_{N:04d}` 로 통일.

    숫자가 ID 안에 여러 개면 첫 번째 사용. 숫자가 없으면 fallback_idx 적용.
    """
    if value:
        m = _ID_NUM_RE.search(value)
        if m:
            return f"{prefix}_{int(m.group(1)):04d}"
    return f"{prefix}_{fallback_idx:04d}"


_POS_INF = float("inf")
_NEG_INF = float("-inf")


def _coerce_finite_float(value: Any, default: float = 0.0) -> float:
    """value → 유한 float. None/NaN/±Inf/변환 실패는 default.

    C# 프론트가 nodes[*].x 등 좌표 필드를 non-nullable double 로 역직렬화하므로
    JSON 에 null / NaN / Infinity 가 끼면 System.Text.Json 이 throw 한다.
    """
    if value is None:
        return default
    try:
        r = float(value)
    except (TypeError, ValueError):
        return default
    if r != r or r == _POS_INF or r == _NEG_INF:
        return default
    return r


def _bbox_to_xywh(
    bbox: Any,
    scene_h: int,
    flip_y: bool,
) -> tuple[float, float, float, float]:
    """bbox_px = [x1, y1, x2, y2] → (x, y, width, height).

    flip_y=True 면 Y-up → Y-down (`y = scene_h - y2`).
    """
    if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
        return 0.0, 0.0, 0.0, 0.0
    x1 = _coerce_finite_float(bbox[0])
    y1 = _coerce_finite_float(bbox[1])
    x2 = _coerce_finite_float(bbox[2])
    y2 = _coerce_finite_float(bbox[3])
    w = max(0.0, x2 - x1)
    h = max(0.0, y2 - y1)
    y_out = (scene_h - y2) if (flip_y and scene_h > 0) else y1
    return x1, y_out, w, h


def _polyline_to_segments(
    poly: Any,
    scene_h: int,
    flip_y: bool,
) -> list[dict[str, float]]:
    """polyline_px [[x,y], [x,y], ...] → [{x1,y1,x2,y2}, ...]. 이미 segments 형이면 그대로 (Y-flip 만)."""
    if not isinstance(poly, list) or not poly:
        return []

    segments: list[dict[str, float]] = []

    # 이미 segments 형
    if isinstance(poly[0], dict):
        for s in poly:
            if "x1" not in s or "x2" not in s or "y1" not in s or "y2" not in s:
                continue
            out = dict(s)
            x1 = _coerce_finite_float(s.get("x1"))
            x2 = _coerce_finite_float(s.get("x2"))
            y1 = _coerce_finite_float(s.get("y1"))
            y2 = _coerce_finite_float(s.get("y2"))
            if flip_y and scene_h > 0:
                y1 = scene_h - y1
                y2 = scene_h - y2
            out["x1"] = x1
            out["y1"] = y1
            out["x2"] = x2
            out["y2"] = y2
            segments.append(out)
        return segments

    # [[x,y], ...] 형
    if not isinstance(poly[0], (list, tuple)) or len(poly) < 2:
        return []

    for a, b in zip(poly, poly[1:]):
        if not isinstance(a, (list, tuple)) or not isinstance(b, (list, tuple)):
            continue
        if len(a) < 2 or len(b) < 2:
            continue
        ax = _coerce_finite_float(a[0])
        ay_raw = _coerce_finite_float(a[1])
        bx = _coerce_finite_float(b[0])
        by_raw = _coerce_finite_float(b[1])
        ay = (scene_h - ay_raw) if (flip_y and scene_h > 0) else ay_raw
        by = (scene_h - by_raw) if (flip_y and scene_h > 0) else by_raw
        segments.append({"x1": ax, "y1": ay, "x2": bx, "y2": by})
    return segments


def _coerce_rotation(value: Any) -> float:
    return _coerce_finite_float(value, default=0.0)


def _coerce_confidence(*candidates: Any) -> float | None:
    for v in candidates:
        if v is None:
            continue
        try:
            return round(float(v), 4)
        except (TypeError, ValueError):
            continue
    return None


# precision 만 graph.json 좌표가 DXF Y-up. 나머지는 image Y-down.
_FLIP_Y_ENGINES = frozenset({"precision"})


def normalize_to_backend_schema(
    graph: dict[str, Any],
    engine: str,
    render_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """AI 엔진 graph.json → backend DiagramScene contract (schema_version 0.4).

    Args:
        graph: AI 측 graph.json 을 json.load 한 dict.
        engine: 엔진 이름 (precision/baseline/robust/strict/omni). 좌표계 flip 결정에 사용.
        render_meta: 선택. 렌더링 메타 (`image_size_px`, `dxf_bbox`). graph 에 없을 때 보강용.

    Returns:
        DiagramScene 호환 dict. _meta 는 호출자가 별도로 채워 넣는다.
    """
    flip_y = engine in _FLIP_Y_ENGINES
    render_meta = render_meta or {}

    result: dict[str, Any] = {"schema_version": "0.4"}

    if graph.get("_meta"):
        result["_meta"] = graph["_meta"]

    image_size = graph.get("image_size_px") or render_meta.get("image_size_px")
    scene_h = 0
    if isinstance(image_size, (list, tuple)) and len(image_size) >= 2:
        try:
            scene_w = int(image_size[0])
            scene_h = int(image_size[1])
            result["scene"] = {"width": scene_w, "height": scene_h}
        except (TypeError, ValueError):
            pass

    dxf_bbox = render_meta.get("dxf_bbox") or graph.get("dxf_bbox")
    if dxf_bbox:
        result["dxf_bbox"] = dxf_bbox

    # ---------- nodes ----------
    id_remap: dict[str, str] = {}
    skipped_text_ids: set[str] = set()
    nodes_out: list[dict[str, Any]] = []
    annotations_out: list[dict[str, Any]] = []
    for idx, node in enumerate(graph.get("nodes") or []):
        old_id = node.get("node_id") or node.get("id") or ""

        if _is_text_only_node(node):
            if old_id:
                skipped_text_ids.add(old_id)
            x, y, w, h = _bbox_to_xywh(node.get("bbox_px"), scene_h, flip_y)
            text = _resolve_text_annotation(node)
            if text:
                annotations_out.append({
                    "id": _unify_id(old_id, "T", len(annotations_out)),
                    "text": text,
                    "x": x,
                    "y": y,
                    "width": w,
                    "height": h,
                    "z_index": 40,
                })
            continue

        new_id = _unify_id(old_id, "S", idx)
        id_remap[old_id] = new_id

        class_name = (
            node.get("fine_class")
            or node.get("class_final")
            or node.get("symbol_type")
            or ""
        )

        x, y, w, h = _bbox_to_xywh(node.get("bbox_px"), scene_h, flip_y)

        alias = _resolve_alias(class_name)
        node_type    = alias[0] if alias else "symbol"
        template_key = alias[1] if alias else "generic"
        asset_key    = alias[2] if alias else ""

        category = _derive_category(class_name, node.get("category") or node.get("fe_category"))
        symbol_type = (
            re.sub(r"[\s\-()]+", "_", class_name).upper().strip("_")
            if class_name else None
        )

        tag = node.get("matched_tag_text") or node.get("tag") or node.get("label") or ""
        confidence = _coerce_confidence(
            node.get("fine_conf"),
            node.get("category_conf"),
            node.get("confidence"),
        )

        out: dict[str, Any] = {
            "id": new_id,
            "type": node_type,
            "template_key": template_key,
            "symbol_asset_key": asset_key,
            "category": category,
            "symbol_type": symbol_type,
            "tag": tag,
            "label": tag,
            "x": x,
            "y": y,
            "width": w,
            "height": h,
            "rotation": _coerce_rotation(node.get("rotation")),
        }
        if confidence is not None:
            out["confidence"] = confidence

        # SSH precision reference 보존 필드 — 디버그/품질 metric/UI 검색 기능 위해 유지.
        # frontend 가 쓰지 않더라도 backend 진단·평가에서 가치 큼.
        for k in ("essential", "essential_conf", "category_conf",
                  "pipe_groups", "reachable_symbols"):
            if k in node and node[k] is not None:
                out[k] = node[k]

        # None/빈문자 정리
        nodes_out.append({k: v for k, v in out.items() if v is not None and v != ""})

    result["nodes"] = nodes_out
    if annotations_out:
        result["annotations"] = annotations_out

    # ---------- edges ----------
    edges_out: list[dict[str, Any]] = []
    for idx, edge in enumerate(graph.get("edges") or []):
        old_id = edge.get("edge_id") or edge.get("id") or ""
        new_id = _unify_id(old_id, "E", idx)

        from_raw = edge.get("from_node") or edge.get("from") or edge.get("source") or ""
        to_raw = edge.get("to_node") or edge.get("to") or edge.get("target") or ""
        if from_raw in skipped_text_ids or to_raw in skipped_text_ids:
            continue

        from_node = id_remap.get(from_raw, from_raw) if from_raw else ""
        to_node = id_remap.get(to_raw, to_raw) if to_raw else ""

        segments = _polyline_to_segments(
            edge.get("polyline_px") or edge.get("pipe_segments") or [],
            scene_h,
            flip_y,
        )

        edge_out: dict[str, Any] = {
            "id": new_id,
            "from": from_node,
            "to": to_node,
            "pipe_segments": segments,
            "direction": edge.get("direction", "undirected"),
        }
        # SSH reference 보존 필드 — 텍스트 검색·연결 결함 인식·DXF 메타.
        for k in ("status", "group_status", "pipe_group_id", "logical_group_id",
                  "length_px", "line_numbers", "line_sizes", "layers"):
            if k in edge and edge[k] is not None:
                edge_out[k] = edge[k]
        edges_out.append(edge_out)

    result["edges"] = edges_out

    # ---------- groups (pipe union-find) ----------
    # ai_graph_schema.md 상 필수 — strict 처럼 빈 리스트로 emit 하는 엔진에서도
    # 키 자체는 보존해야 함 (Unity JsonUtility 가 키 누락에 민감, FE 회귀 유발).
    result["groups"] = list(graph.get("groups") or [])

    # ---------- stats (요약 metric) ----------
    # 동일하게 빈 dict 라도 키 보존 — 엔진간 결과 shape 일관성 위해.
    result["stats"] = dict(graph.get("stats") or {})

    return result
