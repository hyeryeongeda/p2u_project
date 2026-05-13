"""§D2 — symbol port 위치 추정 (class 별 정밀화).

cls_v1 (7-class) 결과를 받아 클래스별 port 사전 적용.
- VALVE: 양 끝 (수평/수직 자동 판정 — bbox 가로/세로 비율)
- INSTRUMENT: 보통 top (계기 위쪽 wire). bbox 작으면 4면도 fallback.
- TANK: 4면 모두
- FITTING: 4 모서리 (보수)
- EQUIPMENT: top + bottom (큰 장비 수직 흐름)
- ALARM: top
- OTHER: 4 모서리

class 정보 없거나 confidence 낮으면 fallback = 4 모서리 중심 (이전 default).
"""
from __future__ import annotations


def bbox_4ports(box) -> list[tuple[str, tuple[float, float]]]:
    """bbox 4 모서리 중심점 (default fallback)."""
    x1, y1, x2, y2 = box
    if x1 > x2: x1, x2 = x2, x1
    if y1 > y2: y1, y2 = y2, y1
    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2
    return [("top", (cx, y1)), ("right", (x2, cy)),
            ("bottom", (cx, y2)), ("left", (x1, cy))]


# 호환성 alias
bbox_ports = bbox_4ports


def _is_horizontal(box) -> bool:
    """bbox 가 가로형 (w > h) 인가."""
    x1, y1, x2, y2 = box
    return abs(x2 - x1) >= abs(y2 - y1)


def class_aware_ports(box, class_name: str | None) -> list[tuple[str, tuple[float, float]]]:
    """class 별 port 위치. class 없거나 OTHER 는 4 모서리.

    Returns:
        [(port_name, (px, py)), ...]
    """
    x1, y1, x2, y2 = box
    if x1 > x2: x1, x2 = x2, x1
    if y1 > y2: y1, y2 = y2, y1
    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2

    # 모든 class 에 4 모서리 default 보장 + 도메인 우선 port 만 가산점
    # (이전: 클래스별로 port 줄여서 매칭 기회 손실 — 회귀)
    base = bbox_4ports(box)

    if class_name == "VALVE":
        # 4 모서리 + 양 끝 강조 (좌우 또는 상하 — 가로/세로 추정)
        if _is_horizontal(box):
            return base + [("left_strong", (x1, cy)), ("right_strong", (x2, cy))]
        else:
            return base + [("top_strong", (cx, y1)), ("bottom_strong", (cx, y2))]

    # 그 외 class 는 4 모서리 default — class 정보가 매칭 차단을 안 함
    return base

