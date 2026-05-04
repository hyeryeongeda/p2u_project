"""m03 — 검출 박스를 cls_v2 (essential binary) 로 분류.  [cls_v1 7-class 비활성]

## 동작 원리

### 입력
- m01 의 `full_classify.png` (black 정책 — open/close 시각 차이가 살아있는 PNG)
- m02 의 `pred_clean.json` (검출 박스)

### 모델

**cls_v2 — essential 이진** (★ 활성): 도면의 "진짜 process 심볼" 인지 (true) vs
"라벨/텍스트/잡음" 인지 (false). top1 ~0.99 신뢰. **graph 의 핵심 필터** —
essential=true 노드만 골라내면 P&ID 본 흐름 추출.

**cls_v1 — 7-class** (현재 비활성, 코드 주석 처리됨): TANK/INSTRUMENT/EQUIPMENT/VALVE
/FITTING/ALARM/OTHER. 도메인 학습 데이터 부족으로 top1 ~0.61, OTHER 비율 30~57%.
다운스트림 graph (m07) 에 hint 필드로만 들어가던 게 신뢰도 낮아 제외. 필요시 아래
`# --- cls_v1 ---` 블록 주석 해제 + m07 의 classified_path 처리 부분 살리면 복구 가능.

### 처리 (cls_v2 만)
각 박스:
1. **crop_with_padding**: bbox 주변 10% 여백 (boundary 잘림 방지)
2. **224×224 yolov8-cls 추론**: top1 + confidence + essential 클래스의 prob
3. `essential=(top1=='essential')` boolean

### Why classify_png (black)?
YOLO 검출은 color_swap_bw 가 유리하지만 분류는 다름. 예: VALVE 의 open(채움)/close(빈)
구분, instrument bubble 의 글자 (P/T/F/L) — black 정책에선 흰 바탕에 검은 ink 만 남아
시각 차이 명확. color_swap_bw 는 색상 보존하느라 이 구분 흐림.

### Overlay
essential=true 는 진한 녹 (4px), false 옅은 회색 (2px).

### 산출
    {run_dir}/03_classify/
        essential.json      — cls_v2 결과 (essential bool, essential_conf)
        overlay.png         — full_classify.png 위에 essential 강조
"""
from __future__ import annotations

import json
from pathlib import Path
# from collections import Counter  # cls_v1 비활성화로 미사용

from PIL import Image, ImageDraw

# cls_v1 비활성화 — 필요시 import 와 _classify_v1 호출부 모두 살릴 것
# from dataset.class_map import ID_TO_CATEGORY  # type: ignore (bundled in _pkg/sc)


def _crop_with_padding(img: Image.Image, bbox, pad_ratio: float = 0.1) -> Image.Image:
    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    pw, ph = w * pad_ratio, h * pad_ratio
    return img.crop((
        max(0, int(x1 - pw)),
        max(0, int(y1 - ph)),
        min(img.size[0], int(x2 + pw)),
        min(img.size[1], int(y2 + ph)),
    ))


# --- cls_v1 (7-class) — 비활성. 필요시 위 import 도 같이 살릴 것 ---
# def _classify_v1(model, img: Image.Image, boxes: list, padding: float) -> list:
#     out = []
#     for i, b in enumerate(boxes):
#         crop = _crop_with_padding(img, b, padding)
#         r = model(crop, imgsz=224, verbose=False)[0]
#         top1 = int(r.probs.top1)
#         top1_conf = float(r.probs.top1conf)
#         top5 = [int(x) for x in r.probs.top5]
#         top5_conf = [float(x) for x in r.probs.top5conf]
#         out.append({
#             "box_id": i, "bbox_px": b,
#             "class_id": top1,
#             "class_name": ID_TO_CATEGORY[top1],
#             "confidence": round(top1_conf, 3),
#             "top5": [{"class_id": c, "class_name": ID_TO_CATEGORY[c],
#                       "confidence": round(p, 3)} for c, p in zip(top5, top5_conf)],
#         })
#     return out


def _classify_v2(model, img: Image.Image, boxes: list, padding: float) -> list:
    out = []
    for i, b in enumerate(boxes):
        crop = _crop_with_padding(img, b, padding)
        r = model(crop, imgsz=224, verbose=False)[0]
        top1 = int(r.probs.top1)
        top1_conf = float(r.probs.top1conf)
        class_name = r.names[top1]
        # essential 클래스의 prob 추출 (.names 가 dict / list 두 형태 케이스 대응)
        names = r.names
        if isinstance(names, dict):
            essential_idx = next((k for k, v in names.items() if v == "essential"), None)
        else:
            essential_idx = names.index("essential") if "essential" in names else None
        ess_conf = float(r.probs.data[essential_idx]) if essential_idx is not None else 0.0
        out.append({
            "box_id": i, "bbox_px": b,
            "essential": class_name == "essential",
            "class_name": class_name,
            "confidence": round(top1_conf, 3),
            "essential_conf": round(ess_conf, 3),
        })
    return out


def run(prev_render_meta: dict, prev_detect_meta: dict,
        cls_v1_weights: Path, cls_v2_weights: Path,
        out_dir: Path, padding: float = 0.1) -> dict:
    """cls_v1_weights 인자는 호환을 위해 받지만 현재 사용 안 함 (cls_v1 비활성)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    full_classify_png = Path(prev_render_meta["full_classify_png"])
    pred_clean_path = Path(prev_detect_meta["pred_clean_path"])

    if not cls_v2_weights.exists():
        raise FileNotFoundError(cls_v2_weights)

    from ultralytics import YOLO
    Image.MAX_IMAGE_PIXELS = None

    src = json.loads(pred_clean_path.read_text())
    boxes = src["detections"]
    img = Image.open(full_classify_png).convert("RGB")
    print(f"[m03] boxes={len(boxes)} on {full_classify_png.name}")

    # --- cls_v1 (7-class) — 비활성 ---
    # if not cls_v1_weights.exists():
    #     raise FileNotFoundError(cls_v1_weights)
    # print(f"[m03] cls_v1: {cls_v1_weights.name}")
    # m1 = YOLO(str(cls_v1_weights))
    # rec_v1 = _classify_v1(m1, img, boxes, padding)
    # dist_v1 = Counter(r["class_name"] for r in rec_v1)
    # print(f"[m03] v1 distribution: {dict(dist_v1)}")
    # (out_dir / "classified.json").write_text(json.dumps({
    #     "cls_weights": str(cls_v1_weights),
    #     "n_boxes": len(rec_v1),
    #     "class_distribution": dict(dist_v1),
    #     "records": rec_v1,
    # }, indent=2))

    # cls_v2 (essential)
    print(f"[m03] cls_v2: {cls_v2_weights.name}")
    m2 = YOLO(str(cls_v2_weights))
    rec_v2 = _classify_v2(m2, img, boxes, padding)
    n_ess = sum(1 for r in rec_v2 if r["essential"])
    print(f"[m03] essential: {n_ess} / non_essential: {len(rec_v2) - n_ess}")
    (out_dir / "essential.json").write_text(json.dumps({
        "cls_weights": str(cls_v2_weights),
        "n_boxes": len(rec_v2),
        "n_essential": n_ess,
        "n_non_essential": len(rec_v2) - n_ess,
        "records": rec_v2,
    }, indent=2))

    # overlay — essential 강조
    overlay = img.copy()
    draw = ImageDraw.Draw(overlay)
    for r in rec_v2:
        b = r["bbox_px"]
        color = (40, 170, 60) if r["essential"] else (200, 200, 200)
        width = 4 if r["essential"] else 2
        draw.rectangle(b, outline=color, width=width)
    overlay.thumbnail((2500, 2500))
    overlay.save(out_dir / "overlay.png")

    print(f"[m03] saved -> {out_dir}")
    return {
        "classified_path": None,  # cls_v1 비활성 — m07/m06 은 None 처리
        "essential_path": str(out_dir / "essential.json"),
        "n_essential": n_ess,
    }
