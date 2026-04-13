"""
공통 유틸리티 — 이미지 로딩 정규화.

문제:
  Wikipedia PNG 등은 LA(Luminance+Alpha) 또는 RGBA 모드로 저장되어 있고,
  배경이 투명(alpha=0)인 경우가 많다.
  이를 그냥 Luminance만 뽑으면 "검은 배경 + 검은 선"이 되어 버려서
  Hough/OCR이 전혀 동작하지 않는다.

해결:
  알파 채널을 사용해 흰 배경(255)에 합성한 뒤 반환.
  모든 모듈이 동일한 "흰 배경 + 검은 선" 형태의 3채널 BGR 이미지를 받도록.
"""
from pathlib import Path

import cv2
import numpy as np


def _flatten_over_white(channels, alpha):
    """
    (H, W, C) 채널 배열을 알파 채널로 흰 배경에 합성.
    channels: uint8 float 변환 전 원본
    alpha: uint8 (0~255)
    """
    alpha_f = alpha.astype(np.float32) / 255.0
    if channels.ndim == 2:
        channels = channels[:, :, None]
    out = np.zeros_like(channels, dtype=np.float32)
    for c in range(channels.shape[2]):
        ch = channels[:, :, c].astype(np.float32)
        out[:, :, c] = ch * alpha_f + 255.0 * (1.0 - alpha_f)
    return out.clip(0, 255).astype(np.uint8)


def load_image_as_bgr(image_path):
    """
    이미지를 항상 3채널 BGR (uint8)로 로드한다.
    LA / RGBA의 알파 채널은 흰 배경에 합성된다.

    Returns:
        np.ndarray (H, W, 3) uint8, BGR 순서
    """
    image_path = str(image_path)
    img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise FileNotFoundError(f"이미지 읽기 실패: {image_path}")

    # 2D (Grayscale)
    if img.ndim == 2:
        return cv2.cvtColor(img.astype(np.uint8), cv2.COLOR_GRAY2BGR)

    # 3D
    ch = img.shape[2]

    if ch == 1:
        return cv2.cvtColor(img[:, :, 0].astype(np.uint8), cv2.COLOR_GRAY2BGR)

    if ch == 2:
        # LA: Luminance + Alpha
        L = img[:, :, 0]
        A = img[:, :, 1]
        flat = _flatten_over_white(L, A)  # (H, W, 1)
        if flat.ndim == 3 and flat.shape[2] == 1:
            flat = flat[:, :, 0]
        return cv2.cvtColor(flat, cv2.COLOR_GRAY2BGR)

    if ch == 3:
        # 이미 BGR (OpenCV 기본)
        return img.astype(np.uint8)

    if ch == 4:
        # BGRA: 알파로 흰 배경 합성
        bgr = img[:, :, :3]
        alpha = img[:, :, 3]
        flat = _flatten_over_white(bgr, alpha)
        return flat

    raise ValueError(f"지원하지 않는 채널 수: {ch}")


def load_image_as_rgb(image_path):
    """BGR 로드 후 RGB로 변환해서 반환 (EasyOCR 등에 사용)."""
    bgr = load_image_as_bgr(image_path)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def load_image_as_gray(image_path):
    """BGR 로드 후 Grayscale로 변환해서 반환."""
    bgr = load_image_as_bgr(image_path)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)


def ensure_normalized_input(image_path, output_path=None):
    """
    입력 이미지를 3채널 BGR로 정규화해서 저장.
    이후 모든 모듈이 이 정규화된 파일을 사용하도록 한다.

    Returns:
        저장된 정규화 이미지 경로
    """
    bgr = load_image_as_bgr(image_path)
    if output_path is None:
        p = Path(image_path)
        output_path = p.parent / f"{p.stem}__normalized.png"
    cv2.imwrite(str(output_path), bgr)
    return Path(output_path)
