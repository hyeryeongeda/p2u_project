"""
M2. CAD/DXF 파싱 모듈
- ezdxf 기반 DXF 구조 파싱
- DWG: ODA File Converter 경유 (ezdxf.addons.odafc)
- 추출 대상: INSERT, LINE, LWPOLYLINE, POLYLINE, TEXT, MTEXT, BLOCK, LAYER
"""
import math

try:
    import ezdxf
    from ezdxf.entities import Insert, Line, LWPolyline, Polyline, Text, MText
    EZDXF_AVAILABLE = True
except ImportError:
    EZDXF_AVAILABLE = False

try:
    from ezdxf.addons import odafc
    ODAFC_AVAILABLE = True
except (ImportError, AttributeError):
    ODAFC_AVAILABLE = False


def _get_layer_off(layer):
    """레이어 OFF 상태 확인 (property/method 양쪽 대응)"""
    v = layer.is_off
    return v() if callable(v) else v


def _get_layer_frozen(layer):
    """레이어 FROZEN 상태 확인 (property/method 양쪽 대응)"""
    v = layer.is_frozen
    return v() if callable(v) else v


def _extract_inserts(msp, visible_layers):
    """INSERT 엔티티 추출 (심볼 후보)"""
    inserts = []
    for i, entity in enumerate(msp.query("INSERT")):
        if entity.dxf.layer not in visible_layers:
            continue
        attribs = {}
        for attrib in entity.attribs:
            attribs[attrib.dxf.tag] = attrib.dxf.text
        # constant ATTDEF도 포함
        try:
            block = entity.doc.blocks.get(entity.dxf.name)
            if block is not None:
                for attdef in block.query("ATTDEF"):
                    if attdef.dxf.tag not in attribs:
                        attribs[attdef.dxf.tag] = attdef.dxf.get("text", "")
        except Exception:
            pass

        inserts.append({
            "index": i,
            "block_name": entity.dxf.name,
            "position": {
                "x": entity.dxf.insert.x,
                "y": entity.dxf.insert.y,
            },
            "xscale": entity.dxf.get("xscale", 1.0),
            "yscale": entity.dxf.get("yscale", 1.0),
            "rotation": entity.dxf.get("rotation", 0.0),
            "layer": entity.dxf.layer,
            "attribs": attribs,
            "_entity": entity,  # virtual_entities용 참조 (직렬화 X)
        })
    return inserts


def _extract_lines(msp, visible_layers):
    """LINE 엔티티 추출"""
    lines = []
    for entity in msp.query("LINE"):
        if entity.dxf.layer not in visible_layers:
            continue
        lines.append({
            "start": {"x": entity.dxf.start.x, "y": entity.dxf.start.y},
            "end": {"x": entity.dxf.end.x, "y": entity.dxf.end.y},
            "layer": entity.dxf.layer,
        })
    return lines


def _extract_polylines(msp, visible_layers):
    """LWPOLYLINE / POLYLINE 추출 → 세그먼트 분해용 원시 데이터"""
    polylines = []

    for entity in msp.query("LWPOLYLINE"):
        if entity.dxf.layer not in visible_layers:
            continue
        points = []
        for x, y, *_ in entity.get_points(format="xyb"):
            points.append({"x": x, "y": y})
        if entity.closed and len(points) > 1:
            points.append(points[0])
        polylines.append({
            "points": points,
            "layer": entity.dxf.layer,
            "is_closed": entity.closed,
        })

    for entity in msp.query("POLYLINE"):
        if entity.dxf.layer not in visible_layers:
            continue
        try:
            points = [{"x": v.dxf.location.x, "y": v.dxf.location.y}
                      for v in entity.vertices]
        except Exception:
            continue
        if entity.is_closed and len(points) > 1:
            points.append(points[0])
        polylines.append({
            "points": points,
            "layer": entity.dxf.layer,
            "is_closed": entity.is_closed,
        })

    return polylines


def _extract_texts(msp, visible_layers):
    """TEXT / MTEXT 엔티티 추출"""
    texts = []

    for entity in msp.query("TEXT"):
        if entity.dxf.layer not in visible_layers:
            continue
        texts.append({
            "content": entity.dxf.text,
            "position": {
                "x": entity.dxf.insert.x,
                "y": entity.dxf.insert.y,
            },
            "height": entity.dxf.height,
            "rotation": entity.dxf.get("rotation", 0.0),
            "layer": entity.dxf.layer,
            "type": "TEXT",
        })

    for entity in msp.query("MTEXT"):
        if entity.dxf.layer not in visible_layers:
            continue
        texts.append({
            "content": entity.text,  # MTEXT는 .text 프로퍼티로 서식 제거된 텍스트
            "position": {
                "x": entity.dxf.insert.x,
                "y": entity.dxf.insert.y,
            },
            "height": entity.dxf.char_height,
            "rotation": entity.dxf.get("rotation", 0.0),
            "layer": entity.dxf.layer,
            "type": "MTEXT",
        })

    return texts


def _extract_blocks(doc):
    """BLOCK 정의 추출"""
    blocks = {}
    for block in doc.blocks:
        if block.name.startswith("*"):  # 익명 블록 (*Model_Space 등) 스킵
            continue
        sub_entities = []
        attdefs = []
        for entity in block:
            dxftype = entity.dxftype()
            if dxftype == "ATTDEF":
                attdefs.append({
                    "tag": entity.dxf.tag,
                    "default": entity.dxf.get("text", ""),
                    "prompt": entity.dxf.get("prompt", ""),
                })
            elif dxftype == "LINE":
                sub_entities.append({
                    "type": "LINE",
                    "start": {"x": entity.dxf.start.x, "y": entity.dxf.start.y},
                    "end": {"x": entity.dxf.end.x, "y": entity.dxf.end.y},
                })
            elif dxftype == "ARC":
                sub_entities.append({
                    "type": "ARC",
                    "center": {"x": entity.dxf.center.x, "y": entity.dxf.center.y},
                    "radius": entity.dxf.radius,
                    "start_angle": entity.dxf.start_angle,
                    "end_angle": entity.dxf.end_angle,
                })
            elif dxftype == "CIRCLE":
                sub_entities.append({
                    "type": "CIRCLE",
                    "center": {"x": entity.dxf.center.x, "y": entity.dxf.center.y},
                    "radius": entity.dxf.radius,
                })

        base = block.base_point
        blocks[block.name] = {
            "base_point": {"x": base.x, "y": base.y},
            "entities": sub_entities,
            "attdefs": attdefs,
            "entity_count": len(sub_entities),
        }
    return blocks


def _extract_layers(doc):
    """레이어 정보 추출"""
    layers = {}
    for layer in doc.layers:
        linetype = "Continuous"
        try:
            linetype = layer.dxf.linetype
        except Exception:
            pass
        layers[layer.dxf.name] = {
            "color": layer.color,
            "linetype": linetype,
            "is_off": _get_layer_off(layer),
            "is_frozen": _get_layer_frozen(layer),
        }
    return layers


def _compute_extents(inserts, lines, polylines, texts):
    """전체 도면 범위 계산"""
    all_x = []
    all_y = []

    for ins in inserts:
        all_x.append(ins["position"]["x"])
        all_y.append(ins["position"]["y"])

    for line in lines:
        all_x.extend([line["start"]["x"], line["end"]["x"]])
        all_y.extend([line["start"]["y"], line["end"]["y"]])

    for pl in polylines:
        for pt in pl["points"]:
            all_x.append(pt["x"])
            all_y.append(pt["y"])

    for txt in texts:
        all_x.append(txt["position"]["x"])
        all_y.append(txt["position"]["y"])

    if not all_x:
        return {"min_x": 0, "min_y": 0, "max_x": 1, "max_y": 1}

    return {
        "min_x": min(all_x),
        "min_y": min(all_y),
        "max_x": max(all_x),
        "max_y": max(all_y),
    }


def parse_dxf(dxf_path):
    """
    DXF 파일을 파싱하여 구조화된 엔티티 데이터를 반환한다.

    Args:
        dxf_path: DXF 또는 DWG 파일 경로

    Returns:
        dict: {inserts, lines, polylines, texts, blocks, layers, extents, units}
    """
    if not EZDXF_AVAILABLE:
        raise ImportError(
            "ezdxf가 설치되지 않았습니다. 설치: pip install ezdxf"
        )

    path_str = str(dxf_path)

    # DWG인 경우 ODA 변환 시도
    if path_str.lower().endswith(".dwg"):
        if not ODAFC_AVAILABLE:
            raise ImportError(
                "DWG 파일을 읽으려면 ODA File Converter가 필요합니다.\n"
                "다운로드: https://www.opendesign.com/guestfiles/oda_file_converter"
            )
        doc = odafc.readfile(path_str)
    else:
        try:
            doc = ezdxf.readfile(path_str)
        except ezdxf.DXFStructureError:
            print(f"[M2] DXF 구조 오류 감지, recover 모드로 재시도...")
            doc, auditor = ezdxf.recover.readfile(path_str)
            if auditor.has_errors:
                print(f"[M2] 복구 후에도 {len(auditor.errors)}개 오류 남음")

    msp = doc.modelspace()

    # 레이어 정보 추출 + 표시 레이어 필터
    layers = _extract_layers(doc)
    visible_layers = {name for name, info in layers.items()
                      if not info["is_off"] and not info["is_frozen"]}
    # "0" 레이어는 항상 포함
    visible_layers.add("0")

    # 엔티티 추출
    inserts = _extract_inserts(msp, visible_layers)
    lines = _extract_lines(msp, visible_layers)
    polylines = _extract_polylines(msp, visible_layers)
    texts = _extract_texts(msp, visible_layers)

    # 블록 정의
    blocks = _extract_blocks(doc)

    # 도면 범위
    try:
        ext_min = doc.header.get("$EXTMIN", None)
        ext_max = doc.header.get("$EXTMAX", None)
        if ext_min is not None and ext_max is not None:
            extents = {
                "min_x": ext_min.x, "min_y": ext_min.y,
                "max_x": ext_max.x, "max_y": ext_max.y,
            }
        else:
            extents = _compute_extents(inserts, lines, polylines, texts)
    except Exception:
        extents = _compute_extents(inserts, lines, polylines, texts)

    # 단위
    try:
        unit_code = doc.header.get("$INSUNITS", 0)
        unit_map = {0: "unitless", 1: "inches", 2: "feet", 4: "mm", 5: "cm", 6: "m"}
        units = unit_map.get(unit_code, f"code_{unit_code}")
    except Exception:
        units = "unknown"

    return {
        "inserts": inserts,
        "lines": lines,
        "polylines": polylines,
        "texts": texts,
        "blocks": blocks,
        "layers": layers,
        "extents": extents,
        "units": units,
    }
