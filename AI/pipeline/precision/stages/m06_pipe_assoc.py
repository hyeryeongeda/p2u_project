"""m06 — pipe-symbol NN 매칭 + line text 부여 + pipe-pipe union-find.

## 동작 원리

m05 의 polyline 들이 어떤 심볼 ↔ 어떤 심볼 을 잇는지 그래프화. 세 단계.

### 1. assoc_nn — pipe endpoint ↔ symbol bbox NN 매칭 (D1 mode)

각 polyline 의 **양 끝점** (degree=1 노드) 마다:
- 모든 심볼 bbox 외곽까지 최단거리 계산
- 가장 가까운 심볼 + 거리가 `tolerance_px=50` 이내면 → connect
- 그 외는 dangling

심볼 클래스 정보 (cls_v1) 가 있으면 D2-port mode 로 강화 가능 (현재 default OFF):
- VALVE = (left, right) port 좌표 사전 정의
- INSTRUMENT = (top) 1개
- 끝점 → port 거리로 매칭 (port 단위 in/out 까지)

결과 status:
- **connected**: 양 끝 모두 매칭 (서로 다른 심볼)
- **self_loop**: 양 끝 같은 심볼 (단일 심볼 안 closed loop — 보통 노이즈)
- **one_dangling**: 한쪽만 매칭
- **both_dangling**: 양쪽 다 매칭 실패

이미지 boundary margin (80px) 안에 끝점 있으면 off-page reference 가능성으로 표시
(현재 별도 처리 없음 — long-tail).

### 2. pipe_text — line_number / line_size 텍스트 → pipe 에 부여

각 (line_number, line_size) 텍스트 카테고리에 대해:
- `max_dist_px=30` 이내 가장 가까운 polyline 에 attribute 추가
- 같은 line_number 공유 polyline 들 = 하나의 **logical group** (같은 논리적 배관)

graph 의 edge 에 `line_numbers`, `line_sizes`, `logical_group_id` 채움. P&ID 의
`10"-PA-001-A1A` 같은 라인 식별자가 한 logical pipe 를 결정.

### 3. union — pipe-pipe 동치 클래스 (★ 핵심 metric)

직접 매칭 metric (양 끝 모두 symbol 닿음) 만으로는 60~70% 만 잡음. 진짜 그래프상
연결 여부를 보려면 **pipe-pipe 자체 연결** 도 union-find 로 묶어야.

세 가지 trigger 로 같은 동치 클래스 :

**Trigger 1 — endpoint share**: 두 polyline 이 endpoint 를 공유 (eps_endpoint=10px
grid bucket). chain 단계에서 이미 처리됐어야 하지만 corner 복원 누락 케이스 보강.

**Trigger 2 — T-junction**: polyline A 의 endpoint 가 polyline B 의 interior 에
`t_thr_px=2.0` 이내로 닿음. T 분기점. (chain 단계의 t_split 이 OFF 일 때 여기서 잡음.)

**Trigger 3 — open-end share**: 두 polyline 의 open end (degree=1) 가 거리
`open_end_eps=25` 이내 + 자연스러운 각도 연속 (180°-30° 이상). 실수로 끊긴 pipe 복구.
이게 graph_reach 를 70% → 85%+ 로 끌어올리는 핵심.

### group_status — 진짜 metric

union 결과 한 group 안의 **닿은 symbol 수** 기준:
- **group_full** (≥2 symbol): 양 끝이 graph 위에서 symbol 도달 가능 (★ 이게 진짜 연결)
- **group_partial** (1 symbol): 한 쪽만 도달
- **group_orphan** (0 symbol): 어느 symbol 에도 안 닿음

`graph_reach (full+partial)` 가 사람이 도면을 "연결됐다" 고 판단하는 기준에 가까움.
direct_connected (28-54%) vs graph_reach (78-88%) — 30% 갭이 long tail.

### Overlay
polyline 색 = group_status 별:
- group_full: 녹 / group_partial: 노랑 / group_orphan: 빨강

### 산출
    {run_dir}/06_assoc/
        assoc_nn.json       — endpoint NN → symbol 직접 매칭 결과 (status 별 통계)
        pipe_text.json      — line_number/size → pipe attribute + logical group
        pipe_groups.json    — ★ union-find 동치 클래스 + group_status (다운스트림 핵심)
        overlay.png         — group_status 색칠
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

from symbol_assoc import associate  # type: ignore  (_pkg/pc)
from line_number import assign_line_text  # type: ignore  (_pkg/pc)
from pipe_union import union_polylines  # type: ignore  (_pkg/pc)


# group_status → 색 (overlay)
GROUP_COLOR = {
    "group_full":    (40, 170, 60),     # 녹색
    "group_partial": (255, 200, 0),     # 노랑
    "group_orphan":  (220, 30, 30),     # 빨강
}


def _load_classes(classified_path: Path | None, n_symbols: int):
    """cls_v1 결과 → (classes, confs) 또는 (None, None)."""
    if classified_path is None or not classified_path.exists():
        return None, None
    cls = json.loads(classified_path.read_text())
    classes = [None] * n_symbols
    confs = [0.0] * n_symbols
    for r in cls.get("records", []):
        i = r.get("box_id")
        if i is not None and i < n_symbols:
            classes[i] = r.get("class_name")
            confs[i] = r.get("confidence", 0.0)
    return classes, confs


def _assoc_nn(prev_render_meta: dict, prev_detect_meta: dict,
              prev_classify_meta: dict | None, prev_pipe_meta: dict,
              out_dir: Path, tol_px: float, use_ports: bool,
              conf_thr: float) -> dict:
    chained = json.loads(Path(prev_pipe_meta["chained_path"]).read_text())
    polylines = chained["polylines"]
    symbols = json.loads(Path(prev_detect_meta["pred_clean_path"]).read_text())["detections"]
    img_size = tuple(prev_render_meta["image_size_px"])

    classes, confs = (None, None)
    if use_ports and prev_classify_meta:
        cls_path = prev_classify_meta.get("classified_path")
        # cls_v1 비활성 시 None — D2-port mode 자동 비활성, D1-bbox 로 fallback
        if cls_path:
            classes, confs = _load_classes(Path(cls_path), len(symbols))
    mode = "D2-port" if use_ports and classes else "D1-bbox"
    print(f"[m06] assoc: pipes={len(polylines)} symbols={len(symbols)} tol={tol_px}px mode={mode}")

    out = associate(polylines, symbols, tolerance_px=tol_px,
                    symbol_classes=classes, symbol_class_conf=confs,
                    class_conf_threshold=conf_thr,
                    image_size=img_size, boundary_margin_px=80)
    s = out["stats"]
    print(f"  connected={s['n_both_connected']}  one_dangling={s['n_one_dangling']}  "
          f"both_dangling={s['n_both_dangling']}  self_loop={s['n_self_loop']}")

    res = {
        "method": "m06-nn-endpoint",
        "params": {"tolerance_px": tol_px, "mode": mode},
        "stats": s,
        "edges": out["edges"],
        "n_symbols": len(symbols),
    }
    (out_dir / "assoc_nn.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    return res


def _pipe_text(prev_pipe_meta: dict, prev_text_meta: dict,
               out_dir: Path, max_dist: float = 30.0) -> dict:
    chained = json.loads(Path(prev_pipe_meta["chained_path"]).read_text())
    texts = json.loads(Path(prev_text_meta["texts_path"]).read_text())

    result = assign_line_text(chained["polylines"], texts, max_dist_px=max_dist)
    s = result["stats"]
    print(f"[m06] pipe_text: with line_number={s['n_pipes_with_line_number']}  "
          f"with line_size={s['n_pipes_with_line_size']}  "
          f"logical groups={s['n_logical_groups']}")

    res = {
        "params": {"max_dist_px": max_dist},
        "stats": s,
        "polyline_group_id": result["polyline_group_id"],
        "per_polyline": result["per_polyline"],
        "unmatched_text_idx": result["unmatched_text_idx"],
    }
    (out_dir / "pipe_text.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    return res


def _pipe_union(prev_pipe_meta: dict, assoc: dict, out_dir: Path,
                eps_endpoint: float = 10.0, t_thr_px: float = 2.0,
                open_end_eps: float = 25.0, open_end_angle_thr: float = 30.0,
                enable_open_end: bool = True) -> dict:
    chained = json.loads(Path(prev_pipe_meta["chained_path"]).read_text())
    polylines = chained["polylines"]
    edges = assoc["edges"]

    res = union_polylines(polylines,
                          eps_endpoint=eps_endpoint, t_thr_px=t_thr_px,
                          open_end_eps=open_end_eps,
                          open_end_angle_thr=open_end_angle_thr,
                          enable_open_end_collapse=enable_open_end)
    poly_group = res["polyline_pipe_group"]
    s = res["stats"]

    # group → 닿은 symbol id 집합
    group_syms: dict = defaultdict(set)
    for e in edges:
        g = poly_group[e["pipe_id"]]
        if e["from_symbol"] is not None:
            group_syms[g].add(e["from_symbol"])
        if e["to_symbol"] is not None:
            group_syms[g].add(e["to_symbol"])

    n_pipes = len(polylines)
    poly_status = []
    n_full = n_partial = n_orphan = 0
    _step_pipes = max(1, n_pipes // 10)
    for i in range(n_pipes):
        if i % _step_pipes == 0 or i == n_pipes - 1:
            print(f"[m06_pipe_assoc] pipe_status {i + 1}/{n_pipes}")
        g = poly_group[i]
        ns = len(group_syms.get(g, set()))
        if ns >= 2:
            poly_status.append("group_full")
            n_full += 1
        elif ns == 1:
            poly_status.append("group_partial")
            n_partial += 1
        else:
            poly_status.append("group_orphan")
            n_orphan += 1

    n_direct = sum(1 for e in edges
                   if e["from_symbol"] is not None and e["to_symbol"] is not None
                   and e["from_symbol"] != e["to_symbol"])
    print(f"[m06] union: groups={s['n_groups']}  largest={s['largest_group']}  isolated={s['n_isolated']}")
    print(f"  group_full={n_full} ({100 * n_full / n_pipes:.1f}%)  "
          f"partial={n_partial}  orphan={n_orphan}  direct={n_direct}")

    out = {
        "params": {"eps_endpoint": eps_endpoint, "t_thr_px": t_thr_px,
                   "open_end_eps": open_end_eps},
        "stats": {**s, "n_group_full": n_full, "n_group_partial": n_partial,
                  "n_group_orphan": n_orphan, "n_direct_connected": n_direct},
        "polyline_pipe_group": poly_group,
        "polyline_status": poly_status,
        "group_symbols": {str(g): sorted(syms) for g, syms in group_syms.items()},
    }
    (out_dir / "pipe_groups.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    return out


def _overlay(prev_render_meta: dict, prev_pipe_meta: dict, groups: dict,
             out_path: Path) -> None:
    Image.MAX_IMAGE_PIXELS = None
    full_png = Path(prev_render_meta["full_png"])
    chained = json.loads(Path(prev_pipe_meta["chained_path"]).read_text())
    img = Image.open(full_png).convert("RGB")
    draw = ImageDraw.Draw(img)
    poly_status = groups["polyline_status"]

    for i, p in enumerate(chained["polylines"]):
        st = poly_status[i] if i < len(poly_status) else "group_orphan"
        color = GROUP_COLOR.get(st, (180, 180, 180))
        pts = [(int(x), int(y)) for x, y in p["points_px"]]
        if len(pts) >= 2:
            draw.line(pts, fill=color, width=3)

    img.thumbnail((2500, 2500))
    img.save(out_path)


def run(prev_render_meta: dict, prev_detect_meta: dict,
        prev_classify_meta: dict | None, prev_text_meta: dict,
        prev_pipe_meta: dict, out_dir: Path,
        tol_px: float = 50.0, use_ports: bool = False, conf_thr: float = 0.5,
        text_max_dist: float = 30.0,
        union_eps_endpoint: float = 10.0, union_t_thr_px: float = 2.0,
        union_open_end_eps: float = 25.0, union_open_end_angle_thr: float = 30.0,
        union_enable_open_end: bool = True) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    assoc = _assoc_nn(prev_render_meta, prev_detect_meta, prev_classify_meta,
                      prev_pipe_meta, out_dir, tol_px, use_ports, conf_thr)
    _pipe_text(prev_pipe_meta, prev_text_meta, out_dir, max_dist=text_max_dist)
    groups = _pipe_union(prev_pipe_meta, assoc, out_dir,
                         eps_endpoint=union_eps_endpoint, t_thr_px=union_t_thr_px,
                         open_end_eps=union_open_end_eps,
                         open_end_angle_thr=union_open_end_angle_thr,
                         enable_open_end=union_enable_open_end)

    _overlay(prev_render_meta, prev_pipe_meta, groups, out_dir / "overlay.png")

    print(f"[m06] saved -> {out_dir}")
    return {
        "assoc_path": str(out_dir / "assoc_nn.json"),
        "pipe_text_path": str(out_dir / "pipe_text.json"),
        "pipe_groups_path": str(out_dir / "pipe_groups.json"),
    }
