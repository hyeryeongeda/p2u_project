"""
M4 (제로샷 버전). GroundingDINO 기반 심볼 탐지
- 모델: IDEA-Research/grounding-dino-tiny (HuggingFace Transformers)
- 방식: 텍스트 프롬프트로 "valve / pump / tank / gauge / motor" 등 탐지
- 학습 불필요 — 완전 제로샷
- 한계: 세분류(gate_valve vs check_valve) 불가, P&ID 전용 태그는 못 잡음

목적:
  YOLOv8n(COCO)은 P&ID 심볼을 0개 탐지하므로 베이스라인 개선이 필요.
  파인튜닝 없이도 "valve", "pump" 같은 일반 명사 프롬프트로
  심볼 위치를 잡을 수 있는지 확인한다.
"""
from pathlib import Path

import numpy as np
from PIL import Image

from modules.utils import load_image_as_rgb


# P&ID 도메인에 맞춘 텍스트 프롬프트
# 콤마/마침표로 구분해야 GroundingDINO가 각각을 개별 클래스로 인식
DEFAULT_PROMPTS = [
    "valve",
    "pump",
    "tank",
    "gauge",
    "motor",
    "meter",
    "arrow",
    "circle instrument",
    "flange",
]


def _load_model(device=None):
    """GroundingDINO 모델 로드 (최초 호출 시 ~700MB 다운로드)"""
    import torch
    from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection

    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"

    model_id = "IDEA-Research/grounding-dino-tiny"
    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(model_id).to(device)
    model.eval()

    return processor, model, device


def detect_symbols_grounding_dino(
    image_path,
    prompts=None,
    box_threshold=0.35,
    text_threshold=0.25,
    device=None,
    max_area_ratio=0.5,
    max_label_words=3,
):
    """
    GroundingDINO로 제로샷 객체 탐지.

    Args:
        image_path: 입력 이미지 경로
        prompts: 텍스트 프롬프트 리스트 (기본값: DEFAULT_PROMPTS)
        box_threshold: bbox 신뢰도 임계값
        text_threshold: 텍스트 매칭 신뢰도 임계값
        device: 'cuda' / 'cpu' / None (자동)
        max_area_ratio: bbox가 이미지 면적의 N배 이하만 통과 (0.5 = 50%)
            거대 외곽 박스(전체 도면을 잡은 노이즈) 제거용
        max_label_words: 라벨이 N단어 이하인 것만 통과
            "pump tank gauge motor circle instrument" 같은 모델 확신 부족 신호 제거

    Returns:
        symbols: detect_symbols()와 동일한 스키마
        model_info: 사용 모델 정보
    """
    import torch

    if prompts is None:
        prompts = DEFAULT_PROMPTS

    # 프롬프트 포맷: GroundingDINO는 "a valve. a pump. a tank." 형태 선호
    text_input = ". ".join(prompts) + "."

    # 모델 로드
    processor, model, device = _load_model(device)

    # 이미지 로드 (utils 사용 — LA/RGBA 정규화)
    img_rgb = load_image_as_rgb(image_path)
    pil_img = Image.fromarray(img_rgb)

    inputs = processor(images=pil_img, text=text_input, return_tensors="pt").to(device)

    with torch.no_grad():
        outputs = model(**inputs)

    # post_process_grounded_object_detection
    # HF Transformers 버전에 따라 API가 다를 수 있어 분기 처리
    try:
        results = processor.post_process_grounded_object_detection(
            outputs,
            inputs.input_ids,
            box_threshold=box_threshold,
            text_threshold=text_threshold,
            target_sizes=[pil_img.size[::-1]],  # (H, W)
        )
    except TypeError:
        # 신버전 API: threshold → box_threshold 통합
        results = processor.post_process_grounded_object_detection(
            outputs,
            inputs.input_ids,
            threshold=box_threshold,
            text_threshold=text_threshold,
            target_sizes=[pil_img.size[::-1]],
        )

    result = results[0]
    scores = result["scores"].cpu().numpy()
    boxes = result["boxes"].cpu().numpy()

    # 신버전 Transformers는 text_labels 키에 문자열 라벨 제공
    # 구버전은 labels에 문자열, 더 신버전은 labels에 정수 ID
    if "text_labels" in result:
        labels = result["text_labels"]
    else:
        raw_labels = result.get("labels", [])
        # 문자열 시도, 실패하면 빈 문자열로
        labels = []
        for l in raw_labels:
            try:
                labels.append(str(l) if not hasattr(l, "item") else f"id_{l.item()}")
            except Exception:
                labels.append("unknown")
    if not isinstance(labels, list):
        labels = list(labels)

    # 이미지 면적 (필터링 기준)
    img_h, img_w = pil_img.size[1], pil_img.size[0]
    img_area = float(img_h * img_w)

    # ===== 간이 M4-b 필터링 =====
    # 1) 면적 필터: 거대 박스 제거
    # 2) 라벨 길이 필터: "pump tank gauge motor circle instrument" 등 제거
    symbols = []
    filtered_log = {"area_too_large": 0, "label_too_long": 0, "passed": 0}
    idx = 0
    for score, label, box in zip(scores, labels, boxes):
        x1, y1, x2, y2 = box.tolist()
        bw = x2 - x1
        bh = y2 - y1
        area_ratio = (bw * bh) / img_area if img_area > 0 else 0
        label_clean = str(label).strip() or "unknown"
        word_count = len(label_clean.split())

        # 필터링
        if area_ratio > max_area_ratio:
            filtered_log["area_too_large"] += 1
            continue
        if word_count > max_label_words:
            filtered_log["label_too_long"] += 1
            continue

        idx += 1
        filtered_log["passed"] += 1
        symbols.append({
            "id": f"SYM_{idx:03d}",
            "class": label_clean,
            "class_id": -1,  # 제로샷이라 고정 class_id 없음
            "confidence": float(score),
            "bbox": {
                "x": int(round(x1)),
                "y": int(round(y1)),
                "width": int(round(bw)),
                "height": int(round(bh)),
            },
            "center": {
                "x": int(round((x1 + x2) / 2)),
                "y": int(round((y1 + y2) / 2)),
            },
        })

    model_info = {
        "name": "grounding-dino-tiny",
        "source": "IDEA-Research (HuggingFace)",
        "mode": "zero_shot",
        "prompts": "|".join(prompts),
        "box_threshold": box_threshold,
        "text_threshold": text_threshold,
        "device": device,
        "num_classes": len(prompts),
        "raw_detections": int(len(scores)),
        "filter_area_too_large": filtered_log["area_too_large"],
        "filter_label_too_long": filtered_log["label_too_long"],
        "after_filter": filtered_log["passed"],
        "max_area_ratio": max_area_ratio,
        "max_label_words": max_label_words,
    }
    return symbols, model_info
