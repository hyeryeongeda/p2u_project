"""DXF → PDF 변환기. 변환 후엔 pipeline_extract.py를 PDF에 그대로 돌리면 됨.

Usage:
    uv run python src/dxf_to_pdf.py <input.dxf> <output.pdf> [--width 2048] [--height 2896]

ezdxf + matplotlib backend로 PDF-style 단색 렌더. 학습할 때 쓴 D1/D2 도면이
이 방식으로 렌더된 거라, 추론도 같은 스타일로 가야 정확도가 보존됨.

주의:
- DXF의 INSERT 엔티티(블록 참조)만 추출 대상. EXCLUDE에 들어간 template/title
  block은 제외 (학습 때 라벨 안 만든 영역과 일치).
- DWG (binary)는 직접 못 읽음 → AutoCAD/LibreCAD에서 DXF로 export 먼저.
- DXF의 블록 이름(`INSERT.dxf.name`)을 알면 YOLO 거치지 않고 직접 매핑도 가능
  (별도 파이프라인). 본 스크립트는 "이미지로 만들어서 같은 추론기 쓰기" 노선.
"""
from __future__ import annotations
import argparse
import io
from pathlib import Path

import ezdxf
import matplotlib
import fitz  # PyMuPDF — PDF 검증/병합용

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from ezdxf import bbox
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import (
    BackgroundPolicy, ColorPolicy, Configuration,
)
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

# Title block / template / watermark 등 학습 안 한 블록 — 그대로 두면 추론기가 노이즈 잡음
EXCLUDE_BLOCKS = {"Template_A1", "WM_A1"}


def render_dxf_to_pdf(dxf_path: Path, out_pdf: Path,
                      target_w: int = 2048, target_h: int = 2896,
                      dpi: int = 220, margin_ratio: float = 0.2) -> None:
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    inserts = [e for e in msp
               if e.dxftype() == "INSERT"
               and e.dxf.name not in EXCLUDE_BLOCKS
               and not e.dxf.name.startswith("*")]
    if not inserts:
        raise SystemExit(f"[err] {dxf_path.name}: INSERT 엔티티가 없음 — 빈 도면이거나 EXCLUDE 목록 조정 필요")

    ext = bbox.extents(inserts, fast=True)
    ix0, iy0 = ext.extmin.x, ext.extmin.y
    ix1, iy1 = ext.extmax.x, ext.extmax.y

    mx = (ix1 - ix0) * margin_ratio + 5
    my = (iy1 - iy0) * margin_ratio + 5
    fx0, fy0, fx1, fy1 = ix0 - mx, iy0 - my, ix1 + mx, iy1 + my

    aspect_canvas = target_w / target_h
    aspect_world = (fx1 - fx0) / (fy1 - fy0)
    if aspect_world > aspect_canvas:
        new_h = (fx1 - fx0) / aspect_canvas
        cy = (fy0 + fy1) / 2
        fy0, fy1 = cy - new_h / 2, cy + new_h / 2
    else:
        new_w = (fy1 - fy0) * aspect_canvas
        cx = (fx0 + fx1) / 2
        fx0, fx1 = cx - new_w / 2, cx + new_w / 2

    fig = plt.figure(figsize=(target_w / dpi, target_h / dpi), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()

    cfg = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.MONOCHROME_LIGHT_BG,
        lineweight_scaling=1.0,
        min_lineweight=0.25,
    )
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(
        msp, finalize=True
    )
    ax.set_xlim(fx0, fx1)
    ax.set_ylim(fy0, fy1)

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_pdf, format="pdf")
    plt.close(fig)

    # 검증
    d = fitz.open(out_pdf)
    print(f"wrote {out_pdf}  ({d.page_count} page, "
          f"{d[0].rect.width:.0f}x{d[0].rect.height:.0f} pt, "
          f"INSERT {len(inserts)}개 렌더)")
    d.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dxf", type=Path, help="입력 DXF 파일")
    ap.add_argument("out_pdf", type=Path, help="출력 PDF 경로")
    ap.add_argument("--width", type=int, default=2048,
                    help="목표 캔버스 픽셀 너비 (기본 2048)")
    ap.add_argument("--height", type=int, default=2896,
                    help="목표 캔버스 픽셀 높이 (기본 2896)")
    ap.add_argument("--dpi", type=int, default=220,
                    help="matplotlib 렌더 DPI (기본 220)")
    args = ap.parse_args()

    render_dxf_to_pdf(args.dxf, args.out_pdf,
                      target_w=args.width, target_h=args.height,
                      dpi=args.dpi)


if __name__ == "__main__":
    main()
