"""m02 — YOLO 심볼 검출 + tile inference + global NMS + postprocess.

## 동작 원리

### 입력
m01 의 `full.png` (color_swap_bw). 보통 5000~8000px 거대 캔버스.

### 왜 tile inference?
YOLOv8x 학습은 1024 imgsz 에서. 풀 PNG 를 통째로 1024 로 리사이즈하면 작은 심볼
(20~40px crop) 이 1px 수준으로 뭉개져 검출 불가. 그래서 **격자 타일** 로 나눠 추론.

### 처리
1. **타일 격자**: 1024 × 1024, overlap 256 으로 슬라이딩. 가장자리 잘리는 거 방지 위해
   마지막 행/열은 `W-1024` 부터 시작 (일부 영역 더 많이 보임).
2. **각 타일 추론**: YOLO `model(crop, conf=0.25, iou=0.45)` → 박스를 글로벌 좌표로 + 오프셋.
3. **글로벌 NMS**: 타일 경계에 같은 심볼이 두 타일에 잡히는 경우 — 큰 박스 우선 정렬 후
   IoU > 0.45 인 후속 박스 제거. `conf` 가 아닌 면적 기준 (큰 박스가 보통 안정).
4. **Postprocess** (`postprocess()`):
   - **size filter**: w<12 또는 h<12 → drop. 종횡비 >6 → drop (텍스트 underline 오인 방지).
   - **contain filter**: 박스 A 가 박스 B 의 90% 이상 안에 포함되면 A drop (안의 작은 박스가
     큰 박스의 일부분일 가능성. 예: instrument bubble 안의 letter 가 별도 검출됨).

### 가중치
`AI_DETECT_WEIGHTS` (기본 `models/symbol_detect_v7.pt`).
v7 은 dxf1/2/3 + 합성 데이터로 학습. val mAP50-95 0.945 — 학습셋 기준만큼 신규
도면 일반화는 미지수. confidence 임계 낮추면 (0.15) recall ↑ but 텍스트/dimension
오인 ↑.

### 산출
    {run_dir}/02_detect/
        pred.json           — raw inference (tile + global NMS 후)
        pred_clean.json     — postprocess (size/contain filter) ★ 이게 다운스트림 입력
        overlay.png         — full.png 위에 검출 박스 (녹 outline)
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

from postprocess import postprocess  # type: ignore (bundled in _pkg/sd)


def _iou(a, b) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    aa = (a[2] - a[0]) * (a[3] - a[1])
    bb = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (aa + bb - inter)


def _tile_infer(model, img: Image.Image, tile: int, overlap: int,
                conf: float, iou: float, imgsz: int) -> list:
    W, H = img.size
    if tile <= 0:
        res = model(img, conf=conf, iou=iou, imgsz=imgsz, verbose=False)[0]
        return [[float(b[0]), float(b[1]), float(b[2]), float(b[3])]
                for b in res.boxes.xyxy.cpu().numpy()]

    step = tile - overlap
    xs = list(range(0, max(1, W - tile + 1), step))
    if not xs or xs[-1] + tile < W:
        xs.append(max(0, W - tile))
    ys = list(range(0, max(1, H - tile + 1), step))
    if not ys or ys[-1] + tile < H:
        ys.append(max(0, H - tile))
    xs = sorted(set(xs))
    ys = sorted(set(ys))
    _total_tiles = len(xs) * len(ys)
    print(f"[m02] tiles: {_total_tiles}")

    all_boxes: list = []
    _tile_idx = 0
    for y0 in ys:
        for x0 in xs:
            _tile_idx += 1
            print(f"[m02_detect] tile {_tile_idx}/{_total_tiles}")
            crop = img.crop((x0, y0, x0 + tile, y0 + tile))
            if crop.size != (tile, tile):
                canvas = Image.new("RGB", (tile, tile), (255, 255, 255))
                canvas.paste(crop, (0, 0))
                crop = canvas
            res = model(crop, conf=conf, iou=iou, imgsz=imgsz, verbose=False)[0]
            for b in res.boxes.xyxy.cpu().numpy():
                all_boxes.append([float(b[0]) + x0, float(b[1]) + y0,
                                  float(b[2]) + x0, float(b[3]) + y0])

    # 글로벌 NMS (큰 박스 우선)
    all_boxes.sort(key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))
    kept: list = []
    for b in all_boxes:
        if all(_iou(b, k) < iou for k in kept):
            kept.append(b)
    return kept


def run(prev_meta: dict, weights: Path, out_dir: Path,
        conf: float = 0.25, iou: float = 0.45, imgsz: int = 1024,
        tile: int = 1024, overlap: int = 256,
        post_min_w: float = 12.0, post_min_h: float = 12.0,
        post_max_ar: float = 6.0, post_contain_ratio: float = 0.9) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    full_png = Path(prev_meta["full_png"])
    if not weights.exists():
        raise FileNotFoundError(f"YOLO weights not found: {weights}")
    if not full_png.exists():
        raise FileNotFoundError(full_png)

    from ultralytics import YOLO
    Image.MAX_IMAGE_PIXELS = None

    print(f"[m02] weights={weights.name}  conf={conf}  iou={iou}  tile={tile}")
    model = YOLO(str(weights))
    img = Image.open(full_png).convert("RGB")
    print(f"[m02] image: {img.size[0]}×{img.size[1]}")

    boxes = _tile_infer(model, img, tile, overlap, conf, iou, imgsz)
    print(f"[m02] raw detections: {len(boxes)}")

    pred_raw = {
        "weights": str(weights),
        "params": {"conf": conf, "iou": iou, "imgsz": imgsz, "tile": tile, "overlap": overlap},
        "detections": boxes,
    }
    (out_dir / "pred.json").write_text(json.dumps(pred_raw, indent=2))

    # postprocess
    res = postprocess(boxes,
                      min_w=post_min_w, min_h=post_min_h,
                      max_aspect_ratio=post_max_ar,
                      contain_ratio=post_contain_ratio)
    print(f"[m02] postprocess: {res['n_orig']} → {res['n_after_size']} (size) → "
          f"{res['n_after_contain']} (contain)")

    pred_clean = {
        **pred_raw,
        "method": "m02_detect",
        "postprocess_stats": {
            "n_orig": res["n_orig"],
            "n_after_size_filter": res["n_after_size"],
            "n_after_contain_filter": res["n_after_contain"],
            "n_dropped_size": res["n_dropped_size"],
            "n_dropped_contain": res["n_dropped_contain"],
            "params": res["params"],
        },
        "detections": res["boxes"],
    }
    (out_dir / "pred_clean.json").write_text(json.dumps(pred_clean, indent=2))

    # overlay
    overlay = img.copy()
    draw = ImageDraw.Draw(overlay)
    for b in res["boxes"]:
        draw.rectangle(b, outline=(0, 200, 80), width=4)
    overlay.thumbnail((2500, 2500))
    overlay.save(out_dir / "overlay.png")

    print(f"[m02] saved -> {out_dir}")
    return {
        "pred_clean_path": str(out_dir / "pred_clean.json"),
        "n_detections": len(res["boxes"]),
    }
