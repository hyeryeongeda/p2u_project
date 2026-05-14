"""m2_yolo — YOLO inference on rendered PNG.

ctx.info, ctx.png_path → ctx.syms, ctx.sym_bboxes, ctx.sym_classes, ctx.sym_class_conf
"""
from __future__ import annotations

import yaml
from ultralytics import YOLO

from ..core import PipelineContext


def coarse_port_class(fine: str) -> str:
    """v22 fine class → coarse category recognized by class_aware_ports."""
    s = fine.lower()
    if "valve" in s or s.endswith("_value"):
        return "VALVE"
    if ("pump" in s or "heater" in s or "concentrator" in s or "filter" in s
            or "exchanger" in s or "compressor" in s):
        return "EQUIPMENT"
    if "tank" in s or "vessel" in s or "drum" in s:
        return "TANK"
    if ("sensor" in s or "instrument" in s or "transmitter" in s
            or "indicator" in s or "gauge" in s or "detector" in s
            or "circle" in s):
        return "INSTRUMENT"
    if ("flange" in s or "fitting" in s or "tee" in s or "elbow" in s
            or "reducer" in s):
        return "FITTING"
    return "OTHER"


def _run_yolo(weights, data_yaml, png_path, imgsz, conf, device):
    with open(data_yaml) as f:
        data = yaml.safe_load(f)
    names_raw = data["names"]
    if isinstance(names_raw, list):
        names = names_raw
    else:
        names = [names_raw[i] for i in sorted(names_raw.keys())]
    model = YOLO(str(weights))
    res = model.predict(str(png_path), imgsz=imgsz, conf=conf,
                        device=device, verbose=False)[0]
    boxes = res.boxes
    syms = []
    for i, (xyxy, c, cls) in enumerate(zip(
            boxes.xyxy.cpu().numpy(),
            boxes.conf.cpu().numpy(),
            boxes.cls.cpu().numpy())):
        x1, y1, x2, y2 = [float(v) for v in xyxy]
        cid = int(cls)
        cname = names[cid] if cid < len(names) else f"class_{cid}"
        cname = cname.replace(" ", "_").lower()
        syms.append({
            "idx": i, "id": f"S_{i:04d}",
            "bbox": (x1, y1, x2, y2), "class": cname, "conf": float(c),
        })
    return syms, names


def run(ctx: PipelineContext) -> None:
    print("── [m2_yolo] 시작 ──")
    args = ctx.args
    print(f"[yolo] inference on {ctx.png_path.name} (imgsz={args.imgsz}, device={args.device})")
    syms, _ = _run_yolo(args.weights, args.data_yaml, ctx.png_path,
                        args.imgsz, args.conf, args.device)
    ctx.syms = syms
    ctx.sym_bboxes = [s["bbox"] for s in syms]
    ctx.sym_classes = [coarse_port_class(s["class"]) for s in syms]
    ctx.sym_class_conf = [s["conf"] for s in syms]
    ctx.log["yolo"] = {
        "n_symbols": len(syms),
        "class_dist": {c: ctx.sym_classes.count(c) for c in set(ctx.sym_classes)},
    }
    print(f"  detected {len(syms)} symbols; class_dist={ctx.log['yolo']['class_dist']}")
