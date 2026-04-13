"""
M5. 배관(선) 검출 모듈 (Mockup)
- 방식: 심볼 영역 마스킹 → Canny Edge → Hough Transform
- 도메인 무관하게 동작 (직선 검출)
"""
import cv2
import numpy as np

from modules.utils import load_image_as_gray


def detect_lines(image_path, symbols,
                 canny_low=50, canny_high=150,
                 hough_threshold=80, min_line_length=50, max_line_gap=10):
    """
    이미지에서 배관 라인을 검출한다.

    Args:
        image_path: 입력 이미지 경로
        symbols: M4에서 탐지한 심볼 리스트 (마스킹용)

    Returns:
        pipes: 검출된 라인 세그먼트 리스트
        stats: 통계 정보
    """
    # utils로 통일 — LA/RGBA 알파 채널을 흰 배경에 합성한 grayscale
    gray = load_image_as_gray(image_path)

    # 심볼 영역 마스킹 (흰색으로 덮기)
    masked = gray.copy()
    for sym in symbols:
        bbox = sym["bbox"]
        x1, y1 = bbox["x"], bbox["y"]
        x2, y2 = x1 + bbox["width"], y1 + bbox["height"]
        cv2.rectangle(masked, (x1, y1), (x2, y2), 255, -1)

    # Canny Edge
    edges = cv2.Canny(masked, canny_low, canny_high)

    # Hough Transform
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180,
        threshold=hough_threshold,
        minLineLength=min_line_length,
        maxLineGap=max_line_gap,
    )

    pipes = []
    if lines is not None:
        for i, line in enumerate(lines):
            x1, y1, x2, y2 = line[0]
            length = float(np.hypot(x2 - x1, y2 - y1))
            # 각도 계산 (degree, 0~180)
            angle = float(np.degrees(np.arctan2(y2 - y1, x2 - x1))) % 180
            pipes.append({
                "id": f"PIPE_{i+1:03d}",
                "start": {"x": int(x1), "y": int(y1)},
                "end": {"x": int(x2), "y": int(y2)},
                "length": length,
                "angle": angle,
                "type": "solid",  # 목업에서는 실선/점선 구분 생략
            })

    stats = {
        "num_lines_raw": len(pipes),
        "canny_low": canny_low,
        "canny_high": canny_high,
        "hough_threshold": hough_threshold,
    }
    return pipes, stats
