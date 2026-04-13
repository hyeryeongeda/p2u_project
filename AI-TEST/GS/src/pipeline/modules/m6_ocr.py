"""
M6. OCR 모듈 (Mockup)
- 모델: EasyOCR (영문 기본, GPU 있으면 가속)
- P&ID 태그(V-101, FI-301 등) 정규식 분류 포함
"""
import re
import cv2
import numpy as np
import easyocr

from modules.utils import load_image_as_rgb

# P&ID 태그 패턴
TAG_PATTERNS = {
    "valve": re.compile(r"^V[-_]?\d+$", re.I),
    "flow_indicator": re.compile(r"^FI[-_]?\d+$", re.I),
    "pressure_indicator": re.compile(r"^PI[-_]?\d+$", re.I),
    "temperature_indicator": re.compile(r"^TI[-_]?\d+$", re.I),
    "pump": re.compile(r"^P[-_]?\d+$", re.I),
    "tank": re.compile(r"^T[-_]?\d+$", re.I),
    "level_indicator": re.compile(r"^LI[-_]?\d+$", re.I),
}


def classify_tag(text):
    """텍스트가 P&ID 태그 패턴에 매칭되는지 확인"""
    text_clean = text.strip().replace(" ", "")
    for tag_type, pattern in TAG_PATTERNS.items():
        if pattern.match(text_clean):
            return tag_type
    return None


def detect_text(image_path, use_gpu=True):
    """
    이미지에서 텍스트를 인식한다.

    Args:
        image_path: 입력 이미지 경로
        use_gpu: GPU 사용 여부 (CUDA 없으면 자동 False)

    Returns:
        texts: 인식된 텍스트 리스트
        reader_info: OCR 엔진 정보
    """
    try:
        reader = easyocr.Reader(['en'], gpu=use_gpu, verbose=False)
    except Exception:
        # GPU 실패 시 CPU로 fallback
        reader = easyocr.Reader(['en'], gpu=False, verbose=False)
        use_gpu = False

    # utils로 통일 — LA/RGBA 알파 채널을 흰 배경에 합성한 RGB
    img_rgb = load_image_as_rgb(image_path)
    results = reader.readtext(img_rgb)

    texts = []
    for i, (bbox, content, conf) in enumerate(results):
        # bbox = 4개 꼭짓점 [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
        xs = [p[0] for p in bbox]
        ys = [p[1] for p in bbox]
        x_min, x_max = int(min(xs)), int(max(xs))
        y_min, y_max = int(min(ys)), int(max(ys))

        tag_type = classify_tag(content)

        texts.append({
            "id": f"TXT_{i+1:03d}",
            "content": content,
            "confidence": float(conf),
            "bbox": {
                "x": x_min,
                "y": y_min,
                "width": x_max - x_min,
                "height": y_max - y_min,
            },
            "center": {
                "x": (x_min + x_max) // 2,
                "y": (y_min + y_max) // 2,
            },
            "tag_type": tag_type,  # 패턴 매칭된 태그 유형 or None
        })

    reader_info = {
        "engine": "easyocr",
        "languages": ["en"],
        "gpu_used": use_gpu,
    }
    return texts, reader_info
