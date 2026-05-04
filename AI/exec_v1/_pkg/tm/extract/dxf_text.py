"""DXF 의 TEXT / MTEXT entity 를 추출하고 픽셀 좌표를 부여한다.

P0 단계 — 추출 자체만 책임. 매칭/분류는 별도 모듈.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import ezdxf

# symbol_detect/lib/dxf_render.py 의 좌표 변환 함수를 그대로 재사용.
# 우리 패키지에도 lib/ 가 있어서 패키지 충돌을 피하려고 lib 디렉토리 자체를 path 에 넣음.
# exec_v1: sys.path 부트스트랩은 config.py 에서 처리. 원래 inline insert 제거.
from dxf_render import FullRenderInfo, dxf_bbox_to_px, dxf_point_to_px  # noqa: E402


_MTEXT_FORMAT_CODE = re.compile(r"\\[A-Za-z]\d*;|\\[A-Za-z]|{|}")


def _strip_mtext_format(s: str) -> str:
    """MTEXT 의 포맷 코드(\\P, \\f..., {} 등) 제거. 줄바꿈은 공백으로."""
    s = s.replace("\\P", " ")
    s = _MTEXT_FORMAT_CODE.sub("", s)
    return s.strip()


def info_from_meta(meta_path: Path) -> FullRenderInfo:
    meta = json.loads(Path(meta_path).read_text())
    return FullRenderInfo(
        png_path=Path(meta["png_path"]),
        bbox_dxf=tuple(meta["dxf_bbox"]),
        image_size_px=tuple(meta["image_size_px"]),
    )


def _estimate_text_bbox_dxf(insert_xy, text: str, height: float, width_hint: float = 0.0):
    """폰트 폭 미상이라 글자수 × 높이 × 0.6 으로 단순 추정. anchor 보정 없음."""
    x, y = insert_xy
    if width_hint and width_hint > 0:
        w = width_hint
    else:
        w = max(1, len(text)) * height * 0.6
    return (x, y, x + w, y + height)


def extract_texts(dxf_path: Path, info: FullRenderInfo) -> list[dict]:
    """DXF 에서 TEXT/MTEXT 추출 → 픽셀 bbox 부여."""
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    out = []

    for e in msp:
        kind = e.dxftype()
        if kind == "TEXT":
            text = (e.dxf.text or "").strip()
            if not text:
                continue
            insert = (e.dxf.insert.x, e.dxf.insert.y)
            height = float(e.dxf.height) if e.dxf.height else 1.0
            rot = float(getattr(e.dxf, "rotation", 0.0))
            bbox_dxf = _estimate_text_bbox_dxf(insert, text, height)
        elif kind == "MTEXT":
            raw = e.text or ""
            text = _strip_mtext_format(raw)
            if not text:
                continue
            insert = (e.dxf.insert.x, e.dxf.insert.y)
            height = float(getattr(e.dxf, "char_height", 1.0)) or 1.0
            rot = float(getattr(e.dxf, "rotation", 0.0))
            width_hint = float(getattr(e.dxf, "width", 0.0))
            bbox_dxf = _estimate_text_bbox_dxf(insert, text, height, width_hint)
        else:
            continue

        bbox_px = dxf_bbox_to_px(bbox_dxf, info)
        ax_px, ay_px = dxf_point_to_px(insert[0], insert[1], info)

        out.append({
            "text": text,
            "type": kind,
            "layer": e.dxf.layer,
            "rotation": rot,
            "anchor_px": [int(ax_px), int(ay_px)],
            "bbox_dxf": list(bbox_dxf),
            "bbox_px": list(bbox_px),
        })

    return out
