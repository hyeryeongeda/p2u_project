# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""DXF Only 모델 — CAD 원본에서 부품을 직접 읽는다.

DXF only 방향 전환 (2026-05-08 확정):
  이 모듈이 박윤환 트랙의 핵심. AI 추측 없이 DXF INSERT 블록을
  직접 파싱하여 부품명·위치·태그·연결관계를 추출한다.

4가지 핵심 기능:
  1. INSERT 블록 추출 — 부품 종류, 위치, ATTRIB 태그
  2. 장비 분류 — 27종 블록명 → Valve/Sensor/Equipment/Fitting 카테고리
  3. 스마트 태그 매칭 — ATTRIB 결합(ID+TAG1) + 배관사이즈 필터링
  4. LINE 기반 연결 — LINE 엔드포인트로 실제 배관 연결 추적

좌표 처리:
  DXF를 PNG로 렌더링(표시용)하고, world 좌표→pixel 좌표 변환.
  이미지는 AI 입력이 아니라 웹 UI 표시용.
"""

from __future__ import annotations

import re
from pathlib import Path

import ezdxf
from ezdxf.math import Matrix44

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m2_cad.dxf_render import DxfRender, render_dxf
from pid_pipeline.m2_cad.insert_bbox import transform_local_bbox
from pid_pipeline.m4_symbol.label import Label
from pid_pipeline.m5_lines.line_segment import LineSegment
from pid_pipeline.m6_ocr.text_recognized import TextRecognized
from web.services.structure import build_structure

# ──────────────────────────────────────────────────────────────────────
# 1. 프레임/주석 블록 필터 (도면 틀, 화살표 등 비장비 블록)
# ──────────────────────────────────────────────────────────────────────
FRAME_BLOCK_NAMES: frozenset[str] = frozenset({
    "Template_A1", "WM_A1", "Revision", "_TagCircle", "AA",
    "ARROW",  # flow arrows — not equipment
    "027", "GENAXEH", "a",
})

# ──────────────────────────────────────────────────────────────────────
# 2. 장비 분류 테이블 — 27종 블록명 → 카테고리
# ──────────────────────────────────────────────────────────────────────
EQUIPMENT_CATEGORY: dict[str, str] = {
    # Valve (밸브류)
    "AV":           "Valve",
    "ACV":          "Valve",
    "FCV":          "Valve",
    "CV":           "Valve",
    "MV(NC)":       "Valve",
    "MV(NO)":       "Valve",
    "GATE":         "Valve",
    "TOV":          "Valve",
    "AV(F.O)":      "Valve",
    "AV(NO)":       "Valve",
    "BV":           "Valve",
    "3AV":          "Valve",
    "4WAYVALVE":    "Valve",
    "DAMPER(AIR)":  "Valve",
    "GF":           "Valve",       # globe/gate fitting
    # Sensor / Instrument (센서·계기)
    "ESH_si_lfi(S)":       "Sensor",
    "ESH_si_dcs(S)":       "Sensor",
    "ESH_LEVEL SENSOR-1":  "Sensor",
    "ESH_lk_p(S)":         "Sensor",
    "ESH_concent meter":   "Sensor",
    # Equipment (기기)
    "PUMP(BELLOWS)":           "Equipment",
    "ESH_HEAT EXCHANGER":      "Equipment",
    "ESH_Bubble Capture_BC":   "Equipment",
    "ESH_belp":                "Equipment",
    # Fitting (피팅·커넥터)
    "ESH_reducer":          "Fitting",
    "ESH_QUICK CONNECTOR":  "Fitting",
    "ESH_DI GUN":           "Fitting",
}

# ──────────────────────────────────────────────────────────────────────
# 3. 태그 접두어 → 장비 종류 매핑 (TEXT 기반 선 그림 부품 탐지용)
#    INSERT가 없는 부품도 태그 텍스트("AV03")로 종류·위치 확정
# ──────────────────────────────────────────────────────────────────────
TAG_PREFIX_TO_TYPE: dict[str, tuple[str, str]] = {
    # prefix → (block_type, category)
    "AV":   ("AV",          "Valve"),
    "ACV":  ("ACV",         "Valve"),
    "FCV":  ("FCV",         "Valve"),
    "CV":   ("CV",          "Valve"),
    "MV":   ("MV",          "Valve"),
    "TOV":  ("TOV",         "Valve"),
    "BV":   ("BV",          "Valve"),
    "GV":   ("GATE",        "Valve"),
    "FV":   ("FCV",         "Valve"),
    "DR":   ("Drain",       "Fitting"),
    "NP":   ("Nozzle",      "Fitting"),
    "CF":   ("Connector",   "Fitting"),
    "SL":   ("SampleLine",  "Fitting"),
    "EXH":  ("Exhaust",     "Fitting"),
    "AIRP": ("AirPurge",    "Fitting"),
    "BP":   ("ByPass",      "Equipment"),
    "BC":   ("BubbleCapture", "Equipment"),
    "PT":   ("ESH_si_lfi(S)", "Sensor"),
    "FT":   ("ESH_si_lfi(S)", "Sensor"),
    "TE":   ("ESH_si_lfi(S)", "Sensor"),
    "LS":   ("ESH_LEVEL SENSOR-1", "Sensor"),
    "LKS":  ("LeakSensor",  "Sensor"),
    "CM":   ("ESH_concent meter", "Sensor"),
    "PI":   ("ESH_si_dcs(S)", "Sensor"),
    "FI":   ("ESH_si_dcs(S)", "Sensor"),
    "TI":   ("ESH_si_dcs(S)", "Sensor"),
    "TIE":  ("ESH_si_dcs(S)", "Sensor"),
    "LA":   ("ESH_si_dcs(S)", "Sensor"),
}

_TAG_PREFIX_RE = re.compile(r'^([A-Z]{2,})(\d+)$')

# ──────────────────────────────────────────────────────────────────────
# 4. 배관 사이즈 패턴 (태그로 잡으면 안 되는 것들)
# ──────────────────────────────────────────────────────────────────────
_PIPE_SIZE_RE = re.compile(
    r'^[\d]+[/][\d]+["”]?$'   # "3/4"", "1/2""
    r'|^[\d]+["”]$'            # "1"", "2""
    r'|^%%C[\d.]+'                   # "%%C0.5" (diameter symbol)
    r'|^\([\d.]+L\)$'               # "(1.5L)" (volume)
)

def _is_equipment_tag(text: str) -> bool:
    """Return True if *text* looks like an equipment tag, not a pipe size."""
    if not text:
        return False
    # Reject pipe sizes
    if _PIPE_SIZE_RE.match(text):
        return False
    # Reject standalone numbers (sequence like "01", "02")
    if re.match(r'^\d{1,3}$', text):
        return False
    # Accept if it has letters (equipment tags have letters)
    return any(c.isalpha() for c in text)


def _block_local_bbox(
    doc, block_name: str,
) -> tuple[float, float, float, float] | None:
    """Compute the world-space AABB of a block's geometry in its local frame.

    Walks every drawable entity in the block and collects its 2D extents.
    Nested INSERTs are approximated by their own insert point — we
    accept some slop rather than recursing (depth rarely matters for
    valve-class symbols which are leaf blocks).
    """
    try:
        block = doc.blocks.get(block_name)
    except ezdxf.lldxf.const.DXFKeyError:
        return None
    if block is None:
        return None
    xs: list[float] = []
    ys: list[float] = []
    for e in block:
        t = e.dxftype()
        if t == "LINE":
            xs.extend((e.dxf.start.x, e.dxf.end.x))
            ys.extend((e.dxf.start.y, e.dxf.end.y))
        elif t == "CIRCLE":
            cx, cy = e.dxf.center.x, e.dxf.center.y
            r = e.dxf.radius
            xs.extend((cx - r, cx + r))
            ys.extend((cy - r, cy + r))
        elif t == "ARC":
            cx, cy = e.dxf.center.x, e.dxf.center.y
            r = e.dxf.radius
            xs.extend((cx - r, cx + r))
            ys.extend((cy - r, cy + r))
        elif t == "LWPOLYLINE":
            pts = list(e.vertices_in_wcs()) if hasattr(e, "vertices_in_wcs") else list(e)
            for p in pts:
                xs.append(p[0])
                ys.append(p[1])
        elif t in ("TEXT", "MTEXT"):
            xs.append(e.dxf.insert.x)
            ys.append(e.dxf.insert.y)
        elif t == "INSERT":
            xs.append(e.dxf.insert.x)
            ys.append(e.dxf.insert.y)
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def extract_symbols(
    doc, render: DxfRender,
) -> tuple[list[Label], dict[int, str]]:
    """INSERT entities → :class:`Label` list + id→attrib-tag map.

    The ATTRIB map lets downstream code skip text-proximity matching: if
    the INSERT itself carries a TAG attribute (e.g. ``ACV-179``), we
    already know what string belongs to the symbol without scanning
    nearby TEXT entities.
    """
    msp = doc.modelspace()
    labels: list[Label] = []
    attrib_tags: dict[int, str] = {}
    cache: dict[str, tuple[float, float, float, float] | None] = {}

    for idx, ins in enumerate(msp.query("INSERT")):
        name = ins.dxf.name
        if name in FRAME_BLOCK_NAMES:
            continue
        if name not in cache:
            cache[name] = _block_local_bbox(doc, name)
        local = cache[name]
        if local is None:
            # Fallback: 10x10 world unit box around insert point. Real
            # SSAFY valves are 3-5 world units so this over-reports; prefer
            # the computed bbox when available.
            ix, iy = ins.dxf.insert.x, ins.dxf.insert.y
            local = (ix - 5, iy - 5, ix + 5, iy + 5)
        # Apply the INSERT's transform (translation + rotation + scale)
        try:
            mat = ins.matrix44()
        except Exception:
            mat = Matrix44.translate(ins.dxf.insert.x, ins.dxf.insert.y, 0)
        world_bbox = transform_local_bbox(local, mat)
        px1, py1 = render.world_to_pixel(world_bbox[0], world_bbox[1])
        px2, py2 = render.world_to_pixel(world_bbox[2], world_bbox[3])

        # Harvest ATTRIB values — SEMES drawings use ID+TAG1 pattern:
        #   ID="PT", TAG1="01" → combined tag "PT-01"
        #   ID="FI", TAG1="03" → combined tag "FI-03"
        # Other patterns: single TAG attrib with full tag string.
        try:
            attrib_map: dict[str, str] = {}
            for a in ins.attribs:
                tag_name = str(getattr(a.dxf, "tag", "") or "").strip()
                txt = str(getattr(a.dxf, "text", "") or "").strip()
                if tag_name and txt:
                    attrib_map[tag_name] = txt

            # Smart combination: ID + TAG1 → "PT-01" style
            if "ID" in attrib_map and "TAG1" in attrib_map:
                combined = f"{attrib_map['ID']}-{attrib_map['TAG1']}"
                attrib_tags[idx] = combined
            elif "TAG" in attrib_map:
                attrib_tags[idx] = attrib_map["TAG"]
            elif attrib_map:
                # Fallback: join all non-empty values
                parts = [v for v in attrib_map.values() if v]
                if parts:
                    attrib_tags[idx] = "-".join(parts)
        except Exception:
            pass

        labels.append(Label(
            id=idx,
            label=name,
            score=1.0,  # ground truth — 100% confidence by construction
            topX=min(px1, px2), topY=min(py1, py2),
            bottomX=max(px1, px2), bottomY=max(py1, py2),
        ))
    return labels, attrib_tags


def extract_texts(doc, render: DxfRender) -> list[TextRecognized]:
    """TEXT/MTEXT entities → :class:`TextRecognized` (pixel-space bboxes)."""
    msp = doc.modelspace()
    out: list[TextRecognized] = []

    # Rough character-width heuristic: DXF text height maps roughly to the
    # vertical extent, and most fonts have a character width of ~0.6× height.
    CHAR_WIDTH_RATIO = 0.6

    for t in msp.query("TEXT MTEXT"):
        if t.dxftype() == "TEXT":
            content = str(t.dxf.text).strip()
            h_world = float(getattr(t.dxf, "height", 2.5))
        else:
            content = str(t.text).strip()
            # MTEXT stores its "char_height" under char_height attr
            h_world = float(getattr(t.dxf, "char_height",
                                    getattr(t.dxf, "height", 2.5)))
        if not content:
            continue

        ix, iy = t.dxf.insert.x, t.dxf.insert.y
        # Estimate text width in world units from character count
        w_world = len(content) * h_world * CHAR_WIDTH_RATIO

        # DXF world Y is up; text insert is usually the baseline or bottom-left.
        # Map the four corners to pixels.
        x1, y1 = render.world_to_pixel(ix, iy)
        x2, y2 = render.world_to_pixel(ix + w_world, iy + h_world)
        out.append(TextRecognized(
            topX=min(x1, x2), topY=min(y1, y2),
            bottomX=max(x1, x2), bottomY=max(y1, y2),
            text=content,
        ))
    return out


def _find_symbol_aabb_near_tag(doc, tx, ty, h_world, search_r):
    """World-space AABB of small geometric primitives near (tx, ty).

    Aim: turn an orphan tag position into the bbox of the symbol it labels.
    Strategy:
      - collect LINE endpoints whose own segment is short (length <= 2*search_r),
        so we exclude long pipes that merely happen to start near the tag.
      - collect ARC/CIRCLE centers within search_r; expand by radius only if
        the radius is small (otherwise it is a vessel/frame, not a symbol).
      - collect LWPOLYLINE vertices within search_r.
    Falls back to a (tx +/- h_world*2.5) box when nothing nearby qualifies.
    """
    msp = doc.modelspace()
    xs, ys = [], []
    r2 = search_r * search_r
    long_thr = (search_r * 2.0) ** 2
    for e in msp.query("LINE"):
        sx, sy = e.dxf.start.x, e.dxf.start.y
        ex, ey = e.dxf.end.x, e.dxf.end.y
        if (sx - ex) ** 2 + (sy - ey) ** 2 > long_thr:
            continue
        for x, y in ((sx, sy), (ex, ey)):
            if (x - tx) ** 2 + (y - ty) ** 2 <= r2:
                xs.append(x); ys.append(y)
    for e in msp.query("ARC CIRCLE"):
        cx, cy = e.dxf.center.x, e.dxf.center.y
        if (cx - tx) ** 2 + (cy - ty) ** 2 > r2:
            continue
        r = e.dxf.radius
        if r <= search_r:
            xs.extend([cx - r, cx + r]); ys.extend([cy - r, cy + r])
        else:
            xs.append(cx); ys.append(cy)
    for e in msp.query("LWPOLYLINE"):
        for p in e.get_points("xy"):
            x, y = p[0], p[1]
            if (x - tx) ** 2 + (y - ty) ** 2 <= r2:
                xs.append(x); ys.append(y)
    if not xs or not ys:
        sz = h_world * 2.5
        return (tx - sz, ty - sz, tx + sz, ty + sz)
    bx1, by1, bx2, by2 = min(xs), min(ys), max(xs), max(ys)
    min_dim = h_world * 1.8
    pad = h_world * 0.4
    if (bx2 - bx1) < min_dim or (by2 - by1) < min_dim:
        cx, cy = (bx1 + bx2) / 2, (by1 + by2) / 2
        sz = h_world * 2.0
        return (cx - sz, cy - sz, cx + sz, cy + sz)
    return (bx1 - pad, by1 - pad, bx2 + pad, by2 + pad)


def extract_text_symbols(
    doc, render: DxfRender,
    insert_labels: list[Label],
    next_id: int,
    proximity_threshold: float = 15.0,
) -> tuple[list[Label], dict[int, str]]:
    """Detect raw-drawn symbols via orphan tag TEXT entities.

    If a TEXT like "AV03" exists but no INSERT block is nearby,
    the symbol was drawn with raw lines. The tag text itself tells us
    the equipment type and approximate position.

    Returns:
        labels: Label list (score=0.9, label=block_type from TAG_PREFIX_TO_TYPE)
        tag_texts: id → original tag text ("AV03", "DR08", …)
    """
    msp = doc.modelspace()

    # Collect INSERT world positions for proximity check
    insert_world_positions: list[tuple[float, float]] = []
    for ins in msp.query("INSERT"):
        if ins.dxf.name in FRAME_BLOCK_NAMES:
            continue
        insert_world_positions.append((ins.dxf.insert.x, ins.dxf.insert.y))

    detected: list[Label] = []
    tag_texts: dict[int, str] = {}
    seen_tags: set[str] = set()  # avoid duplicate tags
    cur_id = next_id

    for t in msp.query("TEXT MTEXT"):
        if t.dxftype() == "TEXT":
            content = str(t.dxf.text).strip()
            h_world = float(getattr(t.dxf, "height", 2.5))
        else:
            content = str(t.text).strip()
            h_world = float(getattr(t.dxf, "char_height",
                                    getattr(t.dxf, "height", 2.5)))
        if not content:
            continue

        # Match tag pattern: "AV03", "ACV179", "DR08", etc.
        m = _TAG_PREFIX_RE.match(content)
        if not m:
            continue
        prefix = m.group(1)
        if prefix not in TAG_PREFIX_TO_TYPE:
            continue

        # Check: is there an INSERT nearby in world space?
        tx, ty = t.dxf.insert.x, t.dxf.insert.y
        near_insert = False
        for ix, iy in insert_world_positions:
            if ((tx - ix) ** 2 + (ty - iy) ** 2) ** 0.5 <= proximity_threshold:
                near_insert = True
                break

        if near_insert:
            continue  # This tag belongs to an INSERT symbol, skip

        if content in seen_tags:
            continue  # Avoid duplicate
        seen_tags.add(content)

        # Create a synthetic Label for this text-detected symbol
        block_type, category = TAG_PREFIX_TO_TYPE[prefix]

        # Estimate bbox: gather geometry near the tag (LINE/ARC/CIRCLE/LWPOLY)
        search_r = max(8.0, h_world * 4.0)
        wx1, wy1, wx2, wy2 = _find_symbol_aabb_near_tag(doc, tx, ty, h_world, search_r)
        px1, py1 = render.world_to_pixel(wx1, wy1)
        px2, py2 = render.world_to_pixel(wx2, wy2)

        tag_texts[cur_id] = content
        detected.append(Label(
            id=cur_id,
            label=block_type,
            score=0.9,  # high confidence — tag text is ground truth
            topX=min(px1, px2), topY=min(py1, py2),
            bottomX=max(px1, px2), bottomY=max(py1, py2),
        ))
        cur_id += 1

    return detected, tag_texts


def extract_lines(doc, render: DxfRender) -> list[LineSegment]:
    """LINE (+ LWPOLYLINE segments) → :class:`LineSegment` (normalized [0,1]).

    build_structure / construct_graph expects normalized coords for lines.
    """
    msp = doc.modelspace()
    out: list[LineSegment] = []

    def _to_norm(wx: float, wy: float) -> tuple[float, float]:
        px, py = render.world_to_pixel(wx, wy)
        return (px / render.px_w, py / render.px_h)

    for e in msp.query("LINE"):
        x1, y1 = _to_norm(e.dxf.start.x, e.dxf.start.y)
        x2, y2 = _to_norm(e.dxf.end.x, e.dxf.end.y)
        out.append(LineSegment(startX=x1, startY=y1, endX=x2, endY=y2))

    # Expand LWPOLYLINEs into their segments so the graph has them as
    # first-class lines (they're how flow paths are usually drawn).
    for e in msp.query("LWPOLYLINE"):
        pts = [(p[0], p[1]) for p in e.get_points("xy")]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            sx, sy = _to_norm(ax, ay)
            ex, ey = _to_norm(bx, by)
            out.append(LineSegment(startX=sx, startY=sy, endX=ex, endY=ey))
        if getattr(e, "closed", False) and len(pts) >= 3:
            (ax, ay), (bx, by) = pts[-1], pts[0]
            sx, sy = _to_norm(ax, ay)
            ex, ey = _to_norm(bx, by)
            out.append(LineSegment(startX=sx, startY=sy, endX=ex, endY=ey))

    return out


def _find_nearest_tag(
    sym: Label,
    texts: list[TextRecognized],
    proximity_px: float,
) -> str:
    """Return the nearest *equipment tag* TEXT within *proximity_px*.

    Filters out pipe sizes ("3/4""), standalone numbers ("01"),
    and other non-tag text. Only returns text that looks like an
    actual equipment identifier (letters + numbers).
    """
    best_text = ""
    best_dist = float("inf")
    for t in texts:
        if not _is_equipment_tag(t.text):
            continue
        tcx = (t.topX + t.bottomX) / 2.0
        tcy = (t.topY + t.bottomY) / 2.0
        # inside bbox → immediate winner
        if sym.topX <= tcx <= sym.bottomX and sym.topY <= tcy <= sym.bottomY:
            return t.text
        dx = max(sym.topX - tcx, 0, tcx - sym.bottomX)
        dy = max(sym.topY - tcy, 0, tcy - sym.bottomY)
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < best_dist and dist <= proximity_px:
            best_dist = dist
            best_text = t.text
    return best_text


# Keep old name as alias for backward compatibility (hybrid_extract uses it)
_find_nearest_text = _find_nearest_tag


def _find_connections_by_lines(
    symbols: list[Label],
    doc,
    render: DxfRender,
    margin_world: float = 3.0,
) -> dict[int, list[int]]:
    """Build adjacency by LINE endpoint touching — real pipe connections.

    For each LINE/LWPOLYLINE in modelspace:
      - Check if each endpoint falls inside an INSERT's world-bbox (+ margin)
      - If both endpoints touch different INSERTs → those two are connected

    This replaces the naive proximity method with actual pipe topology.
    """
    msp = doc.modelspace()
    adj: dict[int, list[int]] = {s.id: [] for s in symbols}

    # Pre-compute world bboxes for each symbol
    # We need to recompute from DXF since Labels are in pixel space
    sym_world_bboxes: dict[int, tuple[float, float, float, float]] = {}
    cache: dict[str, tuple[float, float, float, float] | None] = {}
    insert_list = [ins for ins in msp.query("INSERT")
                   if ins.dxf.name not in FRAME_BLOCK_NAMES]

    sym_idx = 0
    sym_id_to_idx: dict[int, int] = {}
    for ins in insert_list:
        name = ins.dxf.name
        if name not in cache:
            cache[name] = _block_local_bbox(doc, name)
        local = cache[name]
        if local is None:
            ix, iy = ins.dxf.insert.x, ins.dxf.insert.y
            local = (ix - 5, iy - 5, ix + 5, iy + 5)
        try:
            mat = ins.matrix44()
        except Exception:
            mat = Matrix44.translate(ins.dxf.insert.x, ins.dxf.insert.y, 0)
        wb = transform_local_bbox(local, mat)
        # Find matching symbol by checking if this is the sym_idx-th non-frame INSERT
        if sym_idx < len(symbols):
            sid = symbols[sym_idx].id
            sym_world_bboxes[sid] = wb
            sym_id_to_idx[sid] = sym_idx
        sym_idx += 1

    def _point_in_bbox(px: float, py: float,
                       bbox: tuple[float, float, float, float]) -> bool:
        return (bbox[0] - margin_world <= px <= bbox[2] + margin_world and
                bbox[1] - margin_world <= py <= bbox[3] + margin_world)

    def _find_touching_symbol(px: float, py: float) -> int | None:
        """Return the symbol whose bbox center is closest to (px, py) AND
        whose bbox (with margin) actually contains the point.

        Picking the closest rather than the first match avoids attaching the
        same LINE endpoint to two stacked INSERT bboxes — the dominant cause
        of false INSERT+INSERT edges in task 10's GT review (instrument
        sensors in tight clusters were getting cross-linked).
        """
        best_id = None
        best_d2 = float("inf")
        for sid, bbox in sym_world_bboxes.items():
            if not _point_in_bbox(px, py, bbox):
                continue
            cx = 0.5 * (bbox[0] + bbox[2])
            cy = 0.5 * (bbox[1] + bbox[3])
            d2 = (px - cx) ** 2 + (py - cy) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_id = sid
        return best_id

    # Trace LINE endpoints
    # Layers known to carry non-piping artifacts (text underlines, annotation
    # bars, dimension marks). Excluding them removed the bulk of false edges in
    # task 10 edge-GT review where INSERT+INSERT precision was 0.696.
    NON_PIPE_LAYERS = {"TEXT", "TEXT_연결", "TXT", "DIM", "DIMENSION", "ANNOT",
                       "ANNOTATION", "HATCH", "TITLE"}
    # Short-LINE filter: instrument INSERTs sit close together and internal
    # detail lines (lengths ~1-3 world units) sometimes terminate inside the
    # margin (3.0) of a neighbouring instrument's bbox, creating a fake link.
    # Real pipe segments in SEMES drawings are typically >= 5 world units.
    MIN_PIPE_LEN = 2.5

    for line in msp.query("LINE"):
        if line.dxf.layer in NON_PIPE_LAYERS:
            continue
        sx, sy = line.dxf.start.x, line.dxf.start.y
        ex, ey = line.dxf.end.x, line.dxf.end.y
        if ((ex - sx) ** 2 + (ey - sy) ** 2) ** 0.5 < MIN_PIPE_LEN:
            continue
        sa = _find_touching_symbol(sx, sy)
        sb = _find_touching_symbol(ex, ey)
        if sa is not None and sb is not None and sa != sb:
            if sb not in adj[sa]:
                adj[sa].append(sb)
            if sa not in adj[sb]:
                adj[sb].append(sa)

    # Trace LWPOLYLINE segments
    for poly in msp.query("LWPOLYLINE"):
        if poly.dxf.layer in NON_PIPE_LAYERS:
            continue
        pts = [(p[0], p[1]) for p in poly.get_points("xy")]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 < MIN_PIPE_LEN:
                continue
            sa = _find_touching_symbol(ax, ay)
            sb = _find_touching_symbol(bx, by)
            if sa is not None and sb is not None and sa != sb:
                if sb not in adj[sa]:
                    adj[sa].append(sb)
                if sa not in adj[sb]:
                    adj[sb].append(sa)

    # Supplement: for symbols with 0 line connections, try proximity fallback
    # (some connections use short jumps without explicit LINE entities)
    min_side = min(render.px_w, render.px_h)
    proximity_px = max(20.0, min_side * 0.025)  # tighter than before
    for sym in symbols:
        if adj[sym.id]:
            continue  # already has line-based connections
        for other in symbols:
            if other.id == sym.id:
                continue
            dx = max(sym.topX - other.bottomX, 0, other.topX - sym.bottomX)
            dy = max(sym.topY - other.bottomY, 0, other.topY - sym.bottomY)
            if (dx * dx + dy * dy) ** 0.5 <= proximity_px:
                if other.id not in adj[sym.id]:
                    adj[sym.id].append(other.id)
                if sym.id not in adj[other.id]:
                    adj[other.id].append(sym.id)

    return adj


def _find_connections_by_proximity(
    symbols: list[Label],
    connect_radius_px: float = 60.0,
) -> dict[int, list[int]]:
    """Legacy proximity-based adjacency — kept for backward compatibility.

    Superseded by _find_connections_by_lines() which uses actual LINE
    endpoints for real pipe topology.
    """
    adj: dict[int, list[int]] = {s.id: [] for s in symbols}
    for i, a in enumerate(symbols):
        for b in symbols[i + 1:]:
            dx = max(a.topX - b.bottomX, 0, b.topX - a.bottomX)
            dy = max(a.topY - b.bottomY, 0, b.topY - a.bottomY)
            if (dx * dx + dy * dy) ** 0.5 <= connect_radius_px:
                adj[a.id].append(b.id)
                adj[b.id].append(a.id)
    return adj


def build_structure_from_dxf(dxf_path: str | Path, dpi: int = 200) -> dict:
    """DXF Only 모델 — CAD 원본에서 부품을 직접 읽는다.

    개선 v2 (2026-05-08):
      1. ATTRIB 스마트 결합: ID="PT" + TAG1="01" → "PT-01"
      2. 태그 필터링: 배관 사이즈("3/4"") 제외, 장비 태그만 매칭
      3. LINE 기반 연결: LINE 엔드포인트로 실제 배관 연결 추적
      4. 장비 분류: 27종 블록명 → Valve/Sensor/Equipment/Fitting

    모든 INSERT 심볼을 출력. construct_graph 우회. 필터링 없음.
    """
    doc = ezdxf.readfile(str(dxf_path))
    render = render_dxf(doc, dpi=dpi)

    # ── Phase 1: INSERT-based symbols (100% accurate) ────────────────
    insert_symbols, attrib_tags = extract_symbols(doc, render)
    texts = extract_texts(doc, render)
    lines = extract_lines(doc, render)

    # ── Phase 2: TEXT-based orphan detection (선 그림 부품) ───────────
    # next_id must exceed ALL insert symbol IDs (which have gaps due to
    # frame block filtering in enumerate).
    max_insert_id = max((s.id for s in insert_symbols), default=-1)
    text_symbols, text_tag_map = extract_text_symbols(
        doc, render, insert_symbols, next_id=max_insert_id + 1,
    )
    all_symbols = insert_symbols + text_symbols
    text_symbol_ids: set[int] = {s.id for s in text_symbols}

    # ── Connection: LINE endpoint 기반 (INSERT symbols only) ─────────
    adjacency = _find_connections_by_lines(insert_symbols, doc, render)

    # Extend adjacency for text-detected symbols (proximity to all).
    # Tight radius — 40px proved too generous on dense (3): each text-detected
    # symbol picked up ~10+ neighbours and (3) avg degree blew up to 12.
    # 15px keeps real adjacent valves connected but kills cross-cluster bleed.
    min_side = min(render.px_w, render.px_h)
    text_prox_px = max(15.0, min_side * 0.02)
    for ts in text_symbols:
        adjacency[ts.id] = []
    for ts in text_symbols:
        for other in all_symbols:
            if other.id == ts.id:
                continue
            dx = max(ts.topX - other.bottomX, 0, other.topX - ts.bottomX)
            dy = max(ts.topY - other.bottomY, 0, other.topY - ts.bottomY)
            if (dx * dx + dy * dy) ** 0.5 <= text_prox_px:
                if other.id not in adjacency[ts.id]:
                    adjacency[ts.id].append(other.id)
                if ts.id not in adjacency.setdefault(other.id, []):
                    adjacency[other.id].append(ts.id)

    sym_by_id = {s.id: s for s in all_symbols}

    # --- Tag proximity fallback 거리 ---
    proximity_px = max(40.0, min_side * 0.05)

    objects: list[dict] = []
    for sym in all_symbols:
        is_text_detected = sym.id in text_symbol_ids

        if is_text_detected:
            # Text-detected: tag comes from the TEXT entity itself
            tag = text_tag_map.get(sym.id, "")
            tag_source = "text_detected"
            tag_text_source = "orphan_tag"
        else:
            # INSERT-based: ATTRIB first, then nearest equipment tag TEXT
            tag = attrib_tags.get(sym.id, "")
            tag_source = "insert"
            tag_text_source = ""
            if tag:
                tag_text_source = "attrib"
            else:
                tag = _find_nearest_tag(sym, texts, proximity_px)
                if tag:
                    tag_text_source = "text_proximity"

        # Equipment category classification
        category = EQUIPMENT_CATEGORY.get(sym.label, "Unknown")
        if category == "Unknown" and is_text_detected:
            # text-detected symbols use TAG_PREFIX_TO_TYPE for category
            m = _TAG_PREFIX_RE.match(tag)
            if m and m.group(1) in TAG_PREFIX_TO_TYPE:
                category = TAG_PREFIX_TO_TYPE[m.group(1)][1]

        # Connection list
        connected: list[dict] = []
        for neighbour_id in adjacency.get(sym.id, []):
            nb = sym_by_id.get(neighbour_id)
            if nb:
                nb_cat = EQUIPMENT_CATEGORY.get(nb.label, "Unknown")
                if nb_cat == "Unknown" and nb.id in text_symbol_ids:
                    nb_tag = text_tag_map.get(nb.id, "")
                    nm = _TAG_PREFIX_RE.match(nb_tag)
                    if nm and nm.group(1) in TAG_PREFIX_TO_TYPE:
                        nb_cat = TAG_PREFIX_TO_TYPE[nm.group(1)][1]
                connected.append({
                    "id": nb.id,
                    "Model": nb.label,
                    "category": nb_cat,
                })

        objects.append({
            "Model": sym.label,
            "category": category,
            "Location": {
                "x": round((sym.topX + sym.bottomX) / 2.0, 1),
                "y": round((sym.topY + sym.bottomY) / 2.0, 1),
            },
            "bounding_box": {
                "topX": round(sym.topX, 1),
                "topY": round(sym.topY, 1),
                "bottomX": round(sym.bottomX, 1),
                "bottomY": round(sym.bottomY, 1),
            },
            "text_associated": tag,
            "tag_source": tag_source,
            "tag_text_source": tag_text_source,
            "Connected_object": [c["Model"] for c in connected],
            "connections_detail": connected,
            "id": sym.id,
        })

    # Category summary
    from collections import Counter
    cat_counts = Counter(o["category"] for o in objects)

    # Undirected edge list for graph consumers. Each edge appears once
    # (source < target) so downstream code can iterate without de-duping.
    object_ids = {o["id"] for o in objects}
    edges: list[dict] = []
    seen: set[tuple[int, int]] = set()
    for sym_id, neigh_ids in adjacency.items():
        if sym_id not in object_ids:
            continue
        for nid in neigh_ids:
            if nid not in object_ids or sym_id == nid:
                continue
            a, b = (sym_id, nid) if sym_id < nid else (nid, sym_id)
            if (a, b) in seen:
                continue
            seen.add((a, b))
            edges.append({"source": a, "target": b})

    structure = {
        "image": {"width": render.px_w, "height": render.px_h},
        "counts": {
            "symbols_insert": len(insert_symbols),
            "symbols_text_detected": len(text_symbols),
            "symbols_total": len(all_symbols),
            "lines": len(lines),
            "texts": len(texts),
            "assets": len(objects),
            "edges": len(edges),
            "raw_symbols": len(insert_symbols),
            "raw_texts": len(texts),
            "raw_lines": len(lines),
            "attrib_tagged": len(attrib_tags),
            "categories": dict(cat_counts),
        },
        "objects": objects,
        "edges": edges,
        "source": "dxf",
        "dxf_path": str(dxf_path),
    }

    return structure
