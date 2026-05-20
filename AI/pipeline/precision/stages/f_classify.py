"""Stage F — 심볼 분류 (v3 is_valve + v5 fine + standalone + redistribute + absorb + dangling).

semes/symbol_classify/scripts/infer_hybrid_v3v5.py 의 흐름:
  Pass 1: 모든 박스에 v3 is_valve 추론
  Pass 2a: P5 매칭 main_tag 수집 (standalone 제외)
  Pass 2b: standalone 텍스트 식별 (별도 노드)
  Pass 2c: 재매핑 (잘못 매칭된 valve text)
  Pass 2d: 흡수 (P5 unmatched valve text → 인근 valve box)
  Pass 3: 박스별 fine_class 결정 (valve_path / v5 fine)
  Pass 4: standalone + dangling 별도 노드 추가
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from PIL import Image

from ..lib.classify.class_map import (
    FINE_CLASSES, FINE_TO_FE_CATEGORY,
    TAG_PREFIX_TO_FINE_CANDIDATES, STANDALONE_TEXT_PREFIXES,
)
from ..lib.classify.valve_logic import (
    extract_prefix, is_standalone,
    pick_valve_subtype, pick_non_valve_top,
    get_main_tag_info, spec_no_nc_hint,
    redistribute_valve_texts, absorb_dangling_valve_texts,
    VALVE_FINE_CLASSES,
)
from ..lib.common.crop import crop_with_padding
from ..lib.common.io import save_json, StageTimer

import config as C

Image.MAX_IMAGE_PIXELS = None


def run(render_out: dict, detect_out: dict, text_out: dict, match_out: dict,
        out_dir: Path) -> dict:
    with StageTimer("F_classify") as _:
        out_dir.mkdir(parents=True, exist_ok=True)
        from ultralytics import YOLO

        v3 = YOLO(str(C.CLS_VALVE_BINARY_WEIGHTS))
        v5 = YOLO(str(C.CLS_FINE_WEIGHTS))

        boxes = detect_out["detections"]
        img = Image.open(render_out["full_classify_png"]).convert("RGB")
        p5_per_sym = {e["symbol_id"]: e for e in match_out["per_symbol"]}
        texts = text_out["texts"]

        # standalone text 식별
        standalone_text_ids: dict[int, dict] = {}
        for ti, t in enumerate(texts):
            pfx = extract_prefix(t.get("text"))
            if pfx and pfx in STANDALONE_TEXT_PREFIXES:
                standalone_text_ids[ti] = t

        # Pass 1: v3 is_valve + crop caching
        crops = []
        is_valve_flags: list[bool] = []
        valve_confs: list[float] = []
        for i, b in enumerate(boxes):
            crop = crop_with_padding(img, b, C.CLS_PADDING)
            crops.append(crop)
            r = v3(crop, imgsz=C.CLS_IMGSZ, device=C.GPU_DEVICE, verbose=False)[0]
            names = r.names
            if isinstance(names, dict):
                valve_idx = next((k for k, v in names.items() if v == "valve"), None)
            else:
                valve_idx = names.index("valve") if "valve" in names else None
            v3_top1 = int(r.probs.top1)
            is_valve_flags.append(bool(v3_top1 == valve_idx))
            valve_confs.append(float(r.probs.data[valve_idx]) if valve_idx is not None else 0.0)

        # Pass 2a: P5 main_tag (standalone 제외)
        initial_tags: dict[int, dict] = {}
        for i in range(len(boxes)):
            txt, tbbox = get_main_tag_info(p5_per_sym, i)
            if txt:
                initial_tags[i] = {"text": txt, "text_bbox": tbbox}

        # Pass 2c: redistribute (잘못 매칭된 valve text)
        redistribution, moved_from = redistribute_valve_texts(
            boxes, is_valve_flags, initial_tags, max_dist=C.REDISTRIBUTE_MAX_DIST,
        )

        # Pass 2b/d: dangling 수집 + absorb
        unmatched_idx = match_out.get("unmatched_text_idx", [])
        dangling = []
        for ti in unmatched_idx:
            if ti >= len(texts):
                continue
            t = texts[ti]
            if t.get("category") not in ("TAG", "SPEC", "UNKNOWN"):
                continue
            pfx = extract_prefix(t.get("text"))
            if pfx and pfx in STANDALONE_TEXT_PREFIXES:
                continue  # standalone 은 별도 노드
            dangling.append({
                "text_idx": ti, "text": t.get("text"),
                "bbox_px": t.get("bbox_px"), "anchor_px": t.get("anchor_px"),
                "category": t.get("category"),
            })
        absorbed = absorb_dangling_valve_texts(
            boxes, is_valve_flags, initial_tags, redistribution, dangling,
            max_dist=C.ABSORB_MAX_DIST,
        )

        # Pass 3: 박스별 fine_class
        # v3/v5 분류 충돌 (v3=non-valve / v5=valve) 시 v5_non_valve_fallback 으로
        # 억지 non-valve top 잡으면 fine_conf 가 거의 0 (1e-4 ~ 0). 명백히 분류
        # 못 한 케이스이므로 임계 미만이면 records 에서 제외.
        CONFLICT_FALLBACK_MIN_CONF = 0.05
        records = []
        n_valve_path = n_nonvalve_path = n_v5_valve_top1 = 0
        n_dropped_low_conf_fallback = 0
        for i, b in enumerate(boxes):
            is_valve = is_valve_flags[i]
            valve_conf = valve_confs[i]

            if i in redistribution:
                effective_tag = redistribution[i]["text"]
                remap_src = redistribution[i]["src_bid"]
            elif i in absorbed:
                effective_tag = absorbed[i]["text"]
                remap_src = None
            elif i in moved_from:
                effective_tag = None
                remap_src = None
            else:
                effective_tag = initial_tags.get(i, {}).get("text")
                remap_src = None

            no_nc_hint = spec_no_nc_hint(p5_per_sym, i)
            v5_top1_class = None

            if is_valve:
                fine_class = pick_valve_subtype(effective_tag, no_nc_hint)
                fine_conf = round(valve_conf, 3)
                source = "v3_valve+text"
                # Fallback — tag 매칭 실패해서 generic "Valve" 로 떨어진 박스에 대해
                # v5 fine classifier 를 추가로 돌려 subclass 결정 시도.
                # tag 가 있는 valve 는 기존 경로 유지 (text 정보가 더 신뢰성 높음).
                if fine_class == "Valve" and not effective_tag:
                    v5_r = v5(crops[i], imgsz=C.CLS_IMGSZ, device=C.GPU_DEVICE, verbose=False)[0]
                    v5_top1_id = int(v5_r.probs.top1)
                    v5_top1_class = FINE_CLASSES[v5_top1_id]
                    if v5_top1_class in VALVE_FINE_CLASSES:
                        fine_class = v5_top1_class
                        fine_conf = round(float(v5_r.probs.data[v5_top1_id]), 3)
                        source = "v3_valve+v5_subtype_fallback"
                n_valve_path += 1
            else:
                v5_r = v5(crops[i], imgsz=C.CLS_IMGSZ, device=C.GPU_DEVICE, verbose=False)[0]
                v5_top1_id = int(v5_r.probs.top1)
                v5_top1_class = FINE_CLASSES[v5_top1_id]
                if v5_top1_class in VALVE_FINE_CLASSES:
                    n_v5_valve_top1 += 1
                    fine_class, fine_conf = pick_non_valve_top(v5_r)
                    source = "v5_non_valve_fallback"
                else:
                    fine_class = v5_top1_class
                    fine_conf = round(float(v5_r.probs.data[v5_top1_id]), 3)
                    source = "v5_fine"
                n_nonvalve_path += 1

            # v3/v5 충돌 fallback 인데 conf 거의 0 — 분류 신뢰 불가, 노드 만들지 않음.
            if source == "v5_non_valve_fallback" and fine_conf < CONFLICT_FALLBACK_MIN_CONF:
                n_dropped_low_conf_fallback += 1
                continue

            fe_cat = FINE_TO_FE_CATEGORY.get(fine_class, "OTHER")

            records.append({
                "node_id": f"sym_{i}", "type": "symbol",
                "box_id": i, "bbox_px": b,
                "fine_class": fine_class, "fine_conf": fine_conf,
                "fe_category": fe_cat, "source": source,
                "v3_is_valve": is_valve, "v3_valve_conf": round(valve_conf, 3),
                "v5_top1_if_used": v5_top1_class,
                "matched_tag_text": effective_tag, "no_nc_hint": no_nc_hint,
                "remapped_in": (i in redistribution),
                "remapped_out": (i in moved_from),
                "absorbed_in": (i in absorbed),
                "remap_src_bid": remap_src,
            })

        # Pass 4a: standalone text symbol 노드
        for ti, t in standalone_text_ids.items():
            pfx = extract_prefix(t.get("text"))
            cat = STANDALONE_TEXT_PREFIXES[pfx]
            records.append({
                "node_id": f"text_{ti}", "type": "text_symbol",
                "box_id": None, "bbox_px": t.get("bbox_px"),
                "fine_class": cat, "fine_conf": 1.0, "fe_category": "OTHER",
                "source": "standalone_text",
                "v3_is_valve": False, "v3_valve_conf": 0.0,
                "v5_top1_if_used": None, "matched_tag_text": t.get("text"),
                "no_nc_hint": None,
                "remapped_in": False, "remapped_out": False, "absorbed_in": False,
                "remap_src_bid": None,
            })

        # Pass 4b: 잔여 dangling 노드
        # prefix 없거나 매칭되는 fine candidate 가 없는 텍스트는 ghost 노드 만들지 않음.
        # ("Weight", "Kg", "SEMES Confidential", "PTFE(50L)", "CHEMICAL TANK" 같은
        #  카테고라이저가 UNKNOWN 으로 둔 노이즈 텍스트들이 fine_class="Other" 로 노드화되던 문제)
        absorbed_src_idx = {v["src_idx"] for v in absorbed.values() if v.get("src_idx") is not None}
        n_dangling_added = 0
        n_dangling_skipped = 0
        for d in dangling:
            ti = d.get("text_idx")
            if ti in absorbed_src_idx:
                continue
            pfx = extract_prefix(d.get("text"))
            cands = TAG_PREFIX_TO_FINE_CANDIDATES.get(pfx, []) if pfx else []
            if not cands:
                n_dangling_skipped += 1
                continue
            fine_class = cands[0]
            fe_cat = FINE_TO_FE_CATEGORY.get(fine_class, "OTHER")
            records.append({
                "node_id": f"dangling_{ti}", "type": "dangling_text_symbol",
                "box_id": None, "bbox_px": d.get("bbox_px"),
                "fine_class": fine_class, "fine_conf": 0.5, "fe_category": fe_cat,
                "source": "dangling_text",
                "v3_is_valve": False, "v3_valve_conf": 0.0,
                "v5_top1_if_used": None, "matched_tag_text": d.get("text"),
                "no_nc_hint": None,
                "remapped_in": False, "remapped_out": False, "absorbed_in": False,
                "remap_src_bid": None,
            })
            n_dangling_added += 1

        print(f"  symbol={n_valve_path + n_nonvalve_path} (valve {n_valve_path}, nonvalve {n_nonvalve_path}), "
              f"standalone={len(standalone_text_ids)}, dangling={n_dangling_added}"
              f"{f', skipped_noise_dangling={n_dangling_skipped}' if n_dangling_skipped else ''}"
              f"{f', dropped_low_conf_fallback={n_dropped_low_conf_fallback}' if n_dropped_low_conf_fallback else ''}")

        out_json = out_dir / "v3v5.json"
        save_json(out_json, {
            "n_boxes": len(boxes),
            "n_valve_path": n_valve_path,
            "n_nonvalve_path": n_nonvalve_path,
            "n_v5_valve_top1_conflict": n_v5_valve_top1,
            "n_remapped": len(redistribution),
            "n_absorbed": len(absorbed),
            "n_dangling_added": n_dangling_added,
            "remapping": [{"target_bid": k, **v} for k, v in redistribution.items()],
            "absorption": [{"target_bid": k, **v} for k, v in absorbed.items()],
            "records": records,
        })

    return {"v3v5_json": str(out_json), "records": records}
