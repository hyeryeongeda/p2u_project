"""
M9. XML 출력 모듈 (Mockup)
- 표준 라이브러리 xml.etree.ElementTree 사용
- Pretty print 출력
- 스키마: PIDDocument > Metadata, Symbols, Pipes, Texts, Topology
"""
import xml.etree.ElementTree as ET
from xml.dom import minidom
from datetime import datetime
from pathlib import Path


def _pretty_xml(element):
    """XML Element를 들여쓰기된 문자열로 변환"""
    rough = ET.tostring(element, encoding="utf-8")
    return minidom.parseString(rough).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


def _coord(v):
    """좌표 값을 문자열로 변환 (int이면 정수, float이면 소수점 1자리)"""
    if isinstance(v, float):
        return f"{v:.1f}"
    return str(v)


def export_xml(symbols, pipes, texts, connections,
               source_file, image_size, output_path,
               model_info=None, topology_stats=None):
    """
    인식 결과를 XML로 저장한다.

    Args:
        symbols, pipes, texts: M4, M5, M6 결과
        connections: M7의 연결 리스트
        source_file: 원본 파일명
        image_size: (width, height)
        output_path: 저장 경로
        model_info: M4 모델 정보 (dict, optional)
        topology_stats: M7 통계 (dict, optional)

    Returns:
        xml_str: 저장된 XML 문자열
    """
    root = ET.Element("PIDDocument")
    root.set("version", "0.1-mockup")

    # ===== Metadata =====
    meta = ET.SubElement(root, "Metadata")
    ET.SubElement(meta, "SourceFile").text = str(source_file)
    ET.SubElement(meta, "ParseDate").text = datetime.now().isoformat(timespec="seconds")
    size_el = ET.SubElement(meta, "ImageSize")
    size_el.set("width", str(image_size[0]))
    size_el.set("height", str(image_size[1]))
    ET.SubElement(meta, "TotalSymbols").text = str(len(symbols))
    ET.SubElement(meta, "TotalPipes").text = str(len(pipes))
    ET.SubElement(meta, "TotalTexts").text = str(len(texts))
    ET.SubElement(meta, "TotalConnections").text = str(len(connections))

    if model_info:
        model_el = ET.SubElement(meta, "SymbolDetectionModel")
        for k, v in model_info.items():
            model_el.set(k, str(v))

    if topology_stats:
        topo_meta = ET.SubElement(meta, "TopologyStats")
        for k, v in topology_stats.items():
            topo_meta.set(k, str(v))

    # ===== Symbols =====
    syms_el = ET.SubElement(root, "Symbols")
    for sym in symbols:
        s = ET.SubElement(syms_el, "Symbol")
        s.set("id", sym["id"])
        s.set("class", sym["class"])
        s.set("confidence", f"{sym['confidence']:.3f}")
        bb = ET.SubElement(s, "BoundingBox")
        bb.set("x", _coord(sym["bbox"]["x"]))
        bb.set("y", _coord(sym["bbox"]["y"]))
        bb.set("width", _coord(sym["bbox"]["width"]))
        bb.set("height", _coord(sym["bbox"]["height"]))
        c = ET.SubElement(s, "Center")
        c.set("x", _coord(sym["center"]["x"]))
        c.set("y", _coord(sym["center"]["y"]))
        if sym.get("tag"):
            ET.SubElement(s, "Tag").text = sym["tag"]

    # ===== Pipes =====
    pipes_el = ET.SubElement(root, "Pipes")
    for pipe in pipes:
        p = ET.SubElement(pipes_el, "Pipe")
        p.set("id", pipe["id"])
        p.set("type", pipe["type"])
        p.set("length", f"{pipe['length']:.1f}")
        p.set("angle", f"{pipe['angle']:.1f}")
        s_el = ET.SubElement(p, "Start")
        s_el.set("x", _coord(pipe["start"]["x"]))
        s_el.set("y", _coord(pipe["start"]["y"]))
        e_el = ET.SubElement(p, "End")
        e_el.set("x", _coord(pipe["end"]["x"]))
        e_el.set("y", _coord(pipe["end"]["y"]))
        if pipe.get("connected_from") and pipe.get("connected_to"):
            cs = ET.SubElement(p, "ConnectedSymbols")
            cs.set("from", pipe["connected_from"])
            cs.set("to", pipe["connected_to"])

    # ===== Texts =====
    texts_el = ET.SubElement(root, "Texts")
    for txt in texts:
        t = ET.SubElement(texts_el, "Text")
        t.set("id", txt["id"])
        t.set("confidence", f"{txt['confidence']:.3f}")
        if txt.get("tag_type"):
            t.set("tag_type", txt["tag_type"])
        ET.SubElement(t, "Content").text = txt["content"]
        bb = ET.SubElement(t, "BoundingBox")
        bb.set("x", _coord(txt["bbox"]["x"]))
        bb.set("y", _coord(txt["bbox"]["y"]))
        bb.set("width", _coord(txt["bbox"]["width"]))
        bb.set("height", _coord(txt["bbox"]["height"]))
        if txt.get("mapped_to"):
            ET.SubElement(t, "MappedTo").text = txt["mapped_to"]

    # ===== Topology =====
    topo_el = ET.SubElement(root, "Topology")
    for conn in connections:
        c = ET.SubElement(topo_el, "Connection")
        c.set("from", conn["from"])
        c.set("to", conn["to"])
        c.set("via", conn["via"])

    # ===== 저장 =====
    xml_str = _pretty_xml(root)
    Path(output_path).write_text(xml_str, encoding="utf-8")
    return xml_str
