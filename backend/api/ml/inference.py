# ml/inference.py
"""ML 추론 (더미 구현).

실제 모델 연동 전까지 API 레이어 검증용으로 사용.
호출되면 로그를 남기고 고정된 더미 결과를 반환한다.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def run_detection(
    image_path: str | Path,
    *args: Any,
    **kwargs: Any,
) -> dict[str, Any]:
    """더미 추론 함수.

    Args:
        image_path: 분석 대상 이미지/PDF 경로
        *args, **kwargs: 호출부가 무엇을 넘기든 삼키기 위한 여유 인자

    Returns:
        detections, meta 등을 포함한 더미 응답.
    """
    logger.info(
        "[DUMMY run_detection] called with image_path=%s args=%s kwargs=%s",
        image_path, args, kwargs,
    )

    return {
        "status": "ok",
        "engine": "dummy",
        "image_path": str(image_path),
        "detections": [
            # 실제 결과 형식이 확정되면 이 스텁을 맞춰서 수정
            {
                "class": "valve",
                "confidence": 0.99,
                "bbox": [10, 10, 50, 50],  # x1, y1, x2, y2
            },
            {
                "class": "pump",
                "confidence": 0.87,
                "bbox": [120, 80, 200, 160],
            },
        ],
        "meta": {
            "model": "dummy",
            "note": "This is a stub response. Replace with real inference.",
        },
    }