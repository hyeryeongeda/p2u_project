"""
M5-CAD. 배관 추출 모듈 (DXF LINE/POLYLINE → 파이프 세그먼트)
- LINE → 직접 세그먼트
- LWPOLYLINE/POLYLINE → 연속 점 쌍 분해
- 동일선상 세그먼트 병합
- BORDER/TEXT/ANNOTATION 레이어 자동 필터링
"""
import math
import fnmatch


def _segment_from_line(line_data, pipe_id):
    """LINE 엔티티 → 파이프 세그먼트"""
    sx, sy = line_data["start"]["x"], line_data["start"]["y"]
    ex, ey = line_data["end"]["x"], line_data["end"]["y"]
    dx, dy = ex - sx, ey - sy
    length = math.hypot(dx, dy)
    angle = math.degrees(math.atan2(abs(dy), abs(dx)))  # 0~90

    return {
        "id": pipe_id,
        "start": {"x": sx, "y": sy},
        "end": {"x": ex, "y": ey},
        "length": length,
        "angle": angle,
        "type": "solid",
        "layer": line_data.get("layer", "0"),
        "connected_from": None,
        "connected_to": None,
    }


def _segments_from_polyline(polyline_data, start_index):
    """POLYLINE → 연속 점 쌍으로 분해"""
    segments = []
    points = polyline_data["points"]
    layer = polyline_data.get("layer", "0")

    for i in range(len(points) - 1):
        p1 = points[i]
        p2 = points[i + 1]
        dx, dy = p2["x"] - p1["x"], p2["y"] - p1["y"]
        length = math.hypot(dx, dy)
        if length < 0.01:  # 너무 짧은 세그먼트 무시
            continue
        angle = math.degrees(math.atan2(abs(dy), abs(dx)))
        segments.append({
            "id": f"PIPE_{start_index + len(segments) + 1:03d}",
            "start": {"x": p1["x"], "y": p1["y"]},
            "end": {"x": p2["x"], "y": p2["y"]},
            "length": length,
            "angle": angle,
            "type": "solid",
            "layer": layer,
            "connected_from": None,
            "connected_to": None,
        })
    return segments


def _classify_line_type(layer_name, layers):
    """레이어의 linetype으로 배관 타입 결정"""
    layer_info = layers.get(layer_name, {})
    linetype = layer_info.get("linetype", "Continuous").upper()

    if "DASH" in linetype or "HIDDEN" in linetype:
        return "dashed"
    elif "CENTER" in linetype:
        return "center"
    elif "PHANTOM" in linetype:
        return "phantom"
    return "solid"


def _should_merge(seg1, seg2, angle_tol=2.0, gap_tol=1.0):
    """두 세그먼트가 동일선상이고 끝점이 가까운지 확인"""
    if abs(seg1["angle"] - seg2["angle"]) > angle_tol:
        return False
    # seg1의 end와 seg2의 start가 가까운지
    d = math.hypot(
        seg1["end"]["x"] - seg2["start"]["x"],
        seg1["end"]["y"] - seg2["start"]["y"],
    )
    return d < gap_tol


def _merge_collinear(segments, angle_tol=2.0, gap_tol=1.0):
    """동일선상 세그먼트 병합"""
    if not segments:
        return segments

    merged = [segments[0]]
    for seg in segments[1:]:
        if _should_merge(merged[-1], seg, angle_tol, gap_tol):
            # 병합: start 유지, end 업데이트
            prev = merged[-1]
            prev["end"] = seg["end"]
            dx = prev["end"]["x"] - prev["start"]["x"]
            dy = prev["end"]["y"] - prev["start"]["y"]
            prev["length"] = math.hypot(dx, dy)
        else:
            merged.append(seg)
    return merged


# 배관이 아닌 것으로 판단되는 레이어 패턴 (대소문자 무시)
_EXCLUDE_LAYER_PATTERNS = [
    "*BORDER*", "*TITLE*", "*ANNOTATION*", "*ANNO*",
    "*TEXT*", "*DIM*", "*DIMENSION*", "*HATCH*",
    "DEFPOINTS",
]


def _is_pipe_layer(layer_name):
    """배관 레이어인지 판별 (제외 패턴에 매칭되면 False)"""
    upper = layer_name.upper()
    for pattern in _EXCLUDE_LAYER_PATTERNS:
        if fnmatch.fnmatch(upper, pattern):
            return False
    return True


def extract_pipes(lines, polylines, layers):
    """
    DXF LINE/POLYLINE → 파이프 세그먼트 리스트

    Args:
        lines: m2_cad_parse의 lines 리스트
        polylines: m2_cad_parse의 polylines 리스트
        layers: m2_cad_parse의 layers dict

    Returns:
        pipes: 기존 vision path와 호환되는 파이프 리스트
        stats: 추출 통계
    """
    pipes = []
    pipe_idx = 0
    filtered_by_layer = 0

    # LINE 엔티티
    for line_data in lines:
        if not _is_pipe_layer(line_data.get("layer", "0")):
            filtered_by_layer += 1
            continue
        pipe_idx += 1
        seg = _segment_from_line(line_data, f"PIPE_{pipe_idx:03d}")
        seg["type"] = _classify_line_type(line_data.get("layer", "0"), layers)
        # 너무 짧은 선분 필터 (심볼 내부 geometry 가능성)
        if seg["length"] < 0.5:
            pipe_idx -= 1
            continue
        pipes.append(seg)

    raw_line_count = len(pipes)

    # POLYLINE 엔티티
    for pl in polylines:
        if not _is_pipe_layer(pl.get("layer", "0")):
            filtered_by_layer += 1
            continue
        new_segs = _segments_from_polyline(pl, pipe_idx)
        for seg in new_segs:
            seg["type"] = _classify_line_type(pl.get("layer", "0"), layers)
        pipe_idx += len(new_segs)
        pipes.extend(new_segs)

    raw_total = len(pipes)

    # 동일선상 병합 (같은 레이어 내에서만)
    by_layer = {}
    for pipe in pipes:
        layer = pipe.get("layer", "0")
        by_layer.setdefault(layer, []).append(pipe)

    merged_pipes = []
    for layer, segs in by_layer.items():
        # 각도 기준 정렬 후 병합
        segs.sort(key=lambda s: (s["angle"], s["start"]["x"], s["start"]["y"]))
        merged = _merge_collinear(segs)
        merged_pipes.extend(merged)

    # ID 재할당
    for i, pipe in enumerate(merged_pipes):
        pipe["id"] = f"PIPE_{i+1:03d}"

    stats = {
        "raw_lines": raw_line_count,
        "raw_polyline_segments": raw_total - raw_line_count,
        "raw_total": raw_total,
        "filtered_by_layer": filtered_by_layer,
        "after_merge": len(merged_pipes),
        "segments_merged": raw_total - len(merged_pipes),
    }

    return merged_pipes, stats
