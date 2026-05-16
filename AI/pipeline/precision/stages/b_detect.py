"""Stage B — YOLO v9 inference (tile + full-image downsample + global NMS).

타일 패스는 작은 심볼용, 풀 이미지 다운샘플 패스는 tile 보다 큰 객체 (대형 탱크/장비) 용.
글로벌 NMS 가 두 패스 결과를 통합한다.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from ..lib.common.io import save_json, StageTimer

import config as C


def _iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    aa = (a[2] - a[0]) * (a[3] - a[1])
    bb = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (aa + bb - inter)


def run(render_out: dict, out_dir: Path) -> dict:
    with StageTimer("B_detect") as _:
        out_dir.mkdir(parents=True, exist_ok=True)
        from ultralytics import YOLO

        full_png = render_out["full_png"]
        model = YOLO(str(C.DETECT_WEIGHTS))
        img = Image.open(full_png).convert("RGB")
        W, H = img.size

        tile = C.DETECT_IMGSZ
        overlap = C.DETECT_OVERLAP
        step = tile - overlap
        xs = sorted(set(list(range(0, max(1, W - tile + 1), step)) + [max(0, W - tile)]))
        ys = sorted(set(list(range(0, max(1, H - tile + 1), step)) + [max(0, H - tile)]))

        all_boxes = []
        for y0 in ys:
            for x0 in xs:
                crop = img.crop((x0, y0, x0 + tile, y0 + tile))
                if crop.size != (tile, tile):
                    canvas = Image.new("RGB", (tile, tile), (255, 255, 255))
                    canvas.paste(crop, (0, 0))
                    crop = canvas
                res = model(crop, conf=C.DETECT_CONF, iou=C.DETECT_IOU,
                            imgsz=tile, device=C.GPU_DEVICE, verbose=False)[0]
                for b in res.boxes.xyxy.cpu().numpy():
                    all_boxes.append([float(b[0]) + x0, float(b[1]) + y0,
                                      float(b[2]) + x0, float(b[3]) + y0])

        # Full-image downsample pass — tile 보다 큰 객체 (대형 Tank/장비) 는 어느 타일에도
        # 온전히 안 들어가 위 루프가 못 잡음. 풀 이미지를 비율 유지로 축소해 한 번 더 추론.
        # ultralytics 가 imgsz 로 letterbox 처리하므로 별도 canvas 불필요.
        scale = min(tile / W, tile / H)
        sw, sh = max(1, int(W * scale)), max(1, int(H * scale))
        small = img.resize((sw, sh))
        res = model(small, conf=C.DETECT_CONF, iou=C.DETECT_IOU,
                    imgsz=tile, device=C.GPU_DEVICE, verbose=False)[0]
        # 타일 슬라이딩(step=tile-overlap) 은 원본 ≤ tile 객체를 항상 통째로 포착할 수 있으므로,
        # 풀 패스가 의미를 가지는 건 원본 > (tile - overlap) 인 객체. 그 이하는 타일 결과가
        # 더 정확하니 버려서 면적-우선 NMS 가 큰 부정확 박스로 작은 정확 박스를 덮는 것 방지.
        min_side_orig = tile - overlap
        n_full = 0
        for b in res.boxes.xyxy.cpu().numpy():
            x1, y1, x2, y2 = (float(v) / scale for v in b)
            if (x2 - x1) < min_side_orig and (y2 - y1) < min_side_orig:
                continue
            all_boxes.append([x1, y1, x2, y2])
            n_full += 1
        print(f"  full-pass added: {n_full}")

        # Global NMS
        all_boxes.sort(key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))
        kept = []
        for b in all_boxes:
            if all(_iou(b, k) < C.DETECT_IOU for k in kept):
                kept.append(b)

        print(f"  detections: {len(kept)}")
        out_json = out_dir / "pred_clean.json"
        save_json(out_json, {
            "weights": str(C.DETECT_WEIGHTS),
            "conf": C.DETECT_CONF, "iou": C.DETECT_IOU,
            "imgsz": C.DETECT_IMGSZ, "tile": tile, "overlap": overlap,
            "detections": kept,
        })

    return {"pred_clean": str(out_json), "n_boxes": len(kept), "detections": kept}
