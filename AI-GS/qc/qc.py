"""YOLO 라벨 QC 통합 도구 — 단일 스크립트.

기능:
  1. HTTP 서버 자체 내장 (외부 `python -m http.server` 불필요)
  2. 홈 페이지에서 source/split 선택 → 뷰어 진입
  3. 뷰어에서 drag (추가) / click (기존 삭제 토글) 으로 편집
  4. "Save & Apply" 버튼 → 라벨 파일에 즉시 반영 (kill / delete / annotate)
  5. "Cleanup (NMS+Containment)" 버튼 → 자동 정리

실행:
    python qc.py
    python qc.py --port 9000 --no-browser

데이터 구조 (paths.py 가 가리키는 곳):
    $DATA_ROOT/
      train/{images,labels,overlays}/<source>/    source = real / real_random / synth
      val/{images,labels,overlays}/<source>/       source = real / real_random
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.paths import (DATA_DIR,
                        REAL_TRAIN_IMG, REAL_TRAIN_LBL, REAL_TRAIN_OVL,
                        REAL_VAL_IMG, REAL_VAL_LBL, REAL_VAL_OVL,
                        REAL_RANDOM_TRAIN_IMG, REAL_RANDOM_TRAIN_LBL, REAL_RANDOM_TRAIN_OVL,
                        REAL_RANDOM_VAL_IMG, REAL_RANDOM_VAL_LBL, REAL_RANDOM_VAL_OVL,
                        SYNTH_TRAIN_IMG, SYNTH_TRAIN_LBL, SYNTH_TRAIN_OVL)

TILE_SIZE = 1024

# (source, split) → (img_dir, lbl_dir, ovl_dir)
SOURCES = {
    ("real", "train"): (REAL_TRAIN_IMG, REAL_TRAIN_LBL, REAL_TRAIN_OVL),
    ("real", "val"): (REAL_VAL_IMG, REAL_VAL_LBL, REAL_VAL_OVL),
    ("real_random", "train"): (REAL_RANDOM_TRAIN_IMG, REAL_RANDOM_TRAIN_LBL, REAL_RANDOM_TRAIN_OVL),
    ("real_random", "val"): (REAL_RANDOM_VAL_IMG, REAL_RANDOM_VAL_LBL, REAL_RANDOM_VAL_OVL),
    ("synth", "train"): (SYNTH_TRAIN_IMG, SYNTH_TRAIN_LBL, SYNTH_TRAIN_OVL),
}


# ──────────────────────────────────────────────────────────
# 라벨 I/O
# ──────────────────────────────────────────────────────────

def read_yolo(p: Path):
    """txt → 픽셀 bbox 리스트."""
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) != 5:
            continue
        try:
            cls, cx, cy, w, h = parts
            cx, cy, w, h = float(cx), float(cy), float(w), float(h)
        except ValueError:
            continue
        T = TILE_SIZE
        out.append({
            "cls": int(cls),
            "x1": round((cx - w / 2) * T),
            "y1": round((cy - h / 2) * T),
            "x2": round((cx + w / 2) * T),
            "y2": round((cy + h / 2) * T),
        })
    return out


def bbox_to_yolo(bb, tile_size=TILE_SIZE):
    cx = (bb["x1"] + bb["x2"]) / 2 / tile_size
    cy = (bb["y1"] + bb["y2"]) / 2 / tile_size
    w = (bb["x2"] - bb["x1"]) / tile_size
    h = (bb["y2"] - bb["y1"]) / tile_size
    return f"0 {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"


def regenerate_overlay(img_path: Path, lbl_path: Path, ovl_path: Path) -> bool:
    """타일 한 장에 대해 라벨 기반 overlay PNG 다시 그림.
    PIL 미설치면 silent skip (False 반환)."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False
    if not img_path.exists():
        return False
    try:
        img = Image.open(img_path).convert("RGB")
    except Exception:
        return False
    boxes = read_yolo(lbl_path)
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 14)
    except Exception:
        font = ImageFont.load_default()
    for bb in boxes:
        draw.rectangle([bb["x1"], bb["y1"], bb["x2"], bb["y2"]],
                       outline=(229, 57, 53), width=3)
    n = len(boxes)
    draw.rectangle([0, 0, 90, 24], fill=(255, 255, 255))
    draw.text((6, 4), f"{n} boxes", fill=(229, 57, 53), font=font)
    ovl_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(ovl_path)
    return True


# ──────────────────────────────────────────────────────────
# Apply (kill / delete / annotate)
# ──────────────────────────────────────────────────────────

def apply_qc(payload: dict) -> dict:
    """브라우저 POST 본문 → 라벨 반영. 결과 stat dict 반환."""
    source = payload.get("source")
    split = payload.get("split")
    if (source, split) not in SOURCES:
        return {"ok": False, "error": f"unknown source/split: {source}/{split}"}
    img_dir, lbl_dir, ovl_dir = SOURCES[(source, split)]
    kill_set = set(payload.get("kill_list", []))
    deletions = payload.get("deletions", {})
    annotations = payload.get("annotations", {})

    # 1) kill
    n_killed = 0
    for name in kill_set:
        for p in (img_dir / f"{name}.png", lbl_dir / f"{name}.txt", ovl_dir / f"{name}.png"):
            if p.exists():
                p.unlink()
                n_killed += 1

    # 2) deletions (인덱스 기반 줄 제거)
    n_tiles_del = n_bboxes_del = 0
    for name, indices in deletions.items():
        if name in kill_set:
            continue
        lbl_path = lbl_dir / f"{name}.txt"
        if not lbl_path.exists():
            continue
        lines = [l for l in lbl_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        idx_set = {int(i) for i in indices}
        kept = [l for i, l in enumerate(lines) if i not in idx_set]
        dropped = len(lines) - len(kept)
        if dropped > 0:
            lbl_path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
            n_tiles_del += 1
            n_bboxes_del += dropped

    # 3) annotations (append)
    n_tiles_ann = n_bboxes_ann = 0
    for name, bboxes in annotations.items():
        if name in kill_set or not bboxes:
            continue
        lbl_path = lbl_dir / f"{name}.txt"
        if not lbl_path.parent.exists():
            continue
        existing = lbl_path.read_text(encoding="utf-8").rstrip() if lbl_path.exists() else ""
        new_lines = [bbox_to_yolo(bb) for bb in bboxes]
        combined = (existing + "\n" + "\n".join(new_lines)).strip() if existing else "\n".join(new_lines)
        lbl_path.write_text(combined + "\n", encoding="utf-8")
        n_tiles_ann += 1
        n_bboxes_ann += len(new_lines)

    # 4) overlay PNG 재생성 (kill 된 타일 제외, deletions/annotations 영향 받은 타일 전부)
    affected = set(deletions.keys()) | set(annotations.keys())
    affected -= kill_set
    n_ovl = 0
    for name in affected:
        img_path = img_dir / f"{name}.png"
        lbl_path = lbl_dir / f"{name}.txt"
        ovl_path = ovl_dir / f"{name}.png"
        if regenerate_overlay(img_path, lbl_path, ovl_path):
            n_ovl += 1

    return {
        "ok": True,
        "killed": n_killed,
        "deletions_tiles": n_tiles_del,
        "deletions_bboxes": n_bboxes_del,
        "annotations_tiles": n_tiles_ann,
        "annotations_bboxes": n_bboxes_ann,
        "overlays_regenerated": n_ovl,
    }


# ──────────────────────────────────────────────────────────
# Post-process (NMS + containment)
# ──────────────────────────────────────────────────────────

def _to_xyxy(b):
    cls, cx, cy, w, h = b
    return cls, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

def _to_yolo(cls, x1, y1, x2, y2):
    cx = (x1 + x2) / 2; cy = (y1 + y2) / 2
    w = x2 - x1; h = y2 - y1
    return f"{cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"

def _area(b):
    return max(0.0, b[3] - b[1]) * max(0.0, b[4] - b[2])

def _iou(a, b):
    ix1 = max(a[1], b[1]); iy1 = max(a[2], b[2])
    ix2 = min(a[3], b[3]); iy2 = min(a[4], b[4])
    iw = max(0.0, ix2 - ix1); ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter == 0: return 0.0
    return inter / (_area(a) + _area(b) - inter)

def _contain(outer, inner):
    ix1 = max(outer[1], inner[1]); iy1 = max(outer[2], inner[2])
    ix2 = min(outer[3], inner[3]); iy2 = min(outer[4], inner[4])
    iw = max(0.0, ix2 - ix1); ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    a = _area(inner)
    return inter / a if a > 0 else 0.0

def _cleanup(boxes, iou_thr, contain_thr):
    log = {"contain_dropped": 0, "merged_pairs": 0}
    if not boxes: return boxes, log
    keep = [True] * len(boxes)
    order = sorted(range(len(boxes)), key=lambda i: -_area(boxes[i]))
    for ii, i in enumerate(order):
        if not keep[i]: continue
        for j in order[ii + 1:]:
            if not keep[j]: continue
            if _area(boxes[j]) > _area(boxes[i]): continue
            if _contain(boxes[i], boxes[j]) >= contain_thr:
                if _area(boxes[j]) / _area(boxes[i]) < 0.95:
                    keep[j] = False
                    log["contain_dropped"] += 1
    boxes = [b for k, b in zip(keep, boxes) if k]
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if _iou(boxes[i], boxes[j]) > iou_thr:
                    cls = boxes[i][0]
                    merged = (cls,
                              min(boxes[i][1], boxes[j][1]),
                              min(boxes[i][2], boxes[j][2]),
                              max(boxes[i][3], boxes[j][3]),
                              max(boxes[i][4], boxes[j][4]))
                    boxes = [b for k, b in enumerate(boxes) if k not in (i, j)]
                    boxes.append(merged)
                    log["merged_pairs"] += 1
                    changed = True
                    break
            if changed: break
    return boxes, log


def postprocess_all(iou_thr=0.5, contain_thr=0.7) -> dict:
    """모든 source/split 라벨에 NMS+containment 적용 + overlay PNG 재생성."""
    total_files = changed_files = 0
    total_before = total_after = 0
    total_contain = total_merge = 0
    n_ovl = 0
    for (src, split), (img_dir, lbl_dir, ovl_dir) in SOURCES.items():
        if not lbl_dir.exists(): continue
        for p in lbl_dir.glob("*.txt"):
            total_files += 1
            raw = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
            parsed = []
            for l in raw:
                parts = l.split()
                if len(parts) != 5: continue
                try:
                    parsed.append((int(parts[0]), *(float(x) for x in parts[1:])))
                except ValueError:
                    continue
            if not parsed: continue
            xyxy = [_to_xyxy(b) for b in parsed]
            cleaned, log = _cleanup(xyxy, iou_thr, contain_thr)
            total_before += len(parsed)
            total_after += len(cleaned)
            if log["contain_dropped"] or log["merged_pairs"]:
                changed_files += 1
                total_contain += log["contain_dropped"]
                total_merge += log["merged_pairs"]
                new_lines = [_to_yolo(*b) for b in cleaned]
                p.write_text("\n".join(new_lines) + ("\n" if new_lines else ""), encoding="utf-8")
                # overlay 도 같이 갱신 (외부 일관성)
                name = p.stem
                if regenerate_overlay(img_dir / f"{name}.png", p, ovl_dir / f"{name}.png"):
                    n_ovl += 1
    return {
        "ok": True,
        "files_total": total_files,
        "files_changed": changed_files,
        "bbox_before": total_before,
        "bbox_after": total_after,
        "contain_dropped": total_contain,
        "merged_pairs": total_merge,
        "overlays_regenerated": n_ovl,
    }


# ──────────────────────────────────────────────────────────
# Manifest 생성
# ──────────────────────────────────────────────────────────

def build_manifest(source: str, split: str) -> dict:
    """뷰어가 사용할 manifest. 박스는 canvas 가 라벨에서 직접 그리므로
    overlay PNG 는 더 이상 manifest 에 포함하지 않음 (raw 만)."""
    img_dir, lbl_dir, _ = SOURCES[(source, split)]
    if not img_dir.exists():
        return {"source": source, "split": split, "tile_size": TILE_SIZE,
                "n_tiles": 0, "tiles": [], "error": f"{img_dir} 없음"}
    tiles = []
    for img_path in sorted(img_dir.glob("*.png")):
        name = img_path.stem
        tiles.append({
            "name": name,
            "raw": f"/data/{split}/images/{source}/{name}.png",
            "existing_bboxes": read_yolo(lbl_dir / f"{name}.txt"),
        })
    return {"source": source, "split": split, "tile_size": TILE_SIZE,
            "n_tiles": len(tiles), "tiles": tiles}


def list_available():
    """data 에 실제로 존재하는 source/split 목록 + 타일 수."""
    out = []
    for (src, split), (img_dir, _, _) in SOURCES.items():
        n = len(list(img_dir.glob("*.png"))) if img_dir.exists() else 0
        out.append({"source": src, "split": split, "n_tiles": n,
                     "exists": img_dir.exists()})
    return out


# ──────────────────────────────────────────────────────────
# HTTP handler
# ──────────────────────────────────────────────────────────

HOME_HTML = r"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="UTF-8"><title>QC Home</title>
<style>
body { font-family: sans-serif; background:#1a1a1a; color:#eee; padding:40px; }
h1 { font-size:22px; margin-bottom:24px; }
table { border-collapse: collapse; }
th, td { padding: 10px 16px; border-bottom: 1px solid #333; text-align:left; }
th { color:#888; font-weight: normal; font-size: 12px; text-transform: uppercase; }
a { color: #2196f3; text-decoration: none; }
a:hover { text-decoration: underline; }
.empty { color: #555; }
.pp { margin-top: 24px; padding: 14px 18px; background: #2a2a2a; border-radius: 6px; max-width: 600px; }
.pp button { padding: 10px 16px; background: #673ab7; color: white; border: none; border-radius: 4px; cursor: pointer; font-size: 14px; }
.pp .out { margin-top: 12px; font-family: monospace; font-size: 12px; color: #aaa; white-space: pre-wrap; }
</style></head><body>
<h1>YOLO 라벨 QC</h1>
<table id="t"><thead><tr><th>source</th><th>split</th><th>tiles</th><th></th></tr></thead><tbody></tbody></table>
<div class="pp">
  <div style="margin-bottom:8px">전체 후처리 (모든 source 일괄)</div>
  <button onclick="runPostprocess()">Cleanup (NMS + Containment) ▶</button>
  <div class="out" id="pp-out"></div>
</div>
<script>
fetch('/api/list').then(r => r.json()).then(rows => {
  const tb = document.querySelector('#t tbody');
  for (const r of rows) {
    const tr = document.createElement('tr');
    const link = r.n_tiles > 0
      ? `<a href="/qc/${r.source}/${r.split}/">열기 →</a>`
      : '<span class="empty">없음</span>';
    tr.innerHTML = `<td>${r.source}</td><td>${r.split}</td><td>${r.n_tiles}</td><td>${link}</td>`;
    tb.appendChild(tr);
  }
});
async function runPostprocess() {
  const out = document.getElementById('pp-out');
  out.textContent = '실행 중...';
  const res = await fetch('/api/postprocess', {method:'POST'});
  const j = await res.json();
  out.textContent = JSON.stringify(j, null, 2);
}
</script></body></html>"""


VIEWER_HTML = r"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="UTF-8"><title>Tile QC</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #1a1a1a; color: #eee; overflow: hidden; }
.container { display: flex; height: 100vh; }
.left { flex: 1; display: flex; align-items: center; justify-content: center; background: #0d0d0d; padding: 20px; position: relative; }
.image-wrap { position: relative; max-width: 100%; max-height: 100%; }
.image-wrap img { display: block; max-width: 100%; max-height: calc(100vh - 40px); user-select: none; -webkit-user-drag: none; pointer-events: none; }
.image-wrap canvas { position: absolute; top: 0; left: 0; width: 100%; height: 100%; pointer-events: auto; cursor: crosshair; }
.right { width: 320px; padding: 24px 20px; display: flex; flex-direction: column; gap: 14px; background: #252525; overflow-y: auto; }
.progress { font-size: 14px; color: #aaa; line-height: 1.6; }
.progress b { color: #fff; font-size: 18px; }
.fname { font-size: 12px; color: #888; font-family: monospace; word-break: break-all; }
.stats { font-size: 13px; color: #aaa; padding: 10px; background: #1a1a1a; border-radius: 6px; line-height: 1.7; }
.stats .alive { color: #4caf50; }
.stats .dead { color: #f44336; }
.stats .annot { color: #2196f3; }
.stats .del { color: #e53935; }
.actions { display: flex; flex-direction: column; gap: 6px; }
button { padding: 12px; font-size: 14px; font-weight: 600; border: none; border-radius: 6px; cursor: pointer; transition: 0.15s; }
button:hover { transform: translateY(-1px); }
.btn-alive { background: #4caf50; color: white; font-size: 16px; padding: 14px; }
.btn-dead  { background: #f44336; color: white; font-size: 16px; padding: 14px; }
.btn-skip  { background: #555; color: white; font-size: 12px; padding: 8px; }
.btn-toggle { background: #444; color: #ddd; font-size: 12px; padding: 8px; }
.btn-ann-del { background: #ff9800; color: white; font-size: 12px; padding: 8px; }
.btn-apply { background: #673ab7; color: white; padding: 14px; font-size: 14px; }
.btn-back { background: #333; color: #aaa; font-size: 11px; padding: 6px; }
.kbd { display: inline-block; background: #3a3a3a; padding: 1px 6px; border-radius: 3px; font-family: monospace; font-size: 11px; margin-left: 4px; }
.section { border-top: 1px solid #333; padding-top: 10px; }
.section-title { font-size: 11px; color: #888; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; }
.mode-badge { position: absolute; top: 10px; left: 10px; background: rgba(0,0,0,0.8); padding: 4px 10px; border-radius: 4px; font-size: 12px; color: #fff; z-index: 10; }
.hint { position: absolute; bottom: 10px; left: 10px; background: rgba(33,150,243,0.9); padding: 4px 10px; border-radius: 4px; font-size: 11px; color: #fff; z-index: 10; }
.done { text-align: center; padding: 40px; font-size: 20px; color: #4caf50; }
.help { font-size: 11px; color: #777; line-height: 1.5; }
.toast { position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%); background: #4caf50; color: white; padding: 10px 20px; border-radius: 6px; font-size: 13px; z-index: 100; opacity: 0; transition: 0.3s; pointer-events:none; }
.toast.show { opacity: 1; }
.toast.err { background: #f44336; }
.stats .clickable { cursor: pointer; text-decoration: underline; text-decoration-style: dotted; text-decoration-color: #555; }
.stats .clickable:hover { text-decoration-style: solid; text-decoration-color: currentColor; }
.modal-bg { position: fixed; inset: 0; background: rgba(0,0,0,0.7); display: none; align-items: center; justify-content: center; z-index: 200; }
.modal-bg.show { display: flex; }
.modal { background: #2a2a2a; border-radius: 8px; padding: 20px; max-width: 500px; max-height: 70vh; min-width: 320px; display: flex; flex-direction: column; gap: 10px; }
.modal h3 { font-size: 15px; color: #eee; margin-bottom: 4px; }
.modal .list { overflow-y: auto; max-height: 50vh; border: 1px solid #444; border-radius: 4px; }
.modal .list-item { padding: 8px 12px; border-bottom: 1px solid #333; display: flex; justify-content: space-between; align-items: center; font-family: monospace; font-size: 12px; }
.modal .list-item:hover { background: #333; }
.modal .list-item button { padding: 4px 10px; font-size: 11px; background: #2196f3; color: white; border: none; border-radius: 3px; cursor: pointer; }
.modal .list-item .revive { background: #4caf50; }
.modal .close { padding: 8px 14px; background: #444; color: #ddd; border: none; border-radius: 4px; cursor: pointer; align-self: flex-end; }
</style></head><body>
<div class="container">
  <div class="left">
    <div class="mode-badge" id="mode-badge">BOXES</div>
    <div class="hint">drag = 추가(파랑) / click = 기존(빨강) 삭제 토글</div>
    <div class="image-wrap" id="image-wrap"><img id="img" src=""><canvas id="ann-canvas"></canvas></div>
  </div>
  <div class="right">
    <div class="progress">
      <div><b><span id="pos">0</span> / <span id="total">0</span></b> · <span id="src">-</span>/<span id="split">-</span></div>
      <div class="fname" id="fname">—</div>
    </div>
    <div class="stats">
      <div><span class="alive">● 살리기</span>: <span class="clickable" onclick="showList('alive')" id="n-alive">0</span></div>
      <div><span class="dead">● 죽이기</span>: <span class="clickable" onclick="showList('dead')" id="n-dead">0</span></div>
      <div>미판정: <span id="n-pending">0</span></div>
      <div><span class="annot">◻ 추가</span>: <span id="n-ann">0</span> (이 타일: <span id="n-ann-cur">0</span>)</div>
      <div><span class="del">✕ 삭제마킹</span>: <span id="n-del">0</span> (이 타일: <span id="n-del-cur">0</span>)</div>
    </div>
    <div class="actions">
      <button class="btn-alive" onclick="mark('alive')">살리기</button>
      <button class="btn-dead" onclick="mark('dead')">죽이기</button>
      <div style="display:flex; gap:6px;">
        <button class="btn-skip" style="flex:1" onclick="prev()">◁ 이전 <span class="kbd">←</span></button>
        <button class="btn-skip" style="flex:1" onclick="skip()">다음 ▷ <span class="kbd">→</span></button>
      </div>
      <button class="btn-toggle" onclick="toggleMode()">박스 보이기/숨기기 <span class="kbd">Space</span></button>
    </div>
    <div class="section">
      <div class="section-title">Edit</div>
      <div class="actions">
        <button class="btn-ann-del" onclick="undoLast()">마지막 추가 취소 <span class="kbd">Z</span></button>
        <button class="btn-ann-del" onclick="clearTile()">이 타일 추가 전체 삭제</button>
        <button class="btn-ann-del" onclick="clearTileDeletions()">이 타일 삭제마킹 해제</button>
      </div>
    </div>
    <div class="actions">
      <button class="btn-apply" onclick="saveAndApply()">💾 Save &amp; Apply <span class="kbd">Enter</span></button>
      <button class="btn-back" onclick="location='/'">◁ 홈</button>
      <button class="btn-back" onclick="resetAll()" style="color:#ff8888">⚠ 전체 초기화 (이 source/split 의 클라이언트 상태)</button>
    </div>
    <div class="help"><b>키:</b> ←이전 →다음 Space박스토글 Z추가취소 Enter저장 (살리기/죽이기는 버튼 클릭)</div>
  </div>
</div>
<div id="toast" class="toast"></div>
<div id="modal-bg" class="modal-bg" onclick="if(event.target===this) closeList()">
  <div class="modal">
    <h3 id="modal-title">목록</h3>
    <div class="list" id="modal-list"></div>
    <button class="close" onclick="closeList()">닫기</button>
  </div>
</div>
<script>
const STORAGE_KEY = 'tile_qc_v3_' + location.pathname;
const DRAG_MIN_PX = 5;
let MANIFEST = null, idx = 0;
let showBoxes = true;     // Space 로 토글. canvas 박스 보이기/숨기기
let decisions = {}, annotations = {}, deletions = {}, dragStart = null;

const img = document.getElementById('img');
const canvas = document.getElementById('ann-canvas');
const ctx = canvas.getContext('2d');

async function load() {
  const res = await fetch('manifest.json');
  MANIFEST = await res.json();
  document.getElementById('src').textContent = MANIFEST.source;
  document.getElementById('split').textContent = MANIFEST.split;
  let savedIdx = null;
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved) try {
    const s = JSON.parse(saved);
    decisions = s.decisions || {};
    annotations = s.annotations || {};
    deletions = s.deletions || {};
    if (typeof s.idx === 'number') savedIdx = s.idx;
  } catch(e) {}
  if (savedIdx !== null && savedIdx >= 0 && savedIdx < MANIFEST.tiles.length) {
    // F5 / 재진입: 마지막 본 타일 그대로 유지
    idx = savedIdx;
  } else {
    // 최초 진입 (저장 없음): 첫 미판정 타일로 점프
    const fp = MANIFEST.tiles.findIndex(t => !decisions[t.name]);
    idx = fp >= 0 ? fp : 0;
  }
  render();
}

function save() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify({decisions, annotations, deletions, idx}));
}

function current() { return MANIFEST.tiles[idx]; }

function render() {
  if (idx >= MANIFEST.tiles.length) { done(); return; }
  const t = current();
  // 항상 raw 이미지 — 박스는 canvas 가 라벨에서 그림 (single source of truth)
  img.src = t.raw + '?t=' + Date.now();   // 캐시 무시
  document.getElementById('fname').textContent = t.name;
  document.getElementById('pos').textContent = idx + 1;
  document.getElementById('total').textContent = MANIFEST.tiles.length;
  document.getElementById('mode-badge').textContent = showBoxes ? 'BOXES' : 'RAW';
  updateStats();
  img.onload = () => renderCanvas();
}

function updateStats() {
  let a=0, d=0;
  for (const t of MANIFEST.tiles) {
    if (decisions[t.name]==='alive') a++;
    else if (decisions[t.name]==='dead') d++;
  }
  document.getElementById('n-alive').textContent = a;
  document.getElementById('n-dead').textContent = d;
  document.getElementById('n-pending').textContent = MANIFEST.tiles.length - a - d;
  let tA=0; for (const k in annotations) tA += annotations[k].length;
  document.getElementById('n-ann').textContent = tA;
  document.getElementById('n-ann-cur').textContent = (current() && annotations[current().name] ? annotations[current().name].length : 0);
  let tD=0; for (const k in deletions) tD += deletions[k].length;
  document.getElementById('n-del').textContent = tD;
  document.getElementById('n-del-cur').textContent = (current() && deletions[current().name] ? deletions[current().name].length : 0);
}

function renderCanvas() {
  canvas.width = img.naturalWidth || MANIFEST.tile_size;
  canvas.height = img.naturalHeight || MANIFEST.tile_size;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const t = current();
  if (!t) { updateStats(); return; }
  // 박스 숨김 모드: 캔버스 비워둠. 사용자가 raw 이미지 그대로 보고 싶을 때.
  if (!showBoxes) { updateStats(); return; }
  const existing = t.existing_bboxes || [];
  const delSet = new Set(deletions[t.name] || []);
  ctx.lineWidth = 3; ctx.font = '14px monospace';
  for (let i = 0; i < existing.length; i++) {
    const bb = existing[i];
    const isDel = delSet.has(i);
    if (isDel) {
      ctx.strokeStyle = '#888'; ctx.setLineDash([6,4]);
      ctx.strokeRect(bb.x1, bb.y1, bb.x2-bb.x1, bb.y2-bb.y1);
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(bb.x1, bb.y1); ctx.lineTo(bb.x2, bb.y2);
      ctx.moveTo(bb.x2, bb.y1); ctx.lineTo(bb.x1, bb.y2);
      ctx.stroke();
    } else {
      ctx.strokeStyle = '#e53935';
      ctx.strokeRect(bb.x1, bb.y1, bb.x2-bb.x1, bb.y2-bb.y1);
    }
    const lbl = `#${i}`; const tw = ctx.measureText(lbl).width + 6;
    ctx.fillStyle = isDel ? 'rgba(120,120,120,0.85)' : 'rgba(229,57,53,0.85)';
    ctx.fillRect(bb.x1, Math.max(0, bb.y1-18), tw, 18);
    ctx.fillStyle = '#fff';
    ctx.fillText(lbl, bb.x1+3, Math.max(13, bb.y1-4));
  }
  const annots = annotations[t.name] || [];
  ctx.strokeStyle = '#2196f3'; ctx.lineWidth = 4;
  for (const bb of annots) ctx.strokeRect(bb.x1, bb.y1, bb.x2-bb.x1, bb.y2-bb.y1);
  updateStats();
}

function pageToNatural(e) {
  const r = canvas.getBoundingClientRect();
  return { x: (e.clientX - r.left) * canvas.width / r.width,
           y: (e.clientY - r.top) * canvas.height / r.height };
}

function bboxAtPoint(x, y) {
  const t = current();
  if (!t || !t.existing_bboxes) return -1;
  let best = -1, bestA = Infinity;
  for (let i = 0; i < t.existing_bboxes.length; i++) {
    const bb = t.existing_bboxes[i];
    if (x >= bb.x1 && x <= bb.x2 && y >= bb.y1 && y <= bb.y2) {
      const a = (bb.x2-bb.x1)*(bb.y2-bb.y1);
      if (a < bestA) { bestA = a; best = i; }
    }
  }
  return best;
}

function toggleDeletion(name, i) {
  if (!deletions[name]) deletions[name] = [];
  const arr = deletions[name];
  const p = arr.indexOf(i);
  if (p >= 0) arr.splice(p, 1); else arr.push(i);
  if (!arr.length) delete deletions[name];
  save(); renderCanvas();
}

canvas.addEventListener('mousedown', e => { e.preventDefault(); dragStart = pageToNatural(e); });
canvas.addEventListener('mousemove', e => {
  if (!dragStart) return;
  const n = pageToNatural(e);
  renderCanvas();
  ctx.strokeStyle = '#64b5f6'; ctx.lineWidth = 3; ctx.setLineDash([8,6]);
  ctx.strokeRect(dragStart.x, dragStart.y, n.x-dragStart.x, n.y-dragStart.y);
  ctx.setLineDash([]);
});
canvas.addEventListener('mouseup', e => {
  if (!dragStart) return;
  const n = pageToNatural(e);
  const dx = Math.abs(n.x-dragStart.x), dy = Math.abs(n.y-dragStart.y);
  const name = current().name;
  if (dx < DRAG_MIN_PX && dy < DRAG_MIN_PX) {
    const hit = bboxAtPoint(n.x, n.y);
    if (hit >= 0) { toggleDeletion(name, hit); flash('TOGGLE'); }
    dragStart = null; return;
  }
  if (!annotations[name]) annotations[name] = [];
  const bb = {
    x1: Math.round(Math.max(0, Math.min(dragStart.x, n.x))),
    y1: Math.round(Math.max(0, Math.min(dragStart.y, n.y))),
    x2: Math.round(Math.min(canvas.width, Math.max(dragStart.x, n.x))),
    y2: Math.round(Math.min(canvas.height, Math.max(dragStart.y, n.y))),
  };
  if (bb.x2-bb.x1 >= 5 && bb.y2-bb.y1 >= 5) {
    annotations[name].push(bb); save(); flash();
  }
  dragStart = null; renderCanvas();
});
canvas.addEventListener('mouseleave', () => { if (dragStart) { dragStart = null; renderCanvas(); } });

function flash(label) {
  const b = document.getElementById('mode-badge');
  const o = b.textContent; b.textContent = '✓ ' + (label || 'SAVED'); b.style.background = '#4caf50';
  setTimeout(() => { b.textContent = o; b.style.background = ''; }, 400);
}

function toast(msg, isErr) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.className = 'toast show' + (isErr ? ' err' : '');
  setTimeout(() => t.className = 'toast', 2500);
}

function mark(d) { if (idx >= MANIFEST.tiles.length) return; decisions[current().name] = d; save(); next(); }
function skip() { idx = Math.min(idx+1, MANIFEST.tiles.length); save(); render(); }
function prev() { idx = Math.max(0, idx-1); save(); render(); }
function next() { idx++; while (idx < MANIFEST.tiles.length && decisions[MANIFEST.tiles[idx].name]) idx++; save(); render(); }
function toggleMode() { showBoxes = !showBoxes; render(); }
function undoLast() {
  const n = current().name;
  if (annotations[n] && annotations[n].length) {
    annotations[n].pop();
    if (!annotations[n].length) delete annotations[n];
    save(); renderCanvas();
  }
}
function clearTile() {
  const n = current().name;
  if (!annotations[n]) return;
  if (!confirm(`이 타일(${n})의 추가 ${annotations[n].length}개 전부 삭제?`)) return;
  delete annotations[n]; save(); renderCanvas();
}
function clearTileDeletions() {
  const n = current().name;
  if (!deletions[n]) return;
  delete deletions[n]; save(); renderCanvas();
}

function resetAll() {
  let aliveN = 0, deadN = 0, annN = 0, delN = 0;
  for (const k in decisions) {
    if (decisions[k] === 'alive') aliveN++;
    else if (decisions[k] === 'dead') deadN++;
  }
  for (const k in annotations) annN += annotations[k].length;
  for (const k in deletions) delN += deletions[k].length;
  if (!confirm(`이 source/split 의 클라이언트 상태 전부 삭제?\n\n` +
               `살리기 ${aliveN} / 죽이기 ${deadN}\n추가 ${annN} / 삭제마킹 ${delN}\n\n` +
               `※ 이미 Apply 한 변경(라벨 파일에 반영된 것)은 영향 없음.`)) return;
  decisions = {}; annotations = {}; deletions = {};
  save();
  idx = 0;
  render();
  toast('초기화 완료');
}

async function saveAndApply() {
  const dead = Object.entries(decisions).filter(([,v]) => v==='dead').map(([k,]) => k);
  const payload = {
    source: MANIFEST.source, split: MANIFEST.split,
    kill_list: dead, annotations, deletions,
  };
  toast('적용 중...');
  try {
    const res = await fetch('/api/apply', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    const j = await res.json();
    if (!j.ok) { toast('실패: ' + (j.error || '?'), true); return; }
    toast(`✓ kill ${j.killed} / del ${j.deletions_bboxes} / ann ${j.annotations_bboxes} · overlay ${j.overlays_regenerated || 0} 갱신`);
    // 적용 후 클라이언트 state 초기화 — 적용된 변경은 이미 디스크 라벨에 반영됨,
    // 클라이언트의 annotations/deletions 인덱스는 stale 이라 잔상 일으킴.
    annotations = {};
    deletions = {};
    // decisions 도 kill 된 타일 명단 제거 (해당 파일은 이미 사라짐)
    for (const name of dead) delete decisions[name];
    save();
    setTimeout(() => location.reload(), 1500);
  } catch (e) { toast('네트워크 오류: ' + e, true); }
}

function done() {
  document.querySelector('.left').innerHTML = '<div class="done">✓ 판정 완료<br><br><button class="btn-apply" onclick="saveAndApply()">Save & Apply</button></div>';
}

function showList(kind) {
  // kind: 'alive' | 'dead'
  const want = kind === 'alive' ? 'alive' : 'dead';
  const names = MANIFEST.tiles
    .filter(t => decisions[t.name] === want)
    .map(t => t.name);
  const title = kind === 'alive' ? `살리기 (${names.length})` : `죽이기 (${names.length})`;
  document.getElementById('modal-title').textContent = title;
  const list = document.getElementById('modal-list');
  list.innerHTML = '';
  if (!names.length) {
    list.innerHTML = '<div class="list-item" style="color:#888">없음</div>';
  } else {
    for (const name of names) {
      const div = document.createElement('div');
      div.className = 'list-item';
      const reviveBtn = kind === 'dead'
        ? `<button class="revive" onclick="revive('${name}')">살리기로 복구</button>`
        : '';
      div.innerHTML = `<span style="cursor:pointer" onclick="jumpTo('${name}')" title="이 타일로 이동">${name}</span>` +
                      `<span style="display:flex; gap:6px;"><button onclick="jumpTo('${name}')">이동</button>${reviveBtn}</span>`;
      list.appendChild(div);
    }
  }
  document.getElementById('modal-bg').classList.add('show');
}

function closeList() {
  document.getElementById('modal-bg').classList.remove('show');
}

function jumpTo(name) {
  const i = MANIFEST.tiles.findIndex(t => t.name === name);
  if (i < 0) return;
  idx = i;
  save();
  closeList();
  render();
}

function revive(name) {
  delete decisions[name];
  save();
  // 모달 갱신 + stats
  showList('dead');
  updateStats();
}

document.addEventListener('keydown', e => {
  if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
  if (e.key === 'Escape') { closeList(); return; }
  // 모달 열려있으면 다른 단축키 무시
  if (document.getElementById('modal-bg').classList.contains('show')) return;
  if (e.key === 'ArrowRight') skip();         // 다음
  else if (e.key === 'ArrowLeft') prev();     // 이전
  else if (e.key === ' ') { e.preventDefault(); toggleMode(); }
  else if (e.key === 'z' || e.key === 'Z') undoLast();
  else if (e.key === 'Enter') saveAndApply();
  // 살리기/죽이기는 단축키 제거 — 버튼으로만
});

load();
</script></body></html>"""


class QCHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # 짧게만 — 정적파일 요청 noise 줄이기
        msg = fmt % args
        if "/data/" not in msg:
            sys.stderr.write(f"[qc] {msg}\n")

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, body: str, content_type="text/html; charset=utf-8", status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path: Path):
        if not path.exists() or not path.is_file():
            self.send_error(404, f"not found: {path}")
            return
        ext = path.suffix.lower()
        ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".html": "text/html; charset=utf-8", ".json": "application/json"}.get(ext, "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(path.stat().st_size))
        # apply 후 갱신된 overlay 가 즉시 보이도록 캐시 비활성
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.end_headers()
        with path.open("rb") as f:
            while True:
                buf = f.read(64 * 1024)
                if not buf: break
                self.wfile.write(buf)

    def do_GET(self):
        u = urlparse(self.path)
        p = unquote(u.path)
        if p == "/" or p == "":
            return self._send_text(HOME_HTML)
        if p == "/api/list":
            return self._send_json(list_available())
        m = re.match(r"^/qc/([^/]+)/([^/]+)/?$", p)
        if m:
            return self._send_text(VIEWER_HTML)
        m = re.match(r"^/qc/([^/]+)/([^/]+)/manifest\.json$", p)
        if m:
            src, split = m.group(1), m.group(2)
            if (src, split) not in SOURCES:
                return self._send_json({"error": "unknown source/split"}, 404)
            return self._send_json(build_manifest(src, split))
        if p.startswith("/data/"):
            rel = p[len("/data/"):]
            return self._send_file(DATA_DIR / rel)
        self.send_error(404, p)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n) if n else b""
        try:
            payload = json.loads(body) if body else {}
        except Exception as e:
            return self._send_json({"ok": False, "error": f"bad json: {e}"}, 400)
        if u.path == "/api/apply":
            return self._send_json(apply_qc(payload))
        if u.path == "/api/postprocess":
            iou = float(payload.get("iou", 0.5))
            cont = float(payload.get("containment", 0.7))
            return self._send_json(postprocess_all(iou, cont))
        self.send_error(404, u.path)


# ──────────────────────────────────────────────────────────
# main
# ──────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true",
                    help="브라우저 자동 오픈 안 함")
    args = ap.parse_args()

    print(f"[qc] DATA_DIR = {DATA_DIR}")
    print(f"[qc] available source/split:")
    for r in list_available():
        mark = "✓" if r["exists"] else "✗"
        print(f"   {mark} {r['source']:<12} {r['split']:<6}  {r['n_tiles']:>5} tiles")

    server = ThreadingHTTPServer((args.host, args.port), QCHandler)
    url = f"http://{args.host}:{args.port}/"
    print(f"\n[qc] serving on {url}  (Ctrl-C 로 종료)")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[qc] bye")
        server.shutdown()


if __name__ == "__main__":
    main()
