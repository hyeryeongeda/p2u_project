"""
M6-CAD. 텍스트 추출 모듈 (DXF TEXT/MTEXT/ATTRIB → 텍스트 리스트)
- TEXT/MTEXT → 독립 텍스트 엔티티
- INSERT의 ATTRIB → 태그번호 (부모 심볼에 자동 매핑)
- TAG_PATTERNS 재사용 (m6_ocr.py의 classify_tag)
"""
import re


# P&ID 태그 패턴 (m6_ocr.py와 동일, 독립적으로 정의하여 의존성 제거)
TAG_PATTERNS = {
    "valve": re.compile(r"^V[-_]?\d+[A-Z]?$", re.I),
    "flow_indicator": re.compile(r"^FI[-_]?\d+[A-Z]?$", re.I),
    "flow_transmitter": re.compile(r"^FT[-_]?\d+[A-Z]?$", re.I),
    "pressure_indicator": re.compile(r"^PI[-_]?\d+[A-Z]?$", re.I),
    "pressure_transmitter": re.compile(r"^PT[-_]?\d+[A-Z]?$", re.I),
    "temperature_indicator": re.compile(r"^TI[-_]?\d+[A-Z]?$", re.I),
    "temperature_transmitter": re.compile(r"^TT[-_]?\d+[A-Z]?$", re.I),
    "level_indicator": re.compile(r"^LI[-_]?\d+[A-Z]?$", re.I),
    "level_transmitter": re.compile(r"^LT[-_]?\d+[A-Z]?$", re.I),
    "pump": re.compile(r"^P[-_]?\d+[A-Z]?$", re.I),
    "tank": re.compile(r"^T[-_]?\d+[A-Z]?$", re.I),
    "heat_exchanger": re.compile(r"^(HX|E)[-_]?\d+[A-Z]?$", re.I),
    "compressor": re.compile(r"^C[-_]?\d+[A-Z]?$", re.I),
}


def _classify_tag(text):
    """텍스트가 P&ID 태그 패턴에 매칭되는지 확인"""
    text_clean = text.strip().replace(" ", "")
    for tag_type, pattern in TAG_PATTERNS.items():
        if pattern.match(text_clean):
            return tag_type
    return None


def _estimate_text_bbox(position, height, content):
    """텍스트 바운딩 박스 추정 (텍스트 높이 + 글자 수 기반)"""
    char_width = height * 0.6
    est_width = max(char_width * len(content), height)
    return {
        "x": position["x"],
        "y": position["y"] - height * 0.5,  # 수직 중앙 기준
        "width": est_width,
        "height": height,
    }


def extract_texts(texts_raw, inserts):
    """
    DXF TEXT/MTEXT + INSERT ATTRIB → 텍스트 리스트

    Args:
        texts_raw: m2_cad_parse의 texts 리스트
        inserts: m2_cad_parse의 inserts 리스트

    Returns:
        texts: 기존 vision path와 호환되는 텍스트 리스트
        info: 추출 통계
    """
    texts = []
    idx = 0

    # TEXT / MTEXT 엔티티
    for t in texts_raw:
        content = t["content"].strip()
        if not content:
            continue
        idx += 1
        height = t.get("height", 2.5)
        bbox = _estimate_text_bbox(t["position"], height, content)

        texts.append({
            "id": f"TXT_{idx:03d}",
            "content": content,
            "confidence": 1.0,
            "bbox": bbox,
            "center": {
                "x": t["position"]["x"] + bbox["width"] * 0.5,
                "y": t["position"]["y"],
            },
            "tag_type": _classify_tag(content),
            "source": "text_entity",
            "mapped_to": None,
            "layer": t.get("layer", "0"),
        })

    text_entity_count = idx

    # INSERT의 ATTRIB → 태그번호
    for i, ins in enumerate(inserts):
        attribs = ins.get("attribs", {})
        if not attribs:
            continue
        sym_id = f"SYM_{i+1:03d}"  # m4_cad_symbol과 동일한 ID 체계
        for tag_name, tag_value in attribs.items():
            value = str(tag_value).strip()
            if not value:
                continue
            idx += 1
            # ATTRIB 위치는 INSERT 위치 기준 (정확한 위치는 ATTRIB 엔티티에 있으나
            # m2에서 별도 추출하지 않으므로 INSERT 위치 사용)
            pos = ins["position"]
            height = 2.5  # 기본 텍스트 높이
            bbox = _estimate_text_bbox(pos, height, value)

            texts.append({
                "id": f"TXT_{idx:03d}",
                "content": value,
                "confidence": 1.0,
                "bbox": bbox,
                "center": {"x": pos["x"], "y": pos["y"]},
                "tag_type": _classify_tag(value),
                "source": "attrib",
                "mapped_to": sym_id,  # ATTRIB은 부모 INSERT에 자동 매핑
                "attrib_tag": tag_name,
                "layer": ins.get("layer", "0"),
            })

    info = {
        "engine": "cad_structural",
        "text_entities": text_entity_count,
        "attrib_texts": idx - text_entity_count,
        "total": idx,
        "gpu_used": False,
    }

    return texts, info
