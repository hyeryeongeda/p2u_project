"""분류 QC 서버 — 각 판정 즉시 디스크 파일에 저장.

기존 index.html 은 localStorage 에만 저장됐는데,
이 서버를 띄우면 매 판정마다 ./<dxf>_qc.json 에 즉시 반영됨.

실행:
    python qc.py
    python qc.py --port 9000

데이터 흐름:
    GET  /                       → index.html
    GET  /<dxf>_classified.json  → 모델 예측 (입력, 변경 X)
    GET  /<dxf>_full.png         → 풀 도면
    GET  /<dxf>_qc.json          → 현재 QC 상태 (없으면 빈 dict)
    POST /api/judge              → {dxf, box_id, decision} → <dxf>_qc.json 갱신
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

QC_DIR = Path(__file__).resolve().parent
CROPS_DIR = QC_DIR.parent / "crops"   # symbol_classify/crops/
CLASSES = ["VALVE", "INSTRUMENT", "FITTING", "EQUIPMENT", "ALARM", "TANK", "OTHER"]


def qc_path(dxf: str) -> Path:
    return QC_DIR / f"{dxf}_qc.json"


def load_qc(dxf: str) -> dict:
    p = qc_path(dxf)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_judgment(dxf: str, box_id: str, decision):
    """box_id (str) → decision (str: 'correct'|'skip'|class_name) 또는 None 으로 삭제."""
    p = qc_path(dxf)
    state = load_qc(dxf)
    if decision is None:
        state.pop(str(box_id), None)
    else:
        state[str(box_id)] = decision
    p.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    return state


def export_crops(include_unjudged: str = "predicted",
                 split_ratio: float = 0.0) -> dict:
    """모든 dxf 의 QC 결과 → ImageFolder 형식 crop 생성.

    include_unjudged:
        "predicted" — 미판정 bbox 도 모델 예측 그대로 사용 (기본)
        "skip"      — 미판정 bbox 제외
    split_ratio:
        0.0 — 전부 train/. 별도 val 분리 안 함.
        0.x — train/val 분리 비율 (예: 0.2 면 20% val)

    crops/{train,val}/<CLASS>/<dxf>_<box_id>.png
    """
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow 미설치"}
    import random as _r

    rng = _r.Random(42)
    full_pngs = {dxf: QC_DIR / f"{dxf}_full.png" for dxf in ("dxf1", "dxf2", "dxf3")}
    images = {}
    for dxf, p in full_pngs.items():
        if p.exists():
            images[dxf] = Image.open(p).convert("RGB")

    # crops 디렉토리 초기화
    if CROPS_DIR.exists():
        for sub in CROPS_DIR.glob("**/*"):
            if sub.is_file():
                sub.unlink()
    n_train = n_val = n_skip = 0
    by_class = {c: 0 for c in CLASSES}

    for dxf in ("dxf1", "dxf2", "dxf3"):
        cf = QC_DIR / f"{dxf}_classified.json"
        if not cf.exists() or dxf not in images:
            continue
        records = json.loads(cf.read_text(encoding="utf-8")).get("records", [])
        qc = load_qc(dxf)
        img = images[dxf]
        for rec in records:
            box_id = str(rec["box_id"])
            judgment = qc.get(box_id)
            # 클래스 결정
            if judgment is None:
                if include_unjudged == "skip":
                    n_skip += 1
                    continue
                cls = rec["class_name"]
            elif judgment == "skip":
                n_skip += 1
                continue
            elif judgment == "correct":
                cls = rec["class_name"]
            else:
                cls = judgment    # 사람이 고른 클래스
            if cls not in CLASSES:
                n_skip += 1
                continue

            # crop
            x1, y1, x2, y2 = rec["bbox_px"]
            crop = img.crop((int(x1), int(y1), int(x2), int(y2)))
            split = "val" if split_ratio > 0 and rng.random() < split_ratio else "train"
            out = CROPS_DIR / split / cls
            out.mkdir(parents=True, exist_ok=True)
            crop.save(out / f"{dxf}_{box_id}.png")
            by_class[cls] += 1
            if split == "train":
                n_train += 1
            else:
                n_val += 1

    return {
        "ok": True,
        "crops_dir": str(CROPS_DIR.relative_to(QC_DIR.parent.parent)
                         if CROPS_DIR.is_relative_to(QC_DIR.parent.parent)
                         else CROPS_DIR),
        "n_train": n_train,
        "n_val": n_val,
        "n_skip": n_skip,
        "by_class": by_class,
        "include_unjudged": include_unjudged,
        "split_ratio": split_ratio,
    }


class QCHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        msg = fmt % args
        if "/api/" in msg or "qc.json" in msg:
            sys.stderr.write(f"[qc] {msg}\n")

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache, no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path):
        if not path.exists() or not path.is_file():
            self.send_error(404, f"not found: {path.name}")
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".png": "image/png",
        }.get(path.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(path.stat().st_size))
        self.send_header("Cache-Control", "no-cache, no-store")
        self.end_headers()
        with path.open("rb") as f:
            while True:
                buf = f.read(64 * 1024)
                if not buf:
                    break
                self.wfile.write(buf)

    def do_GET(self):
        u = urlparse(self.path)
        p = unquote(u.path)
        if p == "/" or p == "":
            return self._send_file(QC_DIR / "index.html")
        if p == "/api/list":
            # dxf 별 record 수 + qc 진행도
            out = []
            for dxf in ("dxf1", "dxf2", "dxf3"):
                cf = QC_DIR / f"{dxf}_classified.json"
                if not cf.exists():
                    continue
                try:
                    d = json.loads(cf.read_text(encoding="utf-8"))
                    n = len(d.get("records", []))
                except Exception:
                    n = 0
                qc = load_qc(dxf)
                out.append({"dxf": dxf, "n_records": n, "n_judged": len(qc)})
            return self._send_json(out)
        if p.startswith("/api/qc/"):
            dxf = p[len("/api/qc/"):].rstrip("/")
            return self._send_json(load_qc(dxf))
        # static files
        rel = p.lstrip("/")
        return self._send_file(QC_DIR / rel)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n) if n else b""
        try:
            payload = json.loads(body) if body else {}
        except Exception as e:
            return self._send_json({"ok": False, "error": f"bad json: {e}"}, 400)

        if u.path == "/api/judge":
            dxf = payload.get("dxf")
            box_id = payload.get("box_id")
            decision = payload.get("decision")  # None 이면 삭제
            if not dxf or box_id is None:
                return self._send_json({"ok": False, "error": "dxf/box_id 필수"}, 400)
            new_state = save_judgment(dxf, box_id, decision)
            return self._send_json({"ok": True, "n_judged": len(new_state),
                                     "saved_to": str(qc_path(dxf).name)})

        self.send_error(404, u.path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    print(f"[qc] dir = {QC_DIR}")
    print(f"[qc] dxf 별 진행도:")
    for dxf in ("dxf1", "dxf2", "dxf3"):
        cf = QC_DIR / f"{dxf}_classified.json"
        if not cf.exists():
            continue
        try:
            d = json.loads(cf.read_text(encoding="utf-8"))
            n = len(d.get("records", []))
        except Exception:
            n = 0
        qc = load_qc(dxf)
        print(f"   {dxf}: {len(qc)}/{n} 판정 ({qc_path(dxf).name})")

    server = ThreadingHTTPServer((args.host, args.port), QCHandler)
    url = f"http://{args.host}:{args.port}/"
    print(f"\n[qc] serving on {url}  (Ctrl-C 로 종료)")
    print("[qc] 매 판정마다 ./<dxf>_qc.json 즉시 갱신")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[qc] bye")
        server.shutdown()


if __name__ == "__main__":
    main()
