"""Stage E — Pipe 연결관계 해석.

7 sub-step:
  1. DXF line entity dump (lib.pipe.dxf_lines.collect_lines)
  2. layer/length filter (lib.pipe.line_filter.filter_records)
  3. symbol + text bbox masking (lib.pipe.symbol_mask.mask_record)
  4. snap to symbol boundary (lib.pipe.snap.snap_segments)
  5. chain segments → polylines (lib.pipe.endpoint_graph.chain_segments)
  6. associate to symbols (lib.pipe.symbol_assoc.associate)
  7. line_number / outlet 매칭 (lib.pipe.line_number.assign_line_text)
  8. union-find groups + label-aware status (lib.pipe.pipe_union + Phase 2)

산출: chained.json + assoc.json + pipe_text.json + pipe_groups.json
"""
from __future__ import annotations

import ezdxf
from collections import defaultdict
from pathlib import Path

from ..lib.pipe.dxf_lines import collect_lines
from ..lib.pipe.line_filter import filter_records
from ..lib.pipe.symbol_mask import mask_record
from ..lib.pipe.snap import snap_segments
from ..lib.pipe.endpoint_graph import chain_segments
from ..lib.pipe.symbol_assoc import associate
from ..lib.pipe.line_number import assign_line_text, STANDALONE_OUTLET_PREFIXES
from ..lib.pipe.pipe_union import union_polylines
from ..lib.render.dxf_render import FullRenderInfo
from ..lib.common.io import load_json, save_json, StageTimer

import config as C


def _info_from_meta(meta_path: Path) -> FullRenderInfo:
    m = load_json(meta_path)
    return FullRenderInfo(
        png_path=Path(m["png_path"]),
        bbox_dxf=tuple(m["dxf_bbox"]),
        image_size_px=tuple(m["image_size_px"]),
    )


def _polyline_length(pts) -> float:
    import math
    if len(pts) < 2:
        return 0.0
    total = 0.0
    for a, b in zip(pts, pts[1:]):
        total += math.hypot(b[0] - a[0], b[1] - a[1])
    return total


def run(render_out: dict, detect_out: dict, text_out: dict, out_dir: Path) -> dict:
    with StageTimer("E_pipe") as _:
        out_dir.mkdir(parents=True, exist_ok=True)
        dxf_path = Path(render_out["dxf_path"]).expanduser().resolve()
        info = _info_from_meta(Path(render_out["meta_color"]))
        symbols = detect_out["detections"]
        texts = text_out["texts"]

        # 1. DXF line dump
        records = collect_lines(dxf_path, info)
        print(f"  1. dump: {len(records)} records")

        # 2. layer / length filter
        kept, fstat = filter_records([r.to_dict() for r in records],
                                     min_length_px=3.0)
        print(f"  2. filter: {fstat['n_in']} → {fstat['n_out']}")

        # 3. symbol + text bbox masking
        sym_boxes = [tuple(b) for b in symbols]
        txt_boxes = [tuple(t["bbox_px"]) for t in texts if t.get("bbox_px")]
        all_boxes = sym_boxes + txt_boxes
        masked = []
        for r in kept:
            sub = mask_record(r, all_boxes, sym_boxes=sym_boxes)
            masked.extend(sub)
        # 마스킹 후 짧은 segment 제거
        masked = [s for s in masked if _polyline_length(s["points_px"]) >= 3.0]
        print(f"  3. mask: {len(masked)} segments after mask")

        # 4. snap endpoints to symbol boundary
        snapped, snap_stat = snap_segments(masked, sym_boxes, snap_range=40.0)
        print(f"  4. snap: endpoints {snap_stat['n_snapped_a']+snap_stat['n_snapped_b']}/{snap_stat['n_total']}")

        # 5. chain → polylines
        chain_res = chain_segments(snapped, eps_px=2.0)
        polylines = chain_res["polylines"]
        print(f"  5. chain: {len(polylines)} polylines")
        save_json(out_dir / "chained.json", {
            "polylines": polylines,
            "stats": chain_res.get("stats", {}),
        })

        # 6. associate polyline endpoints to symbols
        assoc = associate(polylines, sym_boxes, tolerance_px=C.PIPE_ASSOC_TOL)
        print(f"  6. assoc: {len(assoc['edges'])} edges")
        save_json(out_dir / "assoc.json", assoc)

        # 7. line_number / outlet 매칭 (Phase 1: max_dist 60, STANDALONE outlet 추가)
        line_text = assign_line_text(polylines, texts, max_dist_px=C.PIPE_TEXT_MAX_DIST)
        s = line_text["stats"]
        print(f"  7. pipe_text: line_number {s['n_pipes_with_line_number']}, "
              f"line_size {s['n_pipes_with_line_size']}, "
              f"outlet {s.get('n_pipes_with_outlet', 0)}")
        save_json(out_dir / "pipe_text.json", line_text)

        # 8. union + label-aware group_status (Phase 2)
        union = union_polylines(polylines,
                                eps_endpoint=C.PIPE_UNION_EPS_ENDPOINT,
                                t_thr_px=C.PIPE_UNION_T_THR,
                                open_end_eps=C.PIPE_UNION_OPEN_END_EPS,
                                open_end_angle_thr=C.PIPE_UNION_OPEN_END_ANGLE,
                                enable_open_end_collapse=True)
        poly_group = union["polyline_pipe_group"]

        # group_syms: edges 의 from/to_symbol 집계
        group_syms = defaultdict(set)
        for e in assoc["edges"]:
            g = poly_group[e["pipe_id"]]
            if e.get("from_symbol") is not None:
                group_syms[g].add(e["from_symbol"])
            if e.get("to_symbol") is not None:
                group_syms[g].add(e["to_symbol"])

        # Phase 2: group label anchor (line_number + outlet)
        group_labels = defaultdict(int)
        per = line_text.get("per_polyline", [])
        for i in range(len(polylines)):
            if i >= len(per): break
            g = poly_group[i]
            n_lbl = len(per[i].get("line_numbers", [])) + len(per[i].get("outlets", []))
            if n_lbl:
                group_labels[g] += n_lbl

        poly_status = []
        for i in range(len(polylines)):
            g = poly_group[i]
            ns = len(group_syms.get(g, set()))
            nl = group_labels.get(g, 0)
            anchors = ns + nl
            if anchors >= 2:
                poly_status.append("group_full" if ns >= 2 else "group_full_labeled")
            elif anchors == 1:
                poly_status.append("group_partial")
            else:
                poly_status.append("group_orphan")

        from collections import Counter as _C
        st_cnt = _C(poly_status)
        print(f"  8. union+status: {dict(st_cnt)}")

        groups_data = {
            "polyline_pipe_group": poly_group,
            "polyline_status": poly_status,
            "group_symbols": {str(g): sorted(syms) for g, syms in group_syms.items()},
            "stats": {**union.get("stats", {}), **st_cnt},
        }
        save_json(out_dir / "pipe_groups.json", groups_data)

    return {
        "chained_json": str(out_dir / "chained.json"),
        "assoc_json": str(out_dir / "assoc.json"),
        "pipe_text_json": str(out_dir / "pipe_text.json"),
        "pipe_groups_json": str(out_dir / "pipe_groups.json"),
        "n_polylines": len(polylines),
        "polylines": polylines,
        "assoc_edges": assoc["edges"],
        "pipe_text": line_text,
        "polyline_status": poly_status,
        "polyline_pipe_group": poly_group,
        "group_symbols": dict(group_syms),
    }
