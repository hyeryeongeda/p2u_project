"""풀 PNG 위에 (심볼박스, 텍스트박스, 연결선, 매칭 레이블) 오버레이.

매칭 결과 형식 (P1 이후 1:N 표준):
    matches = {
      "per_symbol": [
        {"symbol_id":..., "symbol_bbox":[...], "texts":[{"text":..., "text_bbox":[...], ...}]},
        ...
      ]
    }
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

Image.MAX_IMAGE_PIXELS = None


def _load_font(size: int) -> ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _center(box):
    x1, y1, x2, y2 = box
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def _text_width(font, s: str, fallback_px: int) -> float:
    try:
        return font.getlength(s) if hasattr(font, "getlength") else len(s) * fallback_px * 0.6
    except Exception:
        return len(s) * fallback_px * 0.6


def draw_overlay(full_png: Path, matches: dict, texts: list[dict], out_path: Path,
                 label_font_px: int = 14):
    """1:N 매칭 결과 오버레이.

    색깔:
      - 매칭 텍스트 ≥1 개 있는 심볼: 녹색 박스
      - 매칭 텍스트 0 개 (미매칭) 심볼: 빨강 박스
      - 모든 추출된 텍스트: 옅은 파랑 박스
      - 심볼-텍스트 연결선: 노랑 (얇게)
    레이블:
      - 매칭된 텍스트 여러 개면 줄바꿈해서 박스 위에 표시
    """
    img = Image.open(full_png).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = _load_font(label_font_px)

    # 1) 모든 텍스트 박스 (옅은 파랑)
    for t in texts:
        x1, y1, x2, y2 = t["bbox_px"]
        draw.rectangle([x1, y1, x2, y2], outline=(50, 100, 220), width=1)

    per_symbol = matches["per_symbol"]
    matched_count = 0

    for entry in per_symbol:
        sb = entry["symbol_bbox"]
        ts = entry["texts"]

        if not ts:
            draw.rectangle(sb, outline=(220, 30, 30), width=3)  # 빨강 — unmatched
            continue

        matched_count += 1
        draw.rectangle(sb, outline=(40, 170, 60), width=3)       # 녹색 — matched

        sc = _center(sb)
        # 모든 매칭 텍스트마다 연결선
        for tinfo in ts:
            draw.line([sc, _center(tinfo["text_bbox"])], fill=(230, 200, 0), width=1)

        # 라벨 — 여러 텍스트면 줄바꿈
        labels = [t["text"] for t in ts]
        widths = [_text_width(font, s, label_font_px) for s in labels]
        line_h = label_font_px + 2
        block_h = line_h * len(labels)
        block_w = max(widths) + 4
        tx = sb[0]
        ty = max(0, sb[1] - block_h - 2)

        # 흰 배경
        draw.rectangle([tx, ty, tx + block_w, ty + block_h], fill=(255, 255, 255))
        for i, s in enumerate(labels):
            draw.text((tx + 2, ty + i * line_h), s, font=font, fill=(0, 0, 0))

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)

    n = len(per_symbol)
    n_multi = sum(1 for e in per_symbol if len(e["texts"]) > 1)
    avg = sum(len(e["texts"]) for e in per_symbol) / max(1, n)
    print(f"  overlay  : {out_path}  ({img.size[0]}×{img.size[1]})")
    print(f"  matched  : {matched_count}/{n} symbols  "
          f"(multi-text: {n_multi}, avg texts/symbol: {avg:.2f})")
