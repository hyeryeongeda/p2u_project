"""Stage C — DXF text 추출 + rule-based 카테고리 분류."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from ..lib.text.extract import extract_texts
from ..lib.text.classify_rule import classify_all
from ..lib.render.dxf_render import FullRenderInfo
from ..lib.common.io import load_json, save_json, StageTimer


def _info_from_meta(meta_path: Path) -> FullRenderInfo:
    m = load_json(meta_path)
    return FullRenderInfo(
        png_path=Path(m["png_path"]),
        bbox_dxf=tuple(m["dxf_bbox"]),
        image_size_px=tuple(m["image_size_px"]),
    )


def run(render_out: dict, out_dir: Path) -> dict:
    with StageTimer("C_text_extract") as _:
        out_dir.mkdir(parents=True, exist_ok=True)
        dxf_path = Path(render_out["dxf_path"]).expanduser().resolve()
        info = _info_from_meta(Path(render_out["meta_color"]))

        texts_raw = extract_texts(dxf_path, info)
        texts = classify_all(texts_raw)

        cat_counts = Counter(t["category"] for t in texts)
        print(f"  texts={len(texts)} categories={dict(cat_counts)}")

        out_json = out_dir / "texts.json"
        save_json(out_json, texts)

    return {"texts_json": str(out_json), "n_texts": len(texts), "texts": texts}
