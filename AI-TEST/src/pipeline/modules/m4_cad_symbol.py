"""
M4-CAD. 심볼 분류 모듈 (DXF INSERT → P&ID 클래스)
- 캐스케이드: ①블록명 규칙매핑 → ②ATTRIB 태그 세분류 → ③레이어 힌트 → ④미분류
- 출력 스키마: vision path M4와 동일
"""
import math
import re
import fnmatch
from pathlib import Path

import yaml


# ATTRIB 태그 접두사 → 세분류 매핑 (instrument_generic 해소용)
_TAG_PREFIX_MAP = {
    "FT": ("flow_transmitter", 19),
    "FI": ("flow_indicator", 20),
    "PT": ("pressure_transmitter", 21),
    "PI": ("pressure_indicator", 22),
    "LT": ("level_transmitter", 23),
    "LI": ("level_indicator", 24),
    "TT": ("temperature_transmitter", 25),
    "TI": ("temperature_indicator", 26),
    "FC": ("flow_controller", 27),
    "PC": ("pressure_controller", 27),
    "LC": ("level_controller", 27),
    "TC": ("temperature_controller", 27),
    "FCV": ("control_valve", 5),
    "PCV": ("control_valve", 5),
    "LCV": ("control_valve", 5),
    "TCV": ("control_valve", 5),
}

_TAG_RE = re.compile(r"^([A-Z]+)[-_]?\d+", re.I)


def _refine_by_attrib(cls_name, cls_id, attribs):
    """ATTRIB 태그번호로 instrument_generic/unknown을 세분류"""
    for tag_key in ("TAG", "TAGNO", "TAG_NUMBER", "LABEL"):
        val = attribs.get(tag_key, "")
        if not val:
            continue
        m = _TAG_RE.match(val.strip())
        if m:
            prefix = m.group(1).upper()
            # 긴 접두사 먼저 (FCV > FC > F)
            for p in sorted(_TAG_PREFIX_MAP.keys(), key=len, reverse=True):
                if prefix == p:
                    return _TAG_PREFIX_MAP[p]
    return cls_name, cls_id


_DEFAULT_MAPPING_PATH = Path(__file__).parent / "block_mapping.yaml"
_mapping_cache = {}


def _load_mapping(mapping_path=None):
    """블록 매핑 YAML 로드 (캐시)"""
    path = str(mapping_path or _DEFAULT_MAPPING_PATH)
    if path in _mapping_cache:
        return _mapping_cache[path]
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    _mapping_cache[path] = data
    return data


def _match_rules(name, rules):
    """이름을 규칙 리스트에 매칭 (first-match-wins)"""
    upper = name.upper()
    for rule in rules:
        if fnmatch.fnmatch(upper, rule["pattern"].upper()):
            return rule
    return None


def _compute_block_bbox(insert_data, blocks):
    """INSERT의 블록 정의에서 바운딩 박스 계산"""
    block_name = insert_data["block_name"]
    block = blocks.get(block_name)

    if block is None or not block["entities"]:
        # 블록 정의 없으면 기본 크기
        pos = insert_data["position"]
        return {
            "x": pos["x"] - 5.0,
            "y": pos["y"] - 5.0,
            "width": 10.0,
            "height": 10.0,
        }

    # 블록 내 엔티티에서 범위 계산
    xs, ys = [], []
    base = block["base_point"]
    for ent in block["entities"]:
        if ent["type"] == "LINE":
            xs.extend([ent["start"]["x"], ent["end"]["x"]])
            ys.extend([ent["start"]["y"], ent["end"]["y"]])
        elif ent["type"] in ("ARC", "CIRCLE"):
            r = ent["radius"]
            cx, cy = ent["center"]["x"], ent["center"]["y"]
            xs.extend([cx - r, cx + r])
            ys.extend([cy - r, cy + r])

    if not xs:
        pos = insert_data["position"]
        return {"x": pos["x"] - 5.0, "y": pos["y"] - 5.0, "width": 10.0, "height": 10.0}

    # 기본 범위 (블록 로컬 좌표, base_point 기준)
    local_min_x = min(xs) - base["x"]
    local_min_y = min(ys) - base["y"]
    local_max_x = max(xs) - base["x"]
    local_max_y = max(ys) - base["y"]

    # 스케일 적용
    sx = insert_data.get("xscale", 1.0)
    sy = insert_data.get("yscale", 1.0)
    local_min_x *= sx
    local_max_x *= sx
    local_min_y *= sy
    local_max_y *= sy

    # 스케일 반전 처리
    if local_min_x > local_max_x:
        local_min_x, local_max_x = local_max_x, local_min_x
    if local_min_y > local_max_y:
        local_min_y, local_max_y = local_max_y, local_min_y

    # 회전 적용
    rot = math.radians(insert_data.get("rotation", 0.0))
    if abs(rot) > 1e-6:
        corners = [
            (local_min_x, local_min_y),
            (local_max_x, local_min_y),
            (local_max_x, local_max_y),
            (local_min_x, local_max_y),
        ]
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        rotated_xs = [c[0] * cos_r - c[1] * sin_r for c in corners]
        rotated_ys = [c[0] * sin_r + c[1] * cos_r for c in corners]
        local_min_x = min(rotated_xs)
        local_max_x = max(rotated_xs)
        local_min_y = min(rotated_ys)
        local_max_y = max(rotated_ys)

    # 월드 좌표로 변환
    pos = insert_data["position"]
    world_x = pos["x"] + local_min_x
    world_y = pos["y"] + local_min_y
    width = local_max_x - local_min_x
    height = local_max_y - local_min_y

    return {
        "x": world_x,
        "y": world_y,
        "width": max(width, 0.1),
        "height": max(height, 0.1),
    }


def classify_symbols(inserts, blocks, layers, mapping_path=None):
    """
    INSERT 엔티티를 P&ID 심볼로 분류한다.

    Args:
        inserts: m2_cad_parse의 inserts 리스트
        blocks: m2_cad_parse의 blocks dict
        layers: m2_cad_parse의 layers dict
        mapping_path: block_mapping.yaml 경로 (None이면 기본 경로)

    Returns:
        symbols: 기존 vision path와 호환되는 심볼 리스트
        model_info: 분류 통계
    """
    mapping = _load_mapping(mapping_path)
    rules = mapping.get("rules", [])
    layer_hints = mapping.get("layer_hints", [])

    symbols = []
    stats = {"block_rule": 0, "block_rule_refined": 0, "layer_hint": 0, "unclassified": 0}

    for i, ins in enumerate(inserts):
        # 캐스케이드 1: 블록명 규칙 매칭
        matched = _match_rules(ins["block_name"], rules)
        if matched:
            cls_name = matched["class"]
            cls_id = matched["class_id"]
            confidence = 1.0
            source = "block_rule"
            stats["block_rule"] += 1

            # 캐스케이드 1.5: 상위 카테고리(instrument_generic 등)면 ATTRIB으로 세분류
            if cls_name in ("instrument_generic", "valve_generic", "pump_generic"):
                refined_name, refined_id = _refine_by_attrib(
                    cls_name, cls_id, ins.get("attribs", {}))
                if refined_name != cls_name:
                    cls_name = refined_name
                    cls_id = refined_id
                    source = "block_rule+attrib"
                    stats["block_rule_refined"] += 1
        else:
            # 캐스케이드 2: 레이어 힌트
            layer_matched = _match_rules(ins["layer"], layer_hints)
            if layer_matched and "class" in layer_matched:
                cls_name = layer_matched["class"]
                cls_id = layer_matched.get("class_id", -1)
                confidence = 0.8
                source = "layer_hint"
                stats["layer_hint"] += 1
                # 레이어 힌트도 ATTRIB으로 세분류 시도
                refined_name, refined_id = _refine_by_attrib(
                    cls_name, cls_id, ins.get("attribs", {}))
                if refined_name != cls_name:
                    cls_name = refined_name
                    cls_id = refined_id
                    confidence = 0.9
                    source = "layer_hint+attrib"
            else:
                cls_name = "unknown"
                cls_id = -1
                confidence = 0.5
                source = "unclassified"
                stats["unclassified"] += 1

        bbox = _compute_block_bbox(ins, blocks)

        symbols.append({
            "id": f"SYM_{i+1:03d}",
            "class": cls_name,
            "class_id": cls_id,
            "confidence": confidence,
            "bbox": bbox,
            "center": {
                "x": ins["position"]["x"],
                "y": ins["position"]["y"],
            },
            "source": source,
            "block_name": ins["block_name"],
            "rotation": ins.get("rotation", 0.0),
            "layer": ins["layer"],
            "attribs": ins.get("attribs", {}),
        })

    model_info = {
        "name": "cad_block_mapping",
        "version": mapping.get("version", "unknown"),
        "mode": "cascade",
        "total_inserts": len(inserts),
        "classified_by_block_rule": stats["block_rule"],
        "classified_by_layer_hint": stats["layer_hint"],
        "unclassified": stats["unclassified"],
    }

    return symbols, model_info
