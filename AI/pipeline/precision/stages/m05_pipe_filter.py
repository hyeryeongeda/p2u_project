"""m05 — DXF line entity → pipe 후보 polyline 추출 (dump → filter → chain).

## 동작 원리

### 핵심 가정
DXF 작성자는 line geometry 좌표를 정확히 그림. 그러므로 픽셀 기반 검출보다
**vector entity 직접 추출이 1순위**. 픽셀 폴백 (Hough/LSD) 은 dxf 부족 시에만.

### 입력
- 원본 DXF (LINE/LWPOLYLINE/POLYLINE/ARC/CIRCLE entity)
- m01 의 meta (좌표 변환)
- m02 의 심볼 박스 (라인 마스킹용)
- m04 의 텍스트 박스 (라인 마스킹용)

### 처리

**1. dump (`collect_lines`)**: ezdxf 로 DXF 순회, 모든 line-like entity 를 통일된
   `LineRecord` 로 (type, layer, linetype, lineweight, color, closed, in_block,
   points_dxf, points_px). INSERT 블록은 재귀 walk 하며 `in_block=True` 마킹.
   ARC 처리 모드:
   - **jump** (기본, §F7): 양 끝점 잇는 직선 1개로 단순화. P&ID 의 cross-over jump 표시
     (두 pipe 가 교차할 때 한 쪽이 작은 호로 점프) 를 끊긴 직선으로 단순화.
   - polyline: 16개 sample 로 폴리라인 (곡선 보존, 곡선 pipe 가 있을 때)
   - drop: ARC 완전 제거 (cross-over marker 가정 — 양 끝점도 안 잇음)

**2. filter (`filter_records`)**: 다단계 drop.
   - **layer blacklist**: DIMENSION, TEXT 관련 layer (`*DIM*`, `*TXT*`, ...) 제거
   - **closed 제거**: closed polyline (사각형/원) 은 박스/symbol 그래픽이라 pipe 아님
   - **in_block 제거**: block instance 내부 line 은 심볼 그래픽 (A11)
   - **너무 짧은 (<min_length_px=3) 제거**

**3. mask (`mask_record`)**: ★ 핵심.
   각 polyline 을 심볼 + 텍스트 bbox 들과 비교:
   - polyline ⊂ bbox → 완전 drop (심볼 내부 라인)
   - polyline ∩ bbox 부분 → bbox 모서리에서 clip, 외부 부분만 잔존
   심볼 박스 안의 graphics (예: valve internal line) 가 pipe 로 오인되는 거 차단.
   텍스트 박스도 같은 처리 (텍스트 underline / bracket 등 noise 차단).

**4. snap (`snap_segments`)**: pipe 끝점이 심볼 boundary 가까우면 (snap_range=40px)
   boundary 점으로 흡착. 2~5px 떠 있는 끝점이 매칭률 떨어뜨리는 거 보정.

**5. chain (`chain_segments`)**: ★ 또 한 번 핵심.
   - 모든 segment 의 endpoint 를 KDTree 로 grid bucket
   - ε(=eps_px=10) 이내 endpoint 들을 같은 **노드** 로 병합
   - 노드 차수(degree):
     - **degree=1**: open end (dangling). pipe 가 어디에도 안 닿음.
     - **degree=2**: 직진 corner — 두 segment 를 한 polyline 으로 merge. 90°/45° corner 자동 복원.
     - **degree≥3**: T-junction / cross / branch. 분기점.
   - dedupe: 같은 endpoint 쌍을 가진 segment 가 둘 이상이면 하나만.

### Overlay
- polyline: 파란색 line
- 노드: degree 별 색 (open_end=빨강, junction=녹, 일반 corner=회색)

### 산출
    {run_dir}/05_pipe/
        raw.json            — DXF entity dump (디버깅 용)
        filtered.json       — filter + mask + snap 후
        chained.json        — endpoint chaining 결과 ★ 다운스트림 입력
        overlay.png         — polyline + 노드 시각화
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw

from dxf_lines import collect_lines, stats as line_stats  # type: ignore  (_pkg/pc)
from dxf_render import FullRenderInfo  # type: ignore  (_pkg/sd)
from line_filter import filter_records  # type: ignore  (_pkg/pc)
from snap import snap_segments  # type: ignore  (_pkg/pc)
from symbol_mask import mask_record  # type: ignore  (_pkg/pc)
from cross_intersect import (  # type: ignore  (_pkg/pc)
    split_segments_at_endpoint_touches,
    split_segments_at_intersections,
)
from endpoint_graph import chain_segments  # type: ignore  (_pkg/pc)


def _polyline_length(points) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))


def _info_from_meta(meta: dict) -> FullRenderInfo:
    return FullRenderInfo(
        png_path=Path(meta["full_png"]),
        bbox_dxf=tuple(meta["dxf_bbox"]),
        image_size_px=tuple(meta["image_size_px"]),
    )


def _dump(dxf_path: Path, info: FullRenderInfo, out_dir: Path,
          arc_mode: str = "jump") -> dict:
    records = collect_lines(dxf_path, info, arc_mode=arc_mode)
    s = line_stats(records)
    print(f"[m05] dump: total={s['n_total']}  free={s['n_free']}  in_block={s['n_in_block']}")
    out = {
        "stats": s,
        "records": [r.to_dict() for r in records],
    }
    (out_dir / "raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    return out


def _filter(raw: dict, sym_boxes: list, text_boxes: list, out_dir: Path,
            min_length_px: float = 3.0, snap_range: float = 40.0,
            t_split: bool = False, t_thr_px: float = 1.5) -> dict:
    records = raw["records"]

    # Step 1: layer / in_block / closed / 길이 필터
    kept, fstat = filter_records(records, min_length_px=min_length_px)
    print(f"[m05] filter: {fstat['n_in']} → {fstat['n_out']}  drops={fstat['drops']}")

    # Step 2: 심볼 / 텍스트 bbox 마스킹
    all_boxes = list(sym_boxes) + list(text_boxes)
    print(f"[m05] mask boxes: symbols={len(sym_boxes)}  texts={len(text_boxes)}")

    masked: list[dict] = []
    _total_mask = len(kept)
    _step_mask = max(1, _total_mask // 10)
    for _idx, r in enumerate(kept):
        if _idx % _step_mask == 0 or _idx == _total_mask - 1:
            print(f"[m05_pipe_filter] masking {_idx + 1}/{_total_mask}")
        sub = mask_record(r, all_boxes)
        masked.extend(sub)

    # Step 3: 너무 짧은 segment drop
    final = [s for s in masked if _polyline_length(s["points_px"]) >= min_length_px]
    n_short = len(masked) - len(final)
    print(f"[m05] mask: {len(kept)} → {len(masked)} segs (drop_short={n_short}, final={len(final)})")

    # Step 3.5: endpoint snap to symbol boundary
    final, snap_stat = snap_segments(final, sym_boxes, snap_range=snap_range)
    print(f"[m05] snap: range={snap_range}px  "
          f"snapped={snap_stat['n_snapped_a'] + snap_stat['n_snapped_b']}/{snap_stat['n_total']}")

    # Step 4 (선택): targeted T-split
    if t_split:
        final, tstat = split_segments_at_endpoint_touches(final, touch_thr_px=t_thr_px)
        print(f"[m05] T-split: touches={tstat['n_endpoint_touches']}  "
              f"segments {tstat['n_segs_in']} → {tstat['n_segs_out']}")

    out = {
        "stats": {
            "filter": fstat,
            "n_symbol_boxes": len(sym_boxes),
            "n_text_boxes": len(text_boxes),
            "n_after_mask": len(masked),
            "n_dropped_short": n_short,
            "n_final": len(final),
        },
        "params": {"min_length_px": min_length_px, "snap_range": snap_range,
                   "t_split": t_split, "t_thr_px": t_thr_px},
        "segments": final,
    }
    (out_dir / "filtered.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    return out


def _chain(filtered: dict, out_dir: Path, eps_px: float = 10.0) -> dict:
    out = chain_segments(filtered["segments"], eps_px=eps_px)
    s = out["stats"]
    print(f"[m05] chain: in={s['n_segments_in']}  unique={s['n_segments_unique']}  "
          f"nodes={s['n_nodes']}  junction={s['n_junction']}  open_end={s['n_endpoint']}")
    res = {
        "stats": s,
        "params": {"eps_px": eps_px},
        "polylines": out["polylines"],
        "nodes": out["nodes"],
    }
    (out_dir / "chained.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    return res


def _overlay(chained: dict, full_png: Path, out_path: Path) -> None:
    Image.MAX_IMAGE_PIXELS = None
    img = Image.open(full_png).convert("RGB")
    draw = ImageDraw.Draw(img)
    for p in chained["polylines"]:
        pts = [(int(x), int(y)) for x, y in p["points_px"]]
        if len(pts) >= 2:
            draw.line(pts, fill=(0, 130, 220), width=2)
    # nodes (open-end 빨강, junction 녹, 일반 회색)
    for n in chained["nodes"]:
        x, y = int(n["x"]), int(n["y"])
        deg = n.get("degree", 0)
        color = (220, 30, 30) if deg == 1 else ((40, 170, 60) if deg >= 3 else (180, 180, 180))
        r = 4
        draw.ellipse([x - r, y - r, x + r, y + r], outline=color, width=1)
    img.thumbnail((2500, 2500))
    img.save(out_path)


def run(prev_render_meta: dict, prev_detect_meta: dict, prev_text_meta: dict,
        out_dir: Path,
        arc_mode: str = "jump",
        min_length_px: float = 3.0,
        snap_range: float = 40.0,
        t_split: bool = False,
        t_thr_px: float = 1.5,
        eps_px: float = 10.0) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    info = _info_from_meta(prev_render_meta)
    dxf_path = Path(prev_render_meta["dxf_path"])

    # symbol bboxes (m02)
    sym_boxes = json.loads(Path(prev_detect_meta["pred_clean_path"]).read_text())["detections"]
    # text bboxes (m04)
    texts = json.loads(Path(prev_text_meta["texts_path"]).read_text())
    text_boxes = [t["bbox_px"] for t in texts]

    raw = _dump(dxf_path, info, out_dir, arc_mode=arc_mode)
    filtered = _filter(raw, sym_boxes, text_boxes, out_dir,
                       min_length_px=min_length_px, snap_range=snap_range,
                       t_split=t_split, t_thr_px=t_thr_px)
    chained = _chain(filtered, out_dir, eps_px=eps_px)

    _overlay(chained, Path(prev_render_meta["full_png"]), out_dir / "overlay.png")

    print(f"[m05] saved -> {out_dir}")
    return {
        "raw_path": str(out_dir / "raw.json"),
        "filtered_path": str(out_dir / "filtered.json"),
        "chained_path": str(out_dir / "chained.json"),
        "n_polylines": len(chained["polylines"]),
    }
