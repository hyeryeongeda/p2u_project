"""m04 — DXF text 추출 + 룰 분류 + 심볼-텍스트 NN 매칭 [+ 선택 VLM 보강].

## 동작 원리

### 입력
- 원본 DXF (TEXT/MTEXT entity 직접 추출 — OCR 필요 없음)
- m01 의 meta (DXF→픽셀 좌표 변환)
- m02 의 `pred_clean.json` (심볼 박스)

### 왜 OCR 안 쓰는가
DXF 는 vector 라 텍스트가 entity 로 명시 (`TEXT.dxf.text`). 매우 정확하고 빠름.
OCR 은 이미지 기반이라 P&ID 의 작은 글자 (8~10pt) 에서 자주 실패.

### 처리

**1. 추출 (`extract_texts`)**: DXF modelspace 의 모든 TEXT/MTEXT entity 순회.
   MTEXT 는 `\\P`/`\\f...` 같은 포맷 코드 제거 후 평문화. bbox 는 글자 수 × 높이 × 0.6
   로 추정 (폰트 폭 미상이라 근사).

**2. 룰 분류 (`classify_all`)**: 정규식 기반으로 카테고리 부여.
   - TAG: `^[A-Z]{1,3}\\d+` (예: AV34, HE01, FT-201)
   - LINE_SIZE: `^\\d+["']?$` (예: 3", 10")
   - PIPE_ID: `\\d+"-[A-Z0-9]+-\\d+-[A-Z0-9]+` (예: 10"-PA-001-A1A)
   - SPEC: 코드 사전 (PA, CW, ...)
   - PURE_NUMBER, NOTE, FLOW_DIR, UNIT, UNKNOWN 등
   매칭 가능한 카테고리만 (`MATCHABLE` = TAG, SPEC, UNKNOWN) 매칭 단계로.

**3. NN 매칭 (`match_nn`)**: 모든 (텍스트, 심볼) 후보 쌍을 거리 오름차순 정렬 후 greedy.
   - 박스 내부 anchor 텍스트 → 거리 = -1 (절대 우선)
   - `max_dist=200px` 초과 후보 제외
   - 카테고리별 cardinality 룰 (예: 한 심볼당 TAG 1개, SPEC 여러 개) 적용
   - 결과: per_symbol 의 `texts` 리스트 (1심볼 ↔ N텍스트)

### VLM 보강 (`--enable-vlm`)
P1 만으로 매칭 안 된 hard cases (TAG 카테고리 매칭 자체가 없는 심볼) 에만 Qwen 호출:
   - 박스 주변 padding 100px crop
   - 거리 300px 이내 + 카테고리 신뢰 가능한 텍스트 후보 8개 추림
   - VLM 에 "이 메인 심볼의 메인 태그 1개 골라" 질의
   - 응답이 후보 중 정확히 하나면 매칭 추가 (closed-set 강제)
P1 매칭률 60~80% → P5 후 80~95%. 비용: Qwen 27B GPU 메모리 + 호출당 1~3초.

### Overlay
- 매칭된 심볼: 녹 박스 + 텍스트 라벨 (다중이면 줄바꿈)
- 미매칭 심볼: 빨강 박스
- 모든 텍스트: 옅은 파랑 박스
- 심볼-텍스트 연결선: 노랑 얇게

### 산출
    {run_dir}/04_text_match/
        texts.json         — 추출/분류된 모든 텍스트
        match_nn.json      — P1 NN 매칭 (per_symbol)
        match_vlm.json     — (--enable-vlm 시) VLM 보강 결과
        overlay.png        — 매칭 시각화
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image

# bundled libs (config.py 가 _pkg/{sd,tm,...} 를 sys.path 에 추가)
from extract.dxf_text import extract_texts  # type: ignore
from classify.rule import MATCHABLE, category_counts, classify_all  # type: ignore
from match.nn import match_nn  # type: ignore
from match.rules import DEFAULT_CARDINALITY  # type: ignore
from viz import draw_overlay  # type: ignore
from dxf_render import FullRenderInfo  # type: ignore  (_pkg/sd)


def _run_p1(prev_render_meta: dict, prev_detect_meta: dict,
            out_dir: Path, max_dist: float) -> tuple[list, dict]:
    """P1 NN 매칭. (texts, matches) 반환."""
    info = FullRenderInfo(
        png_path=Path(prev_render_meta["full_png"]),
        bbox_dxf=tuple(prev_render_meta["dxf_bbox"]),
        image_size_px=tuple(prev_render_meta["image_size_px"]),
    )
    dxf_path = Path(prev_render_meta["dxf_path"])
    pred_clean = Path(prev_detect_meta["pred_clean_path"])

    texts = extract_texts(dxf_path, info)
    texts = classify_all(texts)
    counts = category_counts(texts)
    n_matchable = sum(1 for t in texts if t["category"] in MATCHABLE)
    print(f"[m04] texts={len(texts)}  matchable={n_matchable}  counts={counts}")

    pred = json.loads(pred_clean.read_text())["detections"]
    print(f"[m04] symbols={len(pred)}")

    matches = match_nn(pred, texts, max_dist=max_dist,
                       category_filter=MATCHABLE,
                       cardinality_rule=DEFAULT_CARDINALITY)
    per_sym = matches["per_symbol"]
    matched = sum(1 for e in per_sym if e["texts"])
    print(f"[m04] P1 matched: {matched}/{len(per_sym)} ({matched / max(1, len(per_sym)) * 100:.1f}%)")

    (out_dir / "texts.json").write_text(json.dumps(texts, ensure_ascii=False, indent=2))
    (out_dir / "match_nn.json").write_text(json.dumps({
        "method": "P1-nn-1toN+filter+cardinality",
        "max_dist": max_dist,
        "category_filter": sorted(MATCHABLE),
        "cardinality_rule": DEFAULT_CARDINALITY,
        "category_counts": counts,
        "n_symbols": len(pred),
        "n_texts": len(texts),
        "n_matchable_texts": n_matchable,
        "n_symbols_matched": matched,
        "unmatched_text_idx": matches["unmatched_text_idx"],
        "filtered_out_text_idx": matches["filtered_out_text_idx"],
        "per_symbol": per_sym,
    }, ensure_ascii=False, indent=2))
    return texts, matches


def _crop_around(img: Image.Image, bbox, padding: int) -> Image.Image:
    x1, y1, x2, y2 = bbox
    W, H = img.size
    return img.crop((max(0, int(x1) - padding), max(0, int(y1) - padding),
                     min(W, int(x2) + padding), min(H, int(y2) + padding)))


def _collect_candidates(symbol_bbox, texts, taken_idx: set,
                        cand_dist: float, max_n: int,
                        exclude_categories: set | None = None) -> list:
    cx, cy = (symbol_bbox[0] + symbol_bbox[2]) / 2, (symbol_bbox[1] + symbol_bbox[3]) / 2
    cands = []
    for ti, t in enumerate(texts):
        cat = t.get("category", "UNKNOWN")
        if exclude_categories and cat in exclude_categories:
            continue
        if ti in taken_idx:
            continue
        tx = (t["bbox_px"][0] + t["bbox_px"][2]) / 2
        ty = (t["bbox_px"][1] + t["bbox_px"][3]) / 2
        d = math.hypot(cx - tx, cy - ty)
        if d <= cand_dist:
            cands.append((ti, t["text"], d))
    cands.sort(key=lambda x: x[2])
    return cands[:max_n]


def _run_vlm(matches: dict, texts: list, full_png_classify: Path,
             out_dir: Path, qwen_path: str, qwen_device: str,
             crop_padding: int = 100, cand_dist: float = 300.0,
             max_candidates: int = 8) -> dict:
    """P5 VLM 보강. P1 결과 위에 어려운 케이스만 Qwen 호출."""
    from vlm.qwen_vlm import QwenVLMMatcher  # type: ignore
    Image.MAX_IMAGE_PIXELS = None

    vlm = QwenVLMMatcher(model_path=qwen_path, device=qwen_device)
    vlm.load()

    per_symbol = matches["per_symbol"]
    img = Image.open(full_png_classify).convert("RGB")
    print(f"[m04-vlm] crop source: {full_png_classify.name}")

    taken: set[int] = set()
    for entry in per_symbol:
        for t in entry["texts"]:
            taken.add(t["text_idx"])

    # hard cases — TAG 가 없는 심볼
    hard = []
    for i, entry in enumerate(per_symbol):
        has_tag = any(t.get("category") == "TAG" for t in entry["texts"])
        if not has_tag:
            hard.append(i)
    print(f"[m04-vlm] hard cases: {len(hard)} / {len(per_symbol)}")

    additions = []
    for n, si in enumerate(hard, 1):
        entry = per_symbol[si]
        cands = _collect_candidates(
            entry["symbol_bbox"], texts, taken, cand_dist, max_candidates,
            exclude_categories={"PURE_NUMBER", "LINE_SIZE", "PIPE_ID"},
        )
        if not cands:
            continue
        cand_texts = [c[1] for c in cands]
        crop = _crop_around(img, entry["symbol_bbox"], crop_padding)
        chosen = vlm.match_symbol(crop, cand_texts)
        if chosen is None:
            continue
        chosen_pair = next((c for c in cands if c[1] == chosen), None)
        if chosen_pair is None:
            continue
        ti, _, dist = chosen_pair
        if ti in taken:
            continue
        entry["texts"].append({
            "text_idx": ti, "text": chosen,
            "text_bbox": texts[ti]["bbox_px"],
            "category": texts[ti].get("category", "UNKNOWN"),
            "distance": round(dist, 1), "mode": "vlm",
        })
        entry["texts"].sort(key=lambda x: (x["distance"], x["text"]))
        taken.add(ti)
        additions.append((si, ti, chosen))
        print(f"  [{n}/{len(hard)}] sym={si} +{chosen}")

    matched = sum(1 for e in per_symbol if e["texts"])
    print(f"[m04-vlm] +{len(additions)} additions  → matched: {matched}/{len(per_symbol)}")

    out_path = out_dir / "match_vlm.json"
    out_path.write_text(json.dumps({
        "method": "P5-vlm on P1",
        "vlm_additions": [{"symbol_id": s, "text_idx": ti, "text": tx} for s, ti, tx in additions],
        "n_symbols_matched": matched,
        "per_symbol": per_symbol,
    }, ensure_ascii=False, indent=2))
    return {"per_symbol": per_symbol}


def run(prev_render_meta: dict, prev_detect_meta: dict,
        out_dir: Path, max_dist: float = 200.0,
        enable_vlm: bool = False,
        qwen_path: str = "Qwen/Qwen2.5-VL-72B-Instruct",
        qwen_device: str = "cuda:0") -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    texts, matches = _run_p1(prev_render_meta, prev_detect_meta, out_dir, max_dist)

    if enable_vlm:
        full_classify = Path(prev_render_meta["full_classify_png"])
        matches = _run_vlm(matches, texts, full_classify, out_dir,
                           qwen_path=qwen_path, qwen_device=qwen_device)

    # overlay (color-preserving full.png 위에)
    full_png = Path(prev_render_meta["full_png"])
    draw_overlay(full_png, matches, texts, out_dir / "overlay.png")

    print(f"[m04] saved -> {out_dir}")
    return {
        "texts_path": str(out_dir / "texts.json"),
        "match_path": str(out_dir / ("match_vlm.json" if enable_vlm else "match_nn.json")),
        "n_texts": len(texts),
    }
