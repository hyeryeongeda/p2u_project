"""
M4. 심볼 탐지 모듈 (Mockup)
- 모델: YOLOv8n (프리트레인, COCO 80클래스)
- 주의: P&ID 심볼에 파인튜닝 안 된 상태 → 탐지 결과가 거의 없을 것으로 예상
- 목적: 엔드-투-엔드 파이프라인 동작 확인 (베이스라인)
"""
from ultralytics import YOLO


def detect_symbols(image_path, model_name="yolov8n.pt", conf_threshold=0.25):
    """
    이미지에서 객체(심볼)를 탐지한다.

    Args:
        image_path: 입력 이미지 경로
        model_name: YOLO 모델 이름 (기본 yolov8n.pt)
        conf_threshold: confidence 임계값

    Returns:
        symbols: 탐지 결과 리스트
        model_info: 사용된 모델 정보
    """
    model = YOLO(model_name)
    results = model(image_path, conf=conf_threshold, verbose=False)

    symbols = []
    idx = 0
    for r in results:
        if r.boxes is None:
            continue
        for box in r.boxes:
            xyxy = box.xyxy[0].cpu().numpy()
            cls_id = int(box.cls[0].cpu().numpy())
            cls_name = model.names[cls_id]
            confidence = float(box.conf[0].cpu().numpy())
            idx += 1
            symbols.append({
                "id": f"SYM_{idx:03d}",
                "class": cls_name,
                "class_id": cls_id,
                "confidence": confidence,
                "bbox": {
                    "x": int(xyxy[0]),
                    "y": int(xyxy[1]),
                    "width": int(xyxy[2] - xyxy[0]),
                    "height": int(xyxy[3] - xyxy[1]),
                },
                "center": {
                    "x": int((xyxy[0] + xyxy[2]) / 2),
                    "y": int((xyxy[1] + xyxy[3]) / 2),
                },
            })

    model_info = {
        "name": model_name,
        "num_classes": len(model.names),
        "conf_threshold": conf_threshold,
    }
    return symbols, model_info
