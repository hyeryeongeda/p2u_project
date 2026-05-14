# Part of pid-pipeline (Samsung 세메스 기업연계)
# License: MIT
"""DXF-only P&ID pipeline server — zero-base rewrite (2026-04-23).

Design decision recorded on this date: the image / OCR / YOLO path from
the original slide-4 blueprint is retired. The pipeline assumes the
client has the CAD source (DXF / DWG-converted-to-DXF) and extracts
structure directly from entities. This is far more accurate (100% tag
match on real SSAFY drawings vs ~22% via OCR) and removes the slide-4
flagged issues:
    - OCR low accuracy         → N/A, read TEXT entities directly
    - UI filter for junk boxes → by block-name allowlist
    - Per-drawing size policy  → absolute world coords, no DPI tuning

The legacy server with YOLO/OCR/Hough endpoints is preserved at
``web/server_legacy.py`` for reference and can be cherry-picked back if
a raster-only customer path is ever needed.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from web.services.dxf_structure import build_structure_from_dxf
from web.services.hybrid_extract import build_hybrid_structure_from_dxf
from web.services.structure import structure_to_xml
from web.services.dexpi_export import (
    structure_to_dexpi_xml,
    image_structure_to_dexpi_xml,
)
from web.services.image_analyze import analyze_image_to_structure

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent

# Where user-provided SSAFY/세메스 DXF files live. Override via env.
SSAFY_DXF_DIR = Path(os.getenv(
    "SSAFY_DXF_DIR",
    "/home/j-k14s306/YH-Ai/DXF_conv",
))

# Mapping of friendly sample ids → filenames under SSAFY_DXF_DIR.
# These are the only samples registered for the pre-loaded demo —
# arbitrary DXF files are accepted via /api/dxf/analyze.
SAMPLE_TO_DXF: dict[str, str] = {
    "ssafy_dwg_1": "SSAFY학습용데이터(1).dxf",
    "ssafy_dwg_2": "SSAFY학습용데이터(2).dxf",
    "ssafy_dwg_3": "SSAFY학습용데이터(3).dxf",
    "ssafy_symbol_legend": "SSAFY_P&ID_Symbol.dxf",
}

UI_ICON_DIR = Path(os.getenv(
    "SSAFY_UI_ICON_DIR",
    "/home/j-k14s306/YH-Ai/UI_ICON",
))
SSAFY_ICON_MAPPING_PATH = ROOT / "data" / "raw" / "ssafy" / "icon_mapping.yaml"

TRAINING_RUNS_DIR = ROOT / "training" / "runs"

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="SSAFY P&ID — DXF-only pipeline",
    description=(
        "Zero-base DXF pipeline. Upload a DXF → get structured JSON/XML "
        "of all symbols, tags, and connections. No image, no OCR, no model."
    ),
    version="2.0.0-dxf-only",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Health / metadata
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    """Liveness + pipeline metadata. No model is loaded — always ready."""
    registered = []
    for sid, fname in SAMPLE_TO_DXF.items():
        p = SSAFY_DXF_DIR / fname
        registered.append({"id": sid, "file": fname, "exists": p.exists()})
    return {
        "status": "ok",
        "mode": "dxf-only",
        "pipeline_version": "2.0.0",
        "ssafy_dxf_dir": str(SSAFY_DXF_DIR),
        "registered_samples": registered,
        "ui_icon_dir": str(UI_ICON_DIR),
        "ui_icon_dir_exists": UI_ICON_DIR.exists(),
    }


@app.get("/api/samples")
def list_samples():
    """Enumerate the pre-registered DXF samples."""
    samples = []
    for sid, fname in SAMPLE_TO_DXF.items():
        p = SSAFY_DXF_DIR / fname
        if not p.exists():
            continue
        samples.append({
            "id": sid,
            "name": sid,
            "source": "dxf",
            "url": f"/api/dxf/sample/{sid}",
            "filename": fname,
            "size_kb": p.stat().st_size // 1024,
        })
    return {"samples": samples}


# ---------------------------------------------------------------------------
# DXF upload (arbitrary file from the client)
# ---------------------------------------------------------------------------

@app.post("/api/dxf/analyze")
async def dxf_analyze(file: UploadFile = File(...), format: str = "json"):
    """Upload a DXF and receive the full structure document in one call.

    - No persistence: the file lives in /tmp for the request lifetime only.
    - No image rendering for external display — ``build_structure_from_dxf``
      does render internally for world→pixel mapping, but nothing is served.
    - Pure entity extraction: INSERT + TEXT/MTEXT + LINE/LWPOLYLINE + ATTRIB.
    """
    if format not in {"json", "xml", "dexpi"}:
        raise HTTPException(status_code=400, detail="format must be 'json', 'xml', or 'dexpi'")
    name = file.filename or "uploaded.dxf"
    if not name.lower().endswith(".dxf"):
        raise HTTPException(
            status_code=400,
            detail=f"Only .dxf files accepted. Got: {name!r}",
        )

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
            return Response(structure_to_xml(structure), media_type="application/xml")
        if format == "dexpi":
            return Response(structure_to_dexpi_xml(structure), media_type="application/xml")
        return JSONResponse(structure)
    finally:
        try:
            os.remove(tmp.name)
        except Exception:
            pass


@app.post("/api/dxf/hybrid_analyze")
async def dxf_hybrid_analyze(file: UploadFile = File(...), format: str = "json"):
    """Hybrid DXF extraction: INSERT-based 100 % + AI on rendered drawing.

    Use when the customer's DXF may have symbols drawn as raw LINE/ARC
    (instead of block INSERT references). The AI sweep recovers those.

    Schema is a superset of ``/api/dxf/analyze``:
      - Each ``object`` carries ``tag_source`` (insert / attrib / ai_inferred)
        and ``confidence_grade`` (verified / high / medium / low).
      - ``counts.assets_insert`` and ``counts.assets_ai_inferred`` show
        how many came from each path.
      - ``validation`` block holds automated sanity checks.
    """
    if format not in {"json", "xml", "dexpi"}:
        raise HTTPException(
            status_code=400,
            detail="format must be 'json', 'xml', or 'dexpi'",
        )
    name = file.filename or "uploaded.dxf"
    if not name.lower().endswith(".dxf"):
        raise HTTPException(
            status_code=400,
            detail=f"Only .dxf files accepted. Got: {name!r}",
        )

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".dxf", dir="/tmp")
    try:
        content = await file.read()
        tmp.write(content)
        tmp.flush()
        tmp.close()

        t0 = time.perf_counter()
        try:
            structure = build_hybrid_structure_from_dxf(tmp.name)
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Hybrid extraction failed: {type(e).__name__}: {e}",
            )
        structure["uploaded_filename"] = name
        structure["upload_size_bytes"] = len(content)
        structure["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)

        if format == "xml":
            return Response(structure_to_xml(structure), media_type="application/xml")
        if format == "dexpi":
            return Response(structure_to_dexpi_xml(structure), media_type="application/xml")
        return JSONResponse(structure)
    finally:
        try:
            os.remove(tmp.name)
        except Exception:
            pass


@app.post("/api/dxf/batch")
async def dxf_batch_analyze(files: list[UploadFile] = File(...)):
    """Analyse multiple DXF files in one call.

    Returns a list of per-file results. Errors on individual files don't
    fail the whole request — the offending file gets an ``error`` field.
    """
    results = []
    for f in files:
        name = f.filename or "uploaded.dxf"
        if not name.lower().endswith(".dxf"):
            results.append({"filename": name, "error": "Not a .dxf file"})
            continue
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".dxf", dir="/tmp")
        try:
            content = await f.read()
            tmp.write(content)
            tmp.flush()
            tmp.close()
            t0 = time.perf_counter()
            s = build_structure_from_dxf(tmp.name)
            s["filename"] = name
            s["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            # Keep payload compact — only the summary, not per-object detail
            objs = s.get("objects", [])
            tagged = sum(1 for o in objs if o.get("text_associated"))
            attrib = sum(1 for o in objs if o.get("tag_source") == "attrib")
            results.append({
                "filename": name,
                "counts": s.get("counts", {}),
                "assets": len(objs),
                "tagged": tagged,
                "attrib_direct": attrib,
                "elapsed_ms": s["elapsed_ms"],
            })
        except Exception as e:
            results.append({
                "filename": name,
                "error": f"{type(e).__name__}: {e}",
            })
        finally:
            try:
                os.remove(tmp.name)
            except Exception:
                pass
    total_assets = sum(r.get("assets", 0) for r in results)
    total_tagged = sum(r.get("tagged", 0) for r in results)
    return {
        "batch_size": len(files),
        "total_assets": total_assets,
        "total_tagged": total_tagged,
        "results": results,
    }


# ---------------------------------------------------------------------------
# Image upload — Track B v2 weights + SAHI tile/merge pipeline
# ---------------------------------------------------------------------------

# Permitted image suffixes. PDFs are accepted but require pdfium / pdf2image;
# without those installed the endpoint replies 501 instead of crashing.
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
_PDF_SUFFIXES = {".pdf"}


def _pdf_to_png(pdf_path: Path) -> Path:
    """Render the first PDF page to PNG using pypdfium2 if available.

    Returns a path to a new temp PNG. Raises ``HTTPException(501)`` when
    pypdfium2 (and pdf2image as fallback) aren't installed in the env —
    this keeps the dependency optional.
    """
    try:
        import pypdfium2 as pdfium
    except ImportError:
        pdfium = None

    if pdfium is not None:
        pdf = pdfium.PdfDocument(str(pdf_path))
        if len(pdf) == 0:
            raise HTTPException(status_code=400, detail="PDF has no pages")
        page = pdf[0]
        pil = page.render(scale=3.0).to_pil()
        out = Path(tempfile.mkdtemp(prefix="pid_pdf_")) / f"{pdf_path.stem}.png"
        pil.save(str(out))
        return out

    try:
        from pdf2image import convert_from_path  # type: ignore
    except ImportError:
        raise HTTPException(
            status_code=501,
            detail=(
                "PDF input requires pypdfium2 (preferred) or pdf2image. "
                "Install one of: `pip install pypdfium2` or "
                "`pip install pdf2image` (with poppler)."
            ),
        )
    pages = convert_from_path(str(pdf_path), dpi=300, first_page=1, last_page=1)
    if not pages:
        raise HTTPException(status_code=400, detail="PDF render produced 0 pages")
    out = Path(tempfile.mkdtemp(prefix="pid_pdf_")) / f"{pdf_path.stem}.png"
    pages[0].save(str(out))
    return out


@app.post("/api/image/analyze")
async def image_analyze(
    file: UploadFile = File(...),
    conf: float = 0.25,
    tile: int = 640,
    overlap: int = 128,
    format: str = "json",
):
    """Upload a P&ID page image (PNG/JPG) and receive symbol detections.

    Track B Stage 2: returns the canvas-ready node list defined by
    ``web/services/image_analyze.py`` — pure symbol detection (M4 only).
    M5 lines / M7 topology integration is intentionally deferred so the
    contract stays stable even as the graph wiring evolves.
    """
    if format not in {"json", "dexpi"}:
        raise HTTPException(
            status_code=400,
            detail="format must be 'json' or 'dexpi'",
        )
    name = file.filename or "uploaded.png"
    suffix = Path(name).suffix.lower()

    # Persist upload to /tmp; analyse; clean up
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix or ".png", dir="/tmp")
    pdf_render: Path | None = None
    try:
        content = await file.read()
        tmp.write(content)
        tmp.flush()
        tmp.close()
        src_path = Path(tmp.name)

        if suffix in _PDF_SUFFIXES:
            pdf_render = _pdf_to_png(src_path)
            src_path = pdf_render
        elif suffix not in _IMAGE_SUFFIXES:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unsupported file type: {suffix!r}. "
                    f"Allowed: {sorted(_IMAGE_SUFFIXES | _PDF_SUFFIXES)}"
                ),
            )

        try:
            structure = analyze_image_to_structure(
                src_path, conf=conf, tile=tile, overlap=overlap,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"image inference failed: {type(e).__name__}: {e}",
            )

        structure["drawing_id"] = name  # original upload name, not /tmp/...

        if format == "dexpi":
            xml = image_structure_to_dexpi_xml(structure)
            return Response(xml, media_type="application/xml")
        return JSONResponse(structure)
    finally:
        for p in (Path(tmp.name), pdf_render):
            if p is None:
                continue
            try:
                if p.exists():
                    p.unlink()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Pre-registered sample analysis (convenience for demos / tests)
# ---------------------------------------------------------------------------

@app.post("/api/dxf/sample_hybrid/{sample_id}")
def dxf_sample_hybrid_analyze(sample_id: str, format: str = "json"):
    """Hybrid analysis on a pre-registered sample (no upload)."""
    if format not in {"json", "xml", "dexpi"}:
        raise HTTPException(
            status_code=400, detail="format must be 'json', 'xml', or 'dexpi'",
        )
    if sample_id not in SAMPLE_TO_DXF:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown sample: {sample_id}. Registered: {list(SAMPLE_TO_DXF)}",
        )
    path = SSAFY_DXF_DIR / SAMPLE_TO_DXF[sample_id]
    if not path.exists():
        raise HTTPException(status_code=500, detail=f"DXF missing: {path}")
    t0 = time.perf_counter()
    try:
        structure = build_hybrid_structure_from_dxf(str(path))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Hybrid extraction failed: {type(e).__name__}: {e}",
        )
    structure["sample_id"] = sample_id
    structure["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)

    if format == "xml":
        return Response(structure_to_xml(structure), media_type="application/xml")
    if format == "dexpi":
        return Response(structure_to_dexpi_xml(structure), media_type="application/xml")
    return JSONResponse(structure)


@app.post("/api/dxf/sample/{sample_id}")
def dxf_sample_analyze(sample_id: str, format: str = "json"):
    """Run the DXF pipeline on a pre-registered sample (no upload)."""
    if format not in {"json", "xml", "dexpi"}:
        raise HTTPException(status_code=400, detail="format must be 'json', 'xml', or 'dexpi'")
    if sample_id not in SAMPLE_TO_DXF:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown sample: {sample_id}. "
                   f"Registered: {list(SAMPLE_TO_DXF)}",
        )
    path = SSAFY_DXF_DIR / SAMPLE_TO_DXF[sample_id]
    if not path.exists():
        raise HTTPException(
            status_code=500, detail=f"DXF file missing on disk: {path}",
        )
    t0 = time.perf_counter()
    try:
        structure = build_structure_from_dxf(str(path))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"DXF parse/extract failed: {type(e).__name__}: {e}",
        )
    structure["sample_id"] = sample_id
    structure["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)

    if format == "xml":
        return Response(structure_to_xml(structure), media_type="application/xml")
    if format == "dexpi":
        return Response(structure_to_dexpi_xml(structure), media_type="application/xml")
    return JSONResponse(structure)


# ---------------------------------------------------------------------------
# UI icon serving (still needed by the frontend to render UI_ICON library
# on top of extracted asset positions)
# ---------------------------------------------------------------------------

@app.get("/api/ssafy/icon_mapping")
def ssafy_icon_mapping():
    """Return the SSAFY_LABEL → UI_ICON filename mapping (if installed)."""
    import yaml
    if not SSAFY_ICON_MAPPING_PATH.exists():
        return {"mapping": {}, "ui_icon_dir_exists": UI_ICON_DIR.exists()}
    data = yaml.safe_load(SSAFY_ICON_MAPPING_PATH.read_text(encoding="utf-8")) or {}
    return {
        "mapping": data,
        "ui_icon_dir": str(UI_ICON_DIR),
        "ui_icon_dir_exists": UI_ICON_DIR.exists(),
    }


@app.get("/api/ssafy/icons/{filename}")
def ssafy_icon_file(filename: str):
    """Serve a single icon image from UI_ICON_DIR (read-only)."""
    # Guard against path traversal — only accept bare filenames.
    if "/" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="invalid filename")
    # Try .png then .svg if no extension supplied
    candidates = [filename]
    if not filename.lower().endswith((".png", ".svg")):
        candidates = [f"{filename}.png", f"{filename}.svg"]
    for cand in candidates:
        p = UI_ICON_DIR / cand
        if p.exists() and p.is_file():
            return FileResponse(str(p))
    raise HTTPException(status_code=404, detail=f"icon not found: {filename}")


# ---------------------------------------------------------------------------
# HTML pages
# ---------------------------------------------------------------------------

def _serve_html(filename: str) -> HTMLResponse:
    p = ROOT / "web" / filename
    if not p.exists():
        raise HTTPException(status_code=500, detail=f"{filename} not installed")
    return HTMLResponse(p.read_text(encoding="utf-8"))


@app.get("/")
def root_redirect():
    """Landing — redirect to DXF upload page."""
    return _serve_html("dxf_page.html")


@app.get("/dxf")
def dxf_upload_page():
    return _serve_html("dxf_page.html")


@app.get("/dashboard")
def training_dashboard():
    """Read-only training dashboard for past training runs (no model loaded)."""
    return _serve_html("dashboard.html")


# ---------------------------------------------------------------------------
# Training dashboard data (read-only — just reads results.csv of past runs)
# ---------------------------------------------------------------------------

def _find_active_run() -> Path | None:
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
    """Read a training run's metrics for the dashboard. Read-only — no GPU."""
    import csv
    import re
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
                    "index": int(parts[0]), "name": parts[1],
                    "mem_used_mib": int(parts[2]), "mem_total_mib": int(parts[3]),
                    "util_pct": int(parts[4]), "temp_c": int(parts[5]),
                })
    except Exception as e:
        gpus = [{"error": str(e)}]

    try:
        ps = subprocess.check_output(
            ["pgrep", "-af", "train_m4_yolo"], timeout=2,
        ).decode().strip().splitlines()
        training_alive = bool(ps)
        n_proc = len(ps)
    except subprocess.CalledProcessError:
        training_alive = False
        n_proc = 0
    except Exception:
        training_alive = False
        n_proc = 0

    class_metrics: list[dict] = []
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
        per_cls: list[dict] = []
        known_starts = (
            "ACV", "AV", "ESH_", "GATE", "MV(",
            "ball_", "butterfly_", "check_", "control_", "diaphragm_",
            "eccentric_", "flange", "flow_", "gate_", "globe_",
            "level_", "needle_", "orifice", "plug_", "pressure_",
            "pump_", "reducer", "safety_", "separator", "spool",
            "tank", "temperature_", "three_way_", "venturi", "concentric_",
        )
        for line in reversed(lines):
            cleaned = line.strip().lstrip("\x1b[K").lstrip("[K")
            if not any(cleaned.startswith(p) for p in known_starts):
                if per_cls:
                    break
                continue
            toks = cleaned.split()
            if len(toks) < 6:
                continue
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
        class_metrics = list(reversed(per_cls))
        tqdm_re = re.compile(r"\x1b\[K|\[K")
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
        "model_variant": "ssafy_l_v2",  # historical reference only
    }


# ---------------------------------------------------------------------------
# Uvicorn entrypoint (for `python web/server.py`)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "web.server:app",
        host=os.getenv("PID_HOST", "0.0.0.0"),
        port=int(os.getenv("PID_PORT", "8765")),
        reload=False,
        log_level=os.getenv("PID_LOG", "info"),
    )
