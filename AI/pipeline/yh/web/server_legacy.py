"""FastAPI server that exposes the trained YOLOv8n M4 detector.

Endpoints
---------
GET  /                          — health check
GET  /api/classes               — 32 class names
GET  /api/samples               — list of preset images (dummy + val)
GET  /api/samples/{sample_id}   — binary image bytes for a preset
POST /api/predict               — upload image (multipart), run inference
POST /api/predict/sample/{id}   — run inference on a preset sample

GT / Evaluation:
GET  /api/gt/{sample_id}                        — ground-truth Label[] (val only)
POST /api/evaluate/sample/{sample_id}           — pred + GT + IoU match + metrics

M5 / M6:
POST /api/lines/sample/{sample_id}              — Hough line detection
POST /api/ocr/sample/{sample_id}                — EasyOCR text detection

Run locally:
    python web/server.py
or with uvicorn directly:
    uvicorn web.server:app --port 8000

The frontend dev server (Vite) runs on :5173 and proxies /api/* to :8000.
"""

from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from pid_pipeline.core.bounding_box import BoundingBox
from pid_pipeline.m4_symbol.yolo_detector import YoloDetector
from pid_pipeline.m5_lines.line_service import detect_lines
from pid_pipeline.m6_ocr.ocr_detector import EasyOcrDetector
from web.services.evaluation import evaluate_val_sample
from web.services.structure import build_structure, structure_to_xml

ROOT = Path(__file__).resolve().parent.parent

# Model variant table — switched at startup via the PID_MODEL env var.
# Each entry maps variant name -> (weights_path, data_yaml_path).
MODEL_VARIANTS: dict[str, tuple[Path, Path]] = {
    "digitize_pid": (
        ROOT / "training" / "runs" / "m4_symbol_yolov8n" / "weights" / "best.pt",
        ROOT / "data" / "interim" / "digitize_pid_tiles" / "data.yaml",
    ),
    "ssafy": (
        ROOT / "training" / "runs" / "m4_symbol_yolov8n_ssafy" / "weights" / "best.pt",
        ROOT / "data" / "interim" / "ssafy_tiles" / "data.yaml",
    ),
    # yolov8s variant — larger backbone, best val mAP50 so far (~0.665)
    "ssafy_s": (
        ROOT / "training" / "runs" / "m4_symbol_yolov8s_ssafy" / "weights" / "best.pt",
        ROOT / "data" / "interim" / "ssafy_tiles" / "data.yaml",
    ),
    # yolov8l variant on digitize_pid dataset — mAP ~0.99 (2026-04-22 H200 run)
    "digitize_pid_l": (
        ROOT / "training" / "runs" / "m4_symbol_yolov8l" / "weights" / "best.pt",
        ROOT / "data" / "interim" / "digitize_pid_tiles" / "data.yaml",
    ),
    # yolov8l variant on SSAFY 9-class dataset (ACV/AV/ESH_*/GATE/MV — 2026-04-23
    # DDP run on GPU 0+1, mAP50 ~0.80, per-class P ~0.86 / R ~0.78)
    "ssafy_l": (
        ROOT / "training" / "runs" / "m4_symbol_yolov8l_ssafy" / "weights" / "best.pt",
        ROOT / "data" / "interim" / "ssafy_tiles" / "data.yaml",
    ),
    # v2 — 2026-04-23 warm-start fine-tune from ssafy_l best.pt with stronger
    # mosaic/mixup augmentation. Targets the 3 weak classes from v1:
    #   ESH_si_dcs(S)  mAP 0.64 -> 0.82  (+0.18)
    #   ESH_reducer    mAP 0.58 -> 0.68  (+0.10)
    #   MV(NC)         mAP 0.70 -> 0.76  (+0.07)
    # Overall mAP50 0.80 -> 0.861, precision 0.86 -> 0.95.
    "ssafy_l_v2": (
        ROOT / "training" / "runs" / "m4_symbol_yolov8l_ssafy_v2" / "weights" / "best.pt",
        ROOT / "data" / "interim" / "ssafy_tiles" / "data.yaml",
    ),
}


def resolve_model_paths(variant: str) -> tuple[Path, Path]:
    """Return (weights, data_yaml) for a known variant. Falls back to digitize_pid."""
    if variant not in MODEL_VARIANTS:
        print(
            f"[warn] unknown PID_MODEL={variant!r}; valid: {list(MODEL_VARIANTS)}. "
            "Falling back to 'digitize_pid'.",
        )
        variant = "digitize_pid"
    return MODEL_VARIANTS[variant]


MODEL_VARIANT = os.getenv("PID_MODEL", "digitize_pid")
WEIGHTS, DATA_YAML = resolve_model_paths(MODEL_VARIANT)
DUMMY_DIR = ROOT / "data" / "raw" / "dxf_samples"
VAL_DIR = ROOT / "data" / "raw" / "digitize_pid" / "images" / "val"
VAL_LABEL_DIR = ROOT / "data" / "raw" / "digitize_pid" / "labels" / "val"

# UI_ICON library (SSAFY-supplied, external). Overridable via env.
UI_ICON_DIR = Path(os.getenv(
    "SSAFY_UI_ICON_DIR",
    r"C:/Users/SSAFY/Desktop/Semes_Data/UI_ICON",
))
SSAFY_ICON_MAPPING_PATH = ROOT / "data" / "raw" / "ssafy" / "icon_mapping.yaml"

_detector: YoloDetector | None = None
_ocr: EasyOcrDetector | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Pre-load the YOLO model at startup to avoid first-request latency.

    The EasyOCR reader is loaded lazily on the first /api/ocr/* call to avoid
    the ~300MB model download blocking startup. Set PRELOAD_OCR=1 to eagerly
    warm it up here.
    """
    global _detector, _ocr
    print(f"[init] model variant: {MODEL_VARIANT}")
    # Project policy: all AI work runs on GPU. Warn loudly if CUDA missing
    # so the operator knows to investigate (the fallback would be far slower).
    try:
        import torch
        if not torch.cuda.is_available():
            print("[warn] CUDA not available. AI work will run on CPU (slow).")
            print("[warn] Install CUDA-enabled torch or check GPU drivers.")
        else:
            print(f"[init] CUDA device: {torch.cuda.get_device_name(0)} "
                  f"({torch.cuda.get_device_properties(0).total_memory // (1024**2)} MiB)")
    except ImportError:
        print("[warn] torch not installed — YOLO init will fail")
    if not WEIGHTS.exists():
        print(f"[warn] weights not found: {WEIGHTS}")
        print("[warn] server will start but /api/predict will 500")
    else:
        print(f"[init] loading model: {WEIGHTS.name}")
        t0 = time.perf_counter()
        _detector = YoloDetector.from_data_yaml(
            weights_path=WEIGHTS,
            data_yaml=DATA_YAML,
            device="0",              # run with CUDA_VISIBLE_DEVICES=1 (team GPU)
            conf_threshold=0.25,
        )
        _ = _detector._ensure_model()  # force real load
        print(f"[init] model loaded in {time.perf_counter() - t0:.1f}s")

    # EasyOCR: create the object eagerly (cheap), but defer the heavy reader
    # init unless PRELOAD_OCR=1.
    _ocr = EasyOcrDetector(languages=("en",), gpu=True)
    if os.environ.get("PRELOAD_OCR") == "1":
        print("[init] pre-warming EasyOCR reader (PRELOAD_OCR=1)")
        t1 = time.perf_counter()
        _ocr._ensure_reader()
        print(f"[init] OCR reader loaded in {time.perf_counter() - t1:.1f}s")

    yield
    # no explicit shutdown cleanup


app = FastAPI(
    title="pid-pipeline M4 Symbol Detector API",
    description="YOLOv8n fine-tuned on Digitize-PID (500 images, 32 classes)",
    version="0.1.0",
    lifespan=lifespan,
)

# Permissive CORS for dev — tighten in prod
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _require_detector() -> YoloDetector:
    if _detector is None:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Model not loaded. Expected weights at {WEIGHTS}. "
                f"Train with scripts/train_m4_yolo.py first."
            ),
        )
    return _detector


def _require_ocr() -> EasyOcrDetector:
    if _ocr is None:
        raise HTTPException(status_code=503, detail="OCR not initialized")
    return _ocr


def _labels_to_bboxes(labels) -> list[BoundingBox]:
    """Project a list of Label → BoundingBox (drop extra fields)."""
    return [
        BoundingBox(topX=l.topX, topY=l.topY, bottomX=l.bottomX, bottomY=l.bottomY)
        for l in labels
    ]


def _resolve_sample_path(sample_id: str) -> Path:
    """Translate a sample id to an on-disk image path."""
    if sample_id.startswith("val_"):
        stem = sample_id[4:]
        return VAL_DIR / f"{stem}.jpg"
    return DUMMY_DIR / f"{sample_id}.png"


def _decode_image(raw: bytes) -> np.ndarray:
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(status_code=400, detail="Unsupported or corrupt image")
    return img


def _run_inference(img: np.ndarray, conf: float) -> dict:
    det = _require_detector()
    original_conf = det.config.conf_threshold
    det.config.conf_threshold = conf
    try:
        t0 = time.perf_counter()
        labels = det.detect_tiled(img)
        elapsed = time.perf_counter() - t0
    finally:
        det.config.conf_threshold = original_conf

    h, w = img.shape[:2]
    # Aggregate class counts
    counts: dict[str, int] = {}
    mean_score = 0.0
    for lb in labels:
        counts[lb.label] = counts.get(lb.label, 0) + 1
        mean_score += lb.score or 0.0
    if labels:
        mean_score /= len(labels)
    return {
        "width": w,
        "height": h,
        "detections": [lb.model_dump() for lb in labels],
        "count": len(labels),
        "class_counts": counts,
        "mean_confidence": round(mean_score, 3),
        "inference_ms": round(elapsed * 1000, 1),
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
def health():
    return {
        "status": "ok",
        "model_variant": MODEL_VARIANT,
        "model_loaded": _detector is not None,
        "weights": str(WEIGHTS),
        "data_yaml": str(DATA_YAML),
        "classes": len(_detector.config.class_names) if _detector else 0,
        "available_variants": list(MODEL_VARIANTS),
    }


# ---------------------------------------------------------------------------
# Live training dashboard — reads results.csv + log tail + nvidia-smi so a
# single HTML page can poll and visualise progress (mAP curves, class
# breakdown, GPU status, pipeline status). Path-gated to TRAINING_RUN_DIR
# so the endpoint can't leak arbitrary files.
# ---------------------------------------------------------------------------

TRAINING_RUNS_DIR = ROOT / "training" / "runs"


def _find_active_run() -> Path | None:
    """Pick the most recently-modified run dir that has results.csv."""
    if not TRAINING_RUNS_DIR.exists():
        return None
    candidates = [
        p for p in TRAINING_RUNS_DIR.iterdir()
        if p.is_dir() and (p / "results.csv").exists()
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda p: (p / "results.csv").stat().st_mtime)


@app.get("/api/training/status")
def training_status(run: str | None = None):
    """Return current training metrics + host GPU + log tail as a single
    JSON blob for dashboard polling. Set ``run`` to select a specific run
    name under ``training/runs/``; otherwise the most recently updated
    run is auto-selected.
    """
    import csv
    import subprocess

    if run:
        run_dir = TRAINING_RUNS_DIR / run
        if not run_dir.exists() or not run_dir.is_dir():
            raise HTTPException(status_code=404, detail=f"run not found: {run}")
    else:
        run_dir = _find_active_run()
        if run_dir is None:
            return {"run": None, "error": "no runs found"}

    results = run_dir / "results.csv"
    epochs: list[dict] = []
    target_epochs: int | None = None
    if results.exists():
        with results.open() as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    epochs.append({
                        "epoch": int(float(row["epoch"])),
                        "time_s": float(row.get("time", 0) or 0),
                        "box_loss": float(row.get("train/box_loss", "nan") or "nan"),
                        "cls_loss": float(row.get("train/cls_loss", "nan") or "nan"),
                        "dfl_loss": float(row.get("train/dfl_loss", "nan") or "nan"),
                        "precision": float(row.get("metrics/precision(B)", 0) or 0),
                        "recall": float(row.get("metrics/recall(B)", 0) or 0),
                        "mAP50": float(row.get("metrics/mAP50(B)", 0) or 0),
                        "mAP50_95": float(row.get("metrics/mAP50-95(B)", 0) or 0),
                    })
                except (KeyError, ValueError):
                    continue

    args_file = run_dir / "args.yaml"
    if args_file.exists():
        import yaml
        try:
            args = yaml.safe_load(args_file.read_text()) or {}
            target_epochs = int(args.get("epochs", 0)) or None
        except Exception:
            target_epochs = None

    # GPU snapshot
    gpus: list[dict] = []
    try:
        out = subprocess.check_output(
            ["nvidia-smi",
             "--query-gpu=index,name,memory.used,memory.total,utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            timeout=3,
        ).decode().strip()
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 6:
                gpus.append({
                    "index": int(parts[0]),
                    "name": parts[1],
                    "mem_used_mib": int(parts[2]),
                    "mem_total_mib": int(parts[3]),
                    "util_pct": int(parts[4]),
                    "temp_c": int(parts[5]),
                })
    except Exception as e:
        gpus = [{"error": str(e)}]

    # training process alive?
    try:
        ps = subprocess.check_output(
            ["pgrep", "-af", "train_m4_yolo"],
            timeout=2,
        ).decode().strip().splitlines()
        training_alive = bool(ps)
        n_proc = len(ps)
    except subprocess.CalledProcessError:
        training_alive = False
        n_proc = 0
    except Exception:
        training_alive = False
        n_proc = 0

    # Pick the most recent per-class eval lines from the log. Log file
    # naming isn't disciplined across the project (e.g. the v2 run writes
    # to ``ssafy_l_train_v2_ddp.log``), so we fall back progressively:
    # 1) any .log older-than or newer-than the CSV modification time
    # 2) all .log files in training/, sorted by modification time
    log_candidates: list[Path] = []
    for pattern in ("ssafy*.log", "*train*.log", "*.log"):
        matches = sorted(
            (ROOT / "training").glob(pattern),
            key=lambda p: p.stat().st_mtime, reverse=True,
        )
        for m in matches:
            if m not in log_candidates:
                log_candidates.append(m)
    log_tail: list[str] = []
    for logp in log_candidates[:1]:
        try:
            lines = logp.read_text(errors="replace").splitlines()
        except Exception:
            continue
        # Per-class lines look like: "            ACV        9        31    0.88 ..."
        # Keep the most-recent batch of consecutive per-class rows.
        per_cls: list[dict] = []
        # Scan from the end for a block of rows starting with one of the
        # known SSAFY 9 class names (or common digitize_pid names).
        known_starts = (
            "ACV", "AV", "ESH_", "GATE", "MV(",
            "ball_", "butterfly_", "check_", "control_", "diaphragm_",
            "eccentric_", "flange", "flow_", "gate_", "globe_",
            "level_", "needle_", "orifice", "plug_", "pressure_",
            "pump_", "reducer", "safety_", "separator", "spool",
            "tank", "temperature_", "three_way_", "venturi",
            "concentric_",
        )
        for line in reversed(lines):
            stripped = line.strip()
            # Guard: require the row has "images" / "instances" columns
            # (ultralytics val output format).
            cleaned = stripped.lstrip("\x1b[K").lstrip("[K")
            if not any(cleaned.startswith(p) for p in known_starts):
                if per_cls:
                    break
                continue
            toks = cleaned.split()
            if len(toks) < 6:
                continue
            # toks: [class_name, images, instances, P, R, mAP50, mAP50-95]
            # class names with spaces (e.g. "ESH_LEVEL SENSOR-1") are tricky;
            # last 6 tokens are the numbers, everything before is the name.
            try:
                mAP50_95 = float(toks[-1])
                mAP50 = float(toks[-2])
                recall = float(toks[-3])
                precision = float(toks[-4])
                instances = int(toks[-5])
                images = int(toks[-6])
                name = " ".join(toks[:-6])
            except (ValueError, IndexError):
                continue
            per_cls.append({
                "class": name, "images": images, "instances": instances,
                "precision": precision, "recall": recall,
                "mAP50": mAP50, "mAP50_95": mAP50_95,
            })
        # Reverse back to source order (we walked backwards)
        class_metrics = list(reversed(per_cls))
        # Also capture last 40 log lines (stripped of tqdm control chars)
        import re as _re
        tqdm_re = _re.compile(r"\x1b\[K|\[K")
        log_tail = [tqdm_re.sub("", ln) for ln in lines[-60:] if ln.strip()][-40:]

    latest = epochs[-1] if epochs else None
    return {
        "run": run_dir.name,
        "run_path": str(run_dir),
        "target_epochs": target_epochs,
        "current_epoch": latest["epoch"] if latest else 0,
        "progress_pct": (
            round(100 * latest["epoch"] / target_epochs, 1)
            if latest and target_epochs else None
        ),
        "latest": latest,
        "epochs": epochs,
        "class_metrics": class_metrics,
        "training_alive": training_alive,
        "n_proc": n_proc,
        "gpus": gpus,
        "log_tail": log_tail,
        "model_variant": MODEL_VARIANT,
    }


# ---------------------------------------------------------------------------
# DXF-only pipeline — the "zero-base" entry point. Client uploads a DXF,
# server parses entities, returns JSON or XML. No image/PDF dependency.
# ---------------------------------------------------------------------------

@app.post("/api/dxf/analyze")
async def dxf_analyze(file: UploadFile = File(...), format: str = "json"):
    """Upload a DXF and get the full structure JSON back in one call.

    • No image pipeline involved — pure entity extraction.
    • No DB / no disk persistence of the uploaded file beyond the lifetime
      of this request (written to /tmp, deleted in finally block).
    • Returns the same schema as /api/ssafy/structure_from_dxf/{id}.
    """
    if format not in {"json", "xml"}:
        raise HTTPException(status_code=400, detail="format must be 'json' or 'xml'")

    name = file.filename or "uploaded.dxf"
    if not name.lower().endswith(".dxf"):
        raise HTTPException(
            status_code=400,
            detail=f"Only .dxf files are accepted. Got: {name!r}",
        )

    import tempfile
    from web.services.dxf_structure import build_structure_from_dxf

    # Stream to a temp file so ezdxf can read it seekably
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".dxf", dir="/tmp")
    try:
        content = await file.read()
        tmp.write(content)
        tmp.flush()
        tmp.close()

        t0 = time.perf_counter()
        try:
            structure = build_structure_from_dxf(tmp.name)
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"DXF parse/extract failed: {type(e).__name__}: {e}",
            )
        structure["uploaded_filename"] = name
        structure["upload_size_bytes"] = len(content)
        structure["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)

        if format == "xml":
            xml_str = structure_to_xml(structure)
            from fastapi.responses import Response
            return Response(content=xml_str, media_type="application/xml")
        return JSONResponse(structure)
    finally:
        # Never leave confidential user-uploaded CAD data on disk.
        try:
            os.remove(tmp.name)
        except Exception:
            pass


@app.get("/dxf")
def dxf_upload_page():
    """Dedicated DXF-only UI page (drop-zone + JSON viewer)."""
    from fastapi.responses import HTMLResponse
    p = ROOT / "web" / "dxf_page.html"
    if not p.exists():
        raise HTTPException(status_code=500, detail="dxf_page.html not installed")
    return HTMLResponse(p.read_text(encoding="utf-8"))


@app.get("/dashboard")
def training_dashboard():
    """Serve the live training dashboard HTML."""
    from fastapi.responses import HTMLResponse
    dash_path = ROOT / "web" / "dashboard.html"
    if not dash_path.exists():
        raise HTTPException(status_code=500, detail="dashboard.html not installed")
    return HTMLResponse(dash_path.read_text(encoding="utf-8"))


@app.get("/api/classes")
def get_classes():
    det = _require_detector()
    return {"names": det.config.class_names}


@app.get("/api/samples")
def list_samples():
    """Enumerate preset images: our 3 dummy DXF renders + first 10 val images."""
    samples = []

    # Dummy DXF renders (from scripts/generate_dxf_samples.py)
    if DUMMY_DIR.exists():
        for p in sorted(DUMMY_DIR.glob("*.png")):
            # Skip derived outputs (prediction overlays, etc.)
            if any(sfx in p.stem for sfx in ("_ai_pred", "_SAMPLE_verified")):
                continue
            samples.append({
                "id": p.stem,
                "name": p.stem,
                "source": "dummy",
                "url": f"/api/samples/{p.stem}",
                "note": "synthetic DXF render (domain-shift test)",
            })

    # First 10 val images (in-domain)
    if VAL_DIR.exists():
        for p in sorted(VAL_DIR.glob("*.jpg"))[:10]:
            samples.append({
                "id": f"val_{p.stem}",
                "name": p.name,
                "source": "val",
                "url": f"/api/samples/val_{p.stem}",
                "note": "Digitize-PID validation (in-domain)",
            })

    return {"samples": samples}


@app.get("/api/samples/{sample_id}")
def get_sample_image(sample_id: str):
    """Return binary image bytes for a preset sample."""
    path = _resolve_sample_path(sample_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_id}")
    media_type = "image/jpeg" if path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
    return FileResponse(path, media_type=media_type)


@app.post("/api/predict")
async def predict(file: UploadFile = File(...), conf: float = 0.25):
    """Run inference on an uploaded image."""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file")
    img = _decode_image(raw)
    if not 0.0 < conf < 1.0:
        raise HTTPException(status_code=400, detail="conf must be in (0, 1)")
    result = _run_inference(img, conf)
    result["source"] = file.filename
    return JSONResponse(result)


@app.post("/api/predict/sample/{sample_id}")
def predict_sample(sample_id: str, conf: float = 0.25):
    """Run inference on a preset sample."""
    path = _resolve_sample_path(sample_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_id}")
    if not 0.0 < conf < 1.0:
        raise HTTPException(status_code=400, detail="conf must be in (0, 1)")
    img = cv2.imread(str(path))
    if img is None:
        raise HTTPException(status_code=500, detail="Failed to read sample image")
    result = _run_inference(img, conf)
    result["source"] = sample_id
    return JSONResponse(result)


# ---------------------------------------------------------------------------
# Ground truth + evaluation (val images only)
# ---------------------------------------------------------------------------

@app.get("/api/gt/{sample_id}")
def get_ground_truth(sample_id: str):
    """Return the YOLO ground-truth labels for a val sample."""
    if not sample_id.startswith("val_"):
        raise HTTPException(
            status_code=404,
            detail="Ground truth only exists for val_* samples",
        )
    path = _resolve_sample_path(sample_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_id}")
    det = _require_detector()
    img = cv2.imread(str(path))
    if img is None:
        raise HTTPException(status_code=500, detail="Failed to read sample image")
    h, w = img.shape[:2]

    # Reuse load_yolo_gt via the evaluation glue — preds empty gives just GT
    eval_block = evaluate_val_sample(
        sample_id=sample_id,
        preds=[],
        class_names=det.config.class_names,
        image_w=w,
        image_h=h,
        val_label_dir=VAL_LABEL_DIR,
    )
    if eval_block is None:
        raise HTTPException(status_code=404, detail="Not a val sample")
    return {
        "sample_id": sample_id,
        "width": w,
        "height": h,
        "gt": eval_block["gt"],
        "count": len(eval_block["gt"]),
    }


@app.post("/api/evaluate/sample/{sample_id}")
def evaluate_sample(sample_id: str, conf: float = 0.25, iou: float = 0.5):
    """Run YOLO + load GT + match + return metrics. val_* only."""
    if not sample_id.startswith("val_"):
        raise HTTPException(
            status_code=404,
            detail="Evaluate only works on val_* samples",
        )
    if not 0.0 < conf < 1.0:
        raise HTTPException(status_code=400, detail="conf must be in (0, 1)")
    if not 0.0 < iou < 1.0:
        raise HTTPException(status_code=400, detail="iou must be in (0, 1)")

    path = _resolve_sample_path(sample_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_id}")
    img = cv2.imread(str(path))
    if img is None:
        raise HTTPException(status_code=500, detail="Failed to read sample image")

    det = _require_detector()
    # Run YOLO to get predictions as Label objects (reuse the private pipeline)
    original_conf = det.config.conf_threshold
    det.config.conf_threshold = conf
    try:
        t0 = time.perf_counter()
        pred_labels = det.detect_tiled(img)
        elapsed = time.perf_counter() - t0
    finally:
        det.config.conf_threshold = original_conf

    h, w = img.shape[:2]
    # Aggregate class counts + mean conf (same as _run_inference)
    counts: dict[str, int] = {}
    mean_score = 0.0
    for lb in pred_labels:
        counts[lb.label] = counts.get(lb.label, 0) + 1
        mean_score += lb.score or 0.0
    if pred_labels:
        mean_score /= len(pred_labels)

    eval_block = evaluate_val_sample(
        sample_id=sample_id,
        preds=pred_labels,
        class_names=det.config.class_names,
        image_w=w,
        image_h=h,
        val_label_dir=VAL_LABEL_DIR,
        iou_threshold=iou,
    )
    if eval_block is None:
        raise HTTPException(status_code=404, detail="Not a val sample")

    return JSONResponse({
        "width": w,
        "height": h,
        "detections": [lb.model_dump() for lb in pred_labels],
        "count": len(pred_labels),
        "class_counts": counts,
        "mean_confidence": round(mean_score, 3),
        "inference_ms": round(elapsed * 1000, 1),
        "source": sample_id,
        **eval_block,
    })


# ---------------------------------------------------------------------------
# M5 line detection
# ---------------------------------------------------------------------------

@app.post("/api/lines/sample/{sample_id}")
def lines_sample(
    sample_id: str,
    downscale: float = 1.0,
    thinning: bool = True,
    conf: float = 0.25,
):
    """Run Hough line detection on a preset sample.

    Internally runs YOLO first to mask out symbols, then preprocesses
    (optionally thins) the image, then Hough. If downscale < 1, the image
    is resized internally — the returned coords are still normalized [0,1].
    """
    path = _resolve_sample_path(sample_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_id}")
    if not 0.0 < downscale <= 1.0:
        raise HTTPException(status_code=400, detail="downscale must be in (0, 1]")

    raw_bytes = path.read_bytes()
    img = cv2.imread(str(path))
    if img is None:
        raise HTTPException(status_code=500, detail="Failed to read sample image")
    h, w = img.shape[:2]

    det = _require_detector()
    # Run YOLO to collect symbol bboxes that should be masked before Hough
    original_conf = det.config.conf_threshold
    det.config.conf_threshold = conf
    try:
        pred_labels = det.detect_tiled(img)
    finally:
        det.config.conf_threshold = original_conf
    symbol_bboxes = _labels_to_bboxes(pred_labels)

    t0 = time.perf_counter()
    lines = detect_lines(
        image_bytes=raw_bytes,
        image_w=w,
        image_h=h,
        symbol_bboxes=symbol_bboxes,
        text_bboxes=[],   # no OCR pass here — keeps the endpoint fast
        apply_thinning=thinning,
        downscale=downscale if downscale < 1.0 else None,
    )
    elapsed = time.perf_counter() - t0
    return JSONResponse({
        "sample_id": sample_id,
        "width": w,
        "height": h,
        "lines": [l.model_dump() for l in lines],
        "count": len(lines),
        "elapsed_ms": round(elapsed * 1000, 1),
        "downscale": downscale,
        "thinning": thinning,
        "symbols_masked": len(symbol_bboxes),
    })


# ---------------------------------------------------------------------------
# M6 OCR
# ---------------------------------------------------------------------------

@app.post("/api/ocr/sample/{sample_id}")
def ocr_sample(sample_id: str, min_conf: float = 0.3):
    """Run EasyOCR on a preset sample. First call downloads ~300MB of models."""
    path = _resolve_sample_path(sample_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_id}")
    if not 0.0 < min_conf < 1.0:
        raise HTTPException(status_code=400, detail="min_conf must be in (0, 1)")

    img = cv2.imread(str(path))
    if img is None:
        raise HTTPException(status_code=500, detail="Failed to read sample image")
    h, w = img.shape[:2]

    ocr = _require_ocr()
    t0 = time.perf_counter()
    recs = ocr.detect(img, min_confidence=min_conf)
    elapsed = time.perf_counter() - t0

    texts = [
        {
            **r.text.model_dump(),
            "confidence": round(r.confidence, 4),
        }
        for r in recs
    ]
    return JSONResponse({
        "sample_id": sample_id,
        "width": w,
        "height": h,
        "texts": texts,
        "count": len(texts),
        "elapsed_ms": round(elapsed * 1000, 1),
        "min_confidence": min_conf,
    })


# ---------------------------------------------------------------------------
# Static SSAFY render page (vanilla HTML, no React build needed)
# ---------------------------------------------------------------------------

@app.get("/ssafy")
def ssafy_page():
    """Serve the standalone SSAFY P&ID → UI_ICON render page."""
    html_path = ROOT / "web" / "ssafy.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="ssafy.html missing")
    return FileResponse(html_path, media_type="text/html")


# ---------------------------------------------------------------------------
# SSAFY icon mapping + static icon serving
# ---------------------------------------------------------------------------

@app.get("/api/ssafy/icon_mapping")
def ssafy_icon_mapping():
    """Return {class_name: icon_filename} derived from icon_mapping.yaml."""
    import yaml
    if not SSAFY_ICON_MAPPING_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail=f"icon mapping not found: {SSAFY_ICON_MAPPING_PATH}",
        )
    with SSAFY_ICON_MAPPING_PATH.open(encoding="utf-8") as f:
        mapping = yaml.safe_load(f) or {}
    return {"mapping": mapping, "ui_icon_dir_exists": UI_ICON_DIR.is_dir()}


@app.get("/api/ssafy/icons/{filename}")
def ssafy_icon_file(filename: str):
    """Serve a UI_ICON file (PNG or SVG). Input is a bare name; .svg preferred."""
    # Reject path separators to block traversal.
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="invalid icon filename")
    # Caller may or may not include the extension; try .svg first then .png.
    candidates = []
    if "." in filename:
        candidates.append(UI_ICON_DIR / filename)
    else:
        candidates.append(UI_ICON_DIR / f"{filename}.svg")
        candidates.append(UI_ICON_DIR / f"{filename}.png")
    for path in candidates:
        if path.is_file():
            media = "image/svg+xml" if path.suffix.lower() == ".svg" else "image/png"
            return FileResponse(path, media_type=media)
    raise HTTPException(status_code=404, detail=f"icon not found: {filename}")


# ---------------------------------------------------------------------------
# SSAFY structure (full M4+M5+M6+M7 pipeline -> PPTX-spec JSON/XML)
# ---------------------------------------------------------------------------

@app.post("/api/ssafy/structure/sample/{sample_id}")
def ssafy_structure_sample(
    sample_id: str,
    conf: float = 0.25,
    downscale: float = 0.5,
    min_ocr_conf: float = 0.3,
    format: str = "json",
    tile_size: int | None = None,
    tile_overlap: int | None = None,
    multiscale: bool = False,
    source: str = "auto",
):
    """Full pipeline → PPTX-spec objects list.

    Returns per-asset `{Model, Location, Connected_object}` records.
    First call on a large image can take 20–60 s (M5 Hough + M6 OCR + M7 graph).

    Source selection (``source`` query param):
      * ``"auto"`` (default): if a DXF source is registered in
        ``SAMPLE_TO_DXF``, use the DXF-direct pipeline (100% text-match).
        Otherwise fall back to the image pipeline (YOLO + OCR + Hough).
      * ``"image"``: force the image pipeline. Use when you specifically
        need to benchmark YOLO / OCR, or when DXF is stale.
      * ``"dxf"``: force the DXF pipeline. Returns 404 if no DXF is
        registered for this sample.

    SAHI tile override: pass ``tile_size`` (int, e.g. 256) and/or
    ``tile_overlap`` (int, e.g. 128) to override the detector defaults.
    Smaller tiles + more overlap improves recall on tiny symbols
    (real SSAFY valves are ~15-30 px) at the cost of linearly more model
    forward passes. Ignored when the effective source is DXF.

    Adaptive mode: pass ``multiscale=true`` to run detection at
    [(640,128), (256,128)] and NMS-merge the union. On SSAFY samples this
    recovers under-detected small symbols (e.g. dwg_1: 22 → ~55) without
    hurting already-good cases (dwg_2 stays ~126). ~2× slower. Ignored
    when the effective source is DXF.
    """
    if source not in {"auto", "image", "dxf"}:
        raise HTTPException(
            status_code=400,
            detail="source must be one of: auto, image, dxf",
        )

    # DXF-direct path — resolve first so ``source=auto`` with an available
    # DXF short-circuits the image pipeline entirely.
    has_dxf = sample_id in SAMPLE_TO_DXF
    want_dxf = (source == "dxf") or (source == "auto" and has_dxf)
    if want_dxf:
        if not has_dxf:
            raise HTTPException(
                status_code=404,
                detail=f"No DXF source registered for sample: {sample_id}",
            )
        from web.services.dxf_structure import build_structure_from_dxf

        dxf_path = SSAFY_DXF_DIR / SAMPLE_TO_DXF[sample_id]
        if not dxf_path.exists():
            raise HTTPException(
                status_code=500,
                detail=f"DXF file not found on disk: {dxf_path}",
            )
        if format not in {"json", "xml"}:
            raise HTTPException(status_code=400, detail="format must be 'json' or 'xml'")

        t0 = time.perf_counter()
        try:
            structure = build_structure_from_dxf(str(dxf_path))
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"DXF extraction failed: {type(e).__name__}: {e}",
            )
        structure["sample_id"] = sample_id
        structure["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)

        if format == "xml":
            xml_str = structure_to_xml(structure)
            from fastapi.responses import Response
            return Response(content=xml_str, media_type="application/xml")
        return JSONResponse(structure)
    path = _resolve_sample_path(sample_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_id}")
    if not 0.0 < conf < 1.0:
        raise HTTPException(status_code=400, detail="conf must be in (0, 1)")
    if not 0.0 < downscale <= 1.0:
        raise HTTPException(status_code=400, detail="downscale must be in (0, 1]")
    if format not in {"json", "xml"}:
        raise HTTPException(status_code=400, detail="format must be 'json' or 'xml'")
    if tile_size is not None and tile_size < 64:
        raise HTTPException(status_code=400, detail="tile_size must be >= 64")
    if tile_overlap is not None and tile_overlap < 0:
        raise HTTPException(status_code=400, detail="tile_overlap must be >= 0")

    raw_bytes = path.read_bytes()
    img = cv2.imread(str(path))
    if img is None:
        raise HTTPException(status_code=500, detail="Failed to read sample image")
    h, w = img.shape[:2]

    det = _require_detector()
    ocr = _require_ocr()
    timings: dict[str, float] = {}

    # M4 — symbols (pixel coords)
    # Temporarily override config so we don't leak settings to other requests
    # handled by the same detector instance (the FastAPI worker is a single
    # process; the detector is a shared module-global).
    original_conf = det.config.conf_threshold
    original_tile_size = det.config.tile_size
    original_tile_overlap = det.config.tile_overlap
    det.config.conf_threshold = conf
    if tile_size is not None:
        det.config.tile_size = tile_size
    if tile_overlap is not None:
        if tile_overlap >= det.config.tile_size:
            det.config.tile_size = original_tile_size
            det.config.tile_overlap = original_tile_overlap
            raise HTTPException(
                status_code=400,
                detail=f"tile_overlap ({tile_overlap}) must be < tile_size ({det.config.tile_size})",
            )
        det.config.tile_overlap = tile_overlap
    try:
        t0 = time.perf_counter()
        if multiscale and tile_size is None and tile_overlap is None:
            pred_labels = det.detect_tiled_multiscale(img)
        else:
            pred_labels = det.detect_tiled(img)
        timings["m4_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    finally:
        det.config.conf_threshold = original_conf
        det.config.tile_size = original_tile_size
        det.config.tile_overlap = original_tile_overlap

    # M5 — lines (normalized)
    symbol_bboxes = _labels_to_bboxes(pred_labels)
    t0 = time.perf_counter()
    lines = detect_lines(
        image_bytes=raw_bytes,
        image_w=w, image_h=h,
        symbol_bboxes=symbol_bboxes,
        text_bboxes=[],
        apply_thinning=True,
        downscale=downscale if downscale < 1.0 else None,
    )
    timings["m5_ms"] = round((time.perf_counter() - t0) * 1000, 1)

    # M6 — OCR (pixel coords)
    t0 = time.perf_counter()
    recs = ocr.detect(img, min_confidence=min_ocr_conf)
    timings["m6_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    text_list = [r.text for r in recs]

    # M7 — topology + structure
    t0 = time.perf_counter()
    try:
        structure = build_structure(
            symbols=pred_labels, lines=lines, texts=text_list,
            image_w=w, image_h=h,
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"M7 structure build failed: {type(e).__name__}: {e}",
        )
    timings["m7_ms"] = round((time.perf_counter() - t0) * 1000, 1)

    structure["sample_id"] = sample_id
    structure["model_variant"] = MODEL_VARIANT
    structure["timings"] = timings
    structure["elapsed_ms"] = round(sum(timings.values()), 1)

    if format == "xml":
        xml_str = structure_to_xml(structure)
        from fastapi.responses import Response
        return Response(content=xml_str, media_type="application/xml")
    return JSONResponse(structure)


# ---------------------------------------------------------------------------
# DXF-direct extraction — bypasses YOLO/OCR/Hough when CAD source is available.
# For every SSAFY drawing sample {1,2,3}, we also have the upstream DXF at
# /home/j-k14s306/YH-Ai/DXF_conv/SSAFY학습용데이터({i}).dxf. Using entity
# metadata gives 100% text-asset association vs ~22% on the image pipeline.
# ---------------------------------------------------------------------------
SSAFY_DXF_DIR = Path(os.getenv(
    "SSAFY_DXF_DIR",
    "/home/j-k14s306/YH-Ai/DXF_conv",
))

SAMPLE_TO_DXF: dict[str, str] = {
    "ssafy_dwg_1": "SSAFY학습용데이터(1).dxf",
    "ssafy_dwg_2": "SSAFY학습용데이터(2).dxf",
    "ssafy_dwg_3": "SSAFY학습용데이터(3).dxf",
}


@app.post("/api/ssafy/structure_from_dxf/{sample_id}")
def ssafy_structure_from_dxf(sample_id: str, dpi: int = 150, format: str = "json"):
    """Full pipeline bypass: extract assets+texts+lines directly from DXF.

    Only supported for samples that have a registered DXF source (see
    ``SAMPLE_TO_DXF``). Falls back to 404 otherwise.
    """
    from web.services.dxf_structure import build_structure_from_dxf

    if sample_id not in SAMPLE_TO_DXF:
        raise HTTPException(
            status_code=404,
            detail=f"No DXF source registered for sample: {sample_id}. "
                   f"Known: {list(SAMPLE_TO_DXF)}",
        )
    if format not in {"json", "xml"}:
        raise HTTPException(status_code=400, detail="format must be 'json' or 'xml'")

    dxf_path = SSAFY_DXF_DIR / SAMPLE_TO_DXF[sample_id]
    if not dxf_path.exists():
        raise HTTPException(
            status_code=500,
            detail=f"DXF file not found on disk: {dxf_path}",
        )

    t0 = time.perf_counter()
    try:
        structure = build_structure_from_dxf(str(dxf_path), dpi=dpi)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"DXF extraction failed: {type(e).__name__}: {e}",
        )
    structure["sample_id"] = sample_id
    structure["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)

    if format == "xml":
        xml_str = structure_to_xml(structure)
        from fastapi.responses import Response
        return Response(content=xml_str, media_type="application/xml")
    return JSONResponse(structure)


# ---------------------------------------------------------------------------
# Entrypoint: `python web/server.py`
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "web.server:app",
        host="127.0.0.1",
        port=8000,
        reload=False,              # reload=True would double-load GPU weights
        log_level="info",
    )
