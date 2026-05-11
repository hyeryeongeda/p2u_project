"""m01 — DXF → 풀 PNG 렌더 (검출/매칭용 color_swap_bw + 분류용 black) + 메타.

## 동작 원리

### 입력
DXF 한 장. AutoCAD 등에서 작성한 P&ID(Piping & Instrumentation Diagram).

### 처리
ezdxf 로 DXF 파싱 → matplotlib 백엔드(`ezdxf.addons.drawing`) 로 raster 화.
DXF 의 world 좌표(mm/inch 단위) 가 픽셀 좌표로 매핑되며, mapping 파라미터는
`target_height_in × dpi` 로 결정 (기본 40in × 200dpi → 8000px 높이).

도면 외각의 거대 watermark/template 블록은 `max_sym_size=200` 컷으로 제외 — 안 그러면
캔버스 전체를 한 entity 가 차지해 라스터화 비효율.

### 색상 정책 두 가지 (★ 같은 도면을 두 번 렌더하는 이유)

**color_swap_bw** (`full.png`): 흰 바탕 + 검은 라인. 원본의 회색/연한 색은 살리고
원래 검은색만 흰색으로 swap (라인 굵기/색상 신호는 유지). YOLO 검출, 텍스트 매칭,
pipe geometry 모두 이 PNG 위에서.

**black** (`full_classify.png`): 모든 라인을 강제 검은색으로. valve 의 open/close 채움,
instrument bubble 의 inside letter 같은 **시각적 색차**가 검출/매칭에는 노이즈지만
**분류**에는 신호. cls_v1 / cls_v2 만 이 PNG 사용.

두 렌더는 같은 DXF bbox + 같은 dpi 라 픽셀 좌표계 정확히 일치. 한 메타로 둘 다 커버.

### 산출
    {run_dir}/01_render/
        full.png            — 검출/text/pipe 단계용 (color_swap_bw)
        full_classify.png   — 분류 단계용 (black)
        meta.json           — dxf_bbox, image_size_px, render_params (좌표 변환 단서)
        overlay.png         — full.png 의 2500px thumbnail (review 용)
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import ezdxf
from PIL import Image

# bundled lib (config.py 가 sys.path 에 _pkg/sd 추가해놓음)
from dxf_render import render_full_to_png  # type: ignore


def run(dxf_path: Path, out_dir: Path,
        target_height_in: float = 40.0,
        dpi: int = 200,
        max_sym_size: float = 200.0,
        force_solid_hatch: bool = False) -> dict:
    """DXF 한 장 → out_dir 에 full.png + full_classify.png + meta.json + overlay.png.

    Returns: dict with paths and image meta.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[m01] DXF: {dxf_path}")
    if not dxf_path.exists():
        raise FileNotFoundError(dxf_path)

    doc = ezdxf.readfile(str(dxf_path))

    full_png = out_dir / "full.png"
    full_classify_png = out_dir / "full_classify.png"

    # 검출/매칭용 (색상 보존)
    info = render_full_to_png(
        doc, full_png,
        target_height_in=target_height_in,
        dpi=dpi,
        include_huge=False,
        max_sym_size=max_sym_size,
        color_policy="color_swap_bw",
        force_solid_hatch=force_solid_hatch,
    )
    print(f"[m01] full.png         {info.image_size_px}")

    # 분류용 (black 폴리시)
    info2 = render_full_to_png(
        doc, full_classify_png,
        target_height_in=target_height_in,
        dpi=dpi,
        include_huge=False,
        max_sym_size=max_sym_size,
        color_policy="black",
        force_solid_hatch=force_solid_hatch,
    )
    print(f"[m01] full_classify    {info2.image_size_px}")

    # 두 렌더는 기하학적으로 동일 (같은 bbox/dpi). meta 는 main 만 저장.
    meta = {
        "dxf_path": str(dxf_path),
        "full_png": str(full_png),
        "full_classify_png": str(full_classify_png),
        "dxf_bbox": list(info.bbox_dxf),
        "image_size_px": list(info.image_size_px),
        "render_params": {
            "target_height_in": target_height_in,
            "dpi": dpi,
            "max_sym_size": max_sym_size,
            "force_solid_hatch": force_solid_hatch,
        },
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    # overlay (thumbnail)
    Image.MAX_IMAGE_PIXELS = None
    img = Image.open(full_png).convert("RGB")
    img.thumbnail((2500, 2500))
    img.save(out_dir / "overlay.png")

    print(f"[m01] saved -> {out_dir}")
    return meta
