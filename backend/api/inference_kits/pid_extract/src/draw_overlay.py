"""ai.json + 원본 PDF로 깔끔한 overlay JPG 생성.

Usage:
    uv run python src/draw_overlay.py <ai.json> <original.pdf> <out.jpg> [--dpi 300]

색상은 클래스별로 고정 팔레트, 박스 위에 'class:tag(conf)' 라벨.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont

PALETTE = {
    "gate_valve":      (31, 119, 180),
    "globe_valve":     (255, 127, 14),
    "ball_valve":      (44, 160, 44),
    "check_valve":     (214, 39, 40),
    "control_valve":   (148, 103, 189),
    "pump":            (140, 86, 75),
    "compressor":      (227, 119, 194),
    "instrument":      (127, 127, 127),
    "vessel":          (188, 189, 34),
    "heat_exchanger":  (23, 190, 207),
    "triangle_marker": (255, 187, 120),
    "text_label":      (152, 223, 138),
    "flange":          (197, 176, 213),
}
DEFAULT_COLOR = (200, 0, 200)


def render_pdf(pdf: Path, dpi: int) -> Image.Image:
    doc = fitz.open(pdf)
    page = doc[0]
    mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ai_json", type=Path)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("out_jpg", type=Path)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--line-width", type=int, default=3)
    ap.add_argument("--font-size", type=int, default=14)
    ap.add_argument("--no-text", action="store_true",
                    help="태그/클래스 라벨 텍스트 생략 (박스만)")
    args = ap.parse_args()

    j = json.load(open(args.ai_json, encoding="utf-8"))
    img = render_pdf(args.pdf, args.dpi)
    ext = j["metadata"]["drawingExtents"]
    if (img.width, img.height) != (ext["width"], ext["height"]):
        img = img.resize((ext["width"], ext["height"]), Image.LANCZOS)

    draw = ImageDraw.Draw(img, "RGBA")
    try:
        font = ImageFont.truetype("arial.ttf", args.font_size)
    except Exception:
        font = ImageFont.load_default()

    for s in j.get("symbols", []):
        b = s["bbox"]
        cls = s.get("class_final") or s.get("class_image", "?")
        color = PALETTE.get(cls, DEFAULT_COLOR)
        x1, y1, x2, y2 = b["xmin"], b["ymin"], b["xmax"], b["ymax"]
        draw.rectangle([x1, y1, x2, y2], outline=color, width=args.line_width)
        if not args.no_text:
            tag = s.get("tag") or ""
            conf = s.get("conf", {}).get("detect", 0)
            label = f"{cls}{':' + tag if tag else ''} ({conf:.2f})"
            tw = draw.textlength(label, font=font)
            th = args.font_size + 2
            ly1 = max(0, y1 - th - 2)
            draw.rectangle([x1, ly1, x1 + tw + 6, ly1 + th + 2],
                           fill=color + (220,))
            draw.text((x1 + 3, ly1), label, fill=(255, 255, 255), font=font)

    args.out_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(args.out_jpg, "JPEG", quality=85, optimize=True)
    print(f"wrote {args.out_jpg}  ({len(j.get('symbols', []))} symbols)")


if __name__ == "__main__":
    main()
