"""Flask server — REST API + static SPA.

Endpoints:
  GET  /                          → static SPA
  GET  /api/files                 → catalog of editable files
  GET  /api/files/<rel_path>      → load a file + its editor schema
  PUT  /api/files/<rel_path>      → save a file (JSON body: {"data": ...})
  GET  /api/editors               → list of editor schemas (for extension)
  GET  /api/registry              → installed model snapshot (wraps registry.list_all)
  POST /api/grid/dry-run          → generate combinations from a config path or inline config
  POST /api/grid/run              → start a background grid run, return job_id
  POST /api/eval/run              → start a background single-model eval, return job_id
  GET  /api/jobs                  → list background jobs
  GET  /api/jobs/<job_id>         → job details + full event buffer
  POST /api/jobs/<job_id>/cancel  → signal a job to stop
  GET  /api/jobs/<job_id>/stream  → SSE stream of stdout lines
  GET  /api/leaderboards          → list experiment directories with leaderboards
  GET  /api/leaderboards/<name>   → leaderboard CSV as JSON
  GET  /api/leaderboards/<name>/report → markdown report (if exists)
  GET  /api/health                → liveness probe
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request, send_from_directory

from gui import editors as gui_editors  # gui/__init__.py handles bootstrap
from gui import jobs as gui_jobs
from gui import registry as gui_registry
from runner.io_utils import load_yaml, safe_path

EXPERIMENTS_ROOT = gui_registry.EXPERIMENTS_ROOT
STATIC_DIR = Path(__file__).parent / "static"


def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
    # Preserve dict insertion order in JSON responses so editor roundtrips
    # don't re-alphabetize YAML keys on save.
    try:
        app.json.sort_keys = False  # Flask 2.3+
    except AttributeError:
        app.config["JSON_SORT_KEYS"] = False  # older Flask

    @app.get("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "experiments_root": str(EXPERIMENTS_ROOT)})

    # -----------------------------------------------------------------
    # Files / editors
    # -----------------------------------------------------------------

    @app.get("/api/files")
    def list_files():
        entries = gui_registry.list_editable_files()
        by_category: dict[str, list[dict]] = {}
        for e in entries:
            abs_path = gui_registry.resolve_path(e.path)
            by_category.setdefault(e.category, []).append({
                "path": e.path,
                "label": e.label,
                "editor": e.editor,
                "description": e.description,
                "exists": abs_path.exists(),
            })
        return jsonify({"categories": by_category})

    @app.get("/api/files/<path:rel_path>")
    def get_file(rel_path: str):
        entry = gui_registry.find_entry(rel_path)
        if entry is None:
            return jsonify({"error": f"not in catalog: {rel_path}"}), 404
        try:
            abs_path = gui_registry.resolve_path(entry.path)
        except gui_registry.PathSandboxError as e:
            return jsonify({"error": str(e)}), 400

        editor = gui_editors.get_editor(entry.editor)
        try:
            data = editor.load(abs_path)
        except Exception as e:
            return jsonify({"error": f"failed to load: {e}"}), 500

        return jsonify({
            "path": entry.path,
            "editor": entry.editor,
            "label": entry.label,
            "description": entry.description,
            "exists": abs_path.exists(),
            "mtime": abs_path.stat().st_mtime if abs_path.exists() else None,
            "data": data,
            "schema": editor.schema(),
        })

    @app.put("/api/files/<path:rel_path>")
    def put_file(rel_path: str):
        entry = gui_registry.find_entry(rel_path)
        if entry is None:
            return jsonify({"error": f"not in catalog: {rel_path}"}), 404
        payload = request.get_json(silent=True) or {}
        if "data" not in payload:
            return jsonify({"error": "request body must contain 'data'"}), 400

        editor = gui_editors.get_editor(entry.editor)
        try:
            validated = editor.validate(payload["data"])
        except gui_editors.EditorError as e:
            return jsonify({"error": f"validation failed: {e}"}), 400

        try:
            abs_path = gui_registry.resolve_path(entry.path)
        except gui_registry.PathSandboxError as e:
            return jsonify({"error": str(e)}), 400

        try:
            editor.dump(abs_path, validated)
        except Exception as e:
            return jsonify({"error": f"failed to save: {e}"}), 500

        return jsonify({
            "ok": True,
            "path": entry.path,
            "mtime": abs_path.stat().st_mtime,
        })

    @app.get("/api/editors")
    def list_editors():
        return jsonify({
            key: editor.schema()
            for key, editor in gui_editors.EDITORS.items()
        })

    # -----------------------------------------------------------------
    # Model registry
    # -----------------------------------------------------------------

    @app.get("/api/registry")
    def get_registry():
        try:
            from registry import list_all
            return jsonify(list_all())
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    # -----------------------------------------------------------------
    # Run tab — module catalog (M-stage launcher)
    # -----------------------------------------------------------------

    @app.get("/api/modules")
    def get_modules():
        """Return the module catalog for the Run tab.

        For each module type with a corresponding grid YAML, returns:
          - module_type, label
          - config_path (the grid YAML)
          - experiment_name (where results land)
          - default_eval_dataset
          - models: list of {name, display, weights, available, hint}
          - param_axes: list of axis names
          - combinations_per_model
        """
        from registry import list_all
        try:
            registry_snapshot = list_all()
        except Exception as e:
            return jsonify({"error": f"registry failed: {e}"}), 500

        # Flatten install status: registry_name → (available, hint)
        install_status: dict[tuple[str, str], dict] = {}
        for mt, items in registry_snapshot.items():
            for it in items:
                install_status[(mt, it.get("name", ""))] = it

        modules_meta = [
            ("m4_detection", "M4 — Symbol Detection"),
            ("m5_line", "M5 — Pipe / Line Detection"),
            ("m6_ocr", "M6 — OCR"),
            ("m7_topology", "M7 — Topology"),
            ("m10_vlm", "M10 — VLM Classification"),
        ]

        # Index grid YAMLs by module_type
        by_module: dict[str, tuple[Path, dict]] = {}
        for yaml_path in sorted((EXPERIMENTS_ROOT / "configs" / "grid").glob("*.yaml")):
            try:
                data = load_yaml(yaml_path)
            except Exception:
                continue
            mt = (data.get("experiment") or {}).get("module_type")
            if mt and mt not in by_module:
                by_module[mt] = (yaml_path, data)

        out = []
        for mt, label in modules_meta:
            if mt not in by_module:
                continue
            yaml_path, data = by_module[mt]
            exp = data.get("experiment") or {}
            grid = data.get("grid") or {}
            grid_models = grid.get("model") or []

            models_out = []
            for m in grid_models:
                name = m.get("name") or ""
                disp = m.get("display") or name
                key = (mt, name)
                inst = install_status.get(key, {})
                # If the registry name has a different module_type label, fall back
                if not inst:
                    for k, v in install_status.items():
                        if k[1] == name:
                            inst = v
                            break
                models_out.append({
                    "name": name,
                    "display": disp,
                    "weights": m.get("weights"),
                    "available": bool(inst.get("available")) if inst else False,
                    "hint": inst.get("hint") if inst else None,
                })

            # Cartesian product size of param axes (per model track)
            param_axes = [k for k, v in grid.items() if k != "model" and isinstance(v, list)]
            combos_per_model = 1
            for k in param_axes:
                vals = grid[k]
                if isinstance(vals, list) and vals:
                    combos_per_model *= len(vals)

            rel = yaml_path.relative_to(EXPERIMENTS_ROOT).as_posix()
            out.append({
                "module_type": mt,
                "label": label,
                "config_path": rel,
                "experiment_name": exp.get("name", mt),
                "description": exp.get("description", ""),
                "default_eval_dataset": exp.get("eval_dataset", "data/eval_set"),
                "models": models_out,
                "param_axes": param_axes,
                "combinations_per_model": combos_per_model,
            })

        return jsonify({"modules": out})

    # -----------------------------------------------------------------
    # Grid operations
    # -----------------------------------------------------------------

    @app.post("/api/grid/dry-run")
    def grid_dry_run():
        payload = request.get_json(silent=True) or {}
        config_path = payload.get("config_path")
        only_models = payload.get("only_models") or None
        exclude_models = payload.get("exclude_models") or None

        if not config_path:
            return jsonify({"error": "config_path is required"}), 400
        try:
            abs_path = gui_registry.resolve_path(config_path)
        except gui_registry.PathSandboxError as e:
            return jsonify({"error": str(e)}), 400
        if not abs_path.exists():
            return jsonify({"error": f"config not found: {config_path}"}), 404

        try:
            from runner.grid_search import GridSearchRunner
            runner = GridSearchRunner(abs_path, output_root=EXPERIMENTS_ROOT / "results")
            combos = runner.generate_combinations(
                only_models=only_models,
                exclude_models=exclude_models,
            )
        except Exception as e:
            return jsonify({"error": f"dry-run failed: {e}"}), 400

        from runner.io_utils import combo_run_id
        out = []
        for c in combos:
            model = c["model"]
            out.append({
                "run_id": combo_run_id(c),
                "model_name": model.get("name"),
                "model_display": model.get("display") or model.get("name"),
                "params": {k: v for k, v in c.items() if k != "model"},
                "weights": model.get("weights"),
            })
        return jsonify({
            "num_combinations": len(combos),
            "combinations": out,
            "experiment_name": runner.experiment_name,
            "module_type": runner.module_type,
        })

    @app.post("/api/grid/run")
    def grid_run():
        payload = request.get_json(silent=True) or {}
        config_path = payload.get("config_path")
        only_models = payload.get("only_models") or []
        exclude_models = payload.get("exclude_models") or []
        data_override = payload.get("data")
        limit = payload.get("limit")
        skip_existing = bool(payload.get("skip_existing"))
        device = payload.get("device") or "cuda"

        if not config_path:
            return jsonify({"error": "config_path is required"}), 400
        try:
            gui_registry.resolve_path(config_path)  # sandbox check
        except gui_registry.PathSandboxError as e:
            return jsonify({"error": str(e)}), 400

        cmd = [sys.executable, "run.py", "grid", "--config", config_path, "--device", device]
        if data_override:
            cmd += ["--data", data_override]
        if limit:
            cmd += ["--limit", str(int(limit))]
        if only_models:
            cmd += ["--only-models", ",".join(only_models)]
        if exclude_models:
            cmd += ["--exclude-models", ",".join(exclude_models)]
        if skip_existing:
            cmd += ["--skip-existing"]

        job = gui_jobs.start(
            command=cmd,
            cwd=str(EXPERIMENTS_ROOT),
            label=f"grid: {Path(config_path).name}"
                  + (f" only={','.join(only_models)}" if only_models else ""),
        )
        return jsonify({"job_id": job.job_id, "status": job.status})

    @app.post("/api/eval/run")
    def eval_run():
        payload = request.get_json(silent=True) or {}
        module = payload.get("module", "m4_detection")
        model = payload.get("model")
        weights = payload.get("weights")
        data = payload.get("data", "data/samples")
        conf = payload.get("conf")
        iou = payload.get("iou")
        imgsz = payload.get("imgsz")
        device = payload.get("device") or "cuda"

        if not model:
            return jsonify({"error": "model is required"}), 400

        cmd = [sys.executable, "run.py", "eval", "--module", module, "--model", model,
               "--data", data, "--device", device]
        if weights:
            cmd += ["--weights", weights]
        if conf is not None:
            cmd += ["--conf", str(conf)]
        if iou is not None:
            cmd += ["--iou", str(iou)]
        if imgsz is not None:
            cmd += ["--imgsz", str(int(imgsz))]

        job = gui_jobs.start(
            command=cmd,
            cwd=str(EXPERIMENTS_ROOT),
            label=f"eval: {model}",
        )
        return jsonify({"job_id": job.job_id, "status": job.status})

    # -----------------------------------------------------------------
    # Jobs
    # -----------------------------------------------------------------

    @app.get("/api/jobs")
    def list_jobs():
        jobs = [j.to_dict() for j in gui_jobs.list_jobs()]
        jobs.sort(key=lambda j: j.get("started_at") or 0, reverse=True)
        return jsonify({"jobs": jobs})

    @app.get("/api/jobs/<job_id>")
    def get_job(job_id: str):
        job = gui_jobs.get(job_id)
        if job is None:
            return jsonify({"error": "job not found"}), 404
        d = job.to_dict()
        d["events"] = [
            {"seq": e.seq, "kind": e.kind, "text": e.text, "timestamp": e.timestamp}
            for e in job.events
        ]
        return jsonify(d)

    @app.post("/api/jobs/<job_id>/cancel")
    def cancel_job(job_id: str):
        ok = gui_jobs.cancel(job_id)
        return jsonify({"ok": ok})

    @app.get("/api/jobs/<job_id>/stream")
    def stream_job(job_id: str):
        since_seq = int(request.args.get("since", 0))
        job = gui_jobs.get(job_id)
        if job is None:
            return jsonify({"error": "job not found"}), 404

        def generate():
            for ev in gui_jobs.stream_events(job_id, since_seq=since_seq):
                if ev.kind == "ping":
                    yield ": keep-alive\n\n"
                    continue
                payload = json.dumps({
                    "seq": ev.seq, "kind": ev.kind, "text": ev.text, "ts": ev.timestamp,
                })
                yield f"data: {payload}\n\n"
            # Terminal marker
            final = gui_jobs.get(job_id)
            if final is not None:
                yield f"data: {json.dumps({'kind': 'terminal', 'status': final.status, 'exit_code': final.exit_code})}\n\n"

        return Response(
            generate(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    # -----------------------------------------------------------------
    # Leaderboards
    # -----------------------------------------------------------------

    @app.get("/api/leaderboards")
    def list_leaderboards():
        results_root = EXPERIMENTS_ROOT / "results"
        if not results_root.exists():
            return jsonify({"experiments": []})
        out = []
        for exp_dir in sorted(results_root.iterdir()):
            if not exp_dir.is_dir():
                continue
            lb_path = exp_dir / "leaderboard.csv"
            if not lb_path.exists():
                continue
            num_runs = len(list(exp_dir.glob("*/metrics.json")))
            out.append({
                "name": exp_dir.name,
                "num_runs": num_runs,
                "mtime": lb_path.stat().st_mtime,
                "has_report": (exp_dir / "reports" / "report.md").exists(),
            })
        out.sort(key=lambda e: -e["mtime"])
        return jsonify({"experiments": out})

    @app.get("/api/leaderboards/<name>")
    def get_leaderboard(name: str):
        # Sanitize experiment name
        if "/" in name or "\\" in name or ".." in name:
            return jsonify({"error": "invalid experiment name"}), 400
        lb_path = EXPERIMENTS_ROOT / "results" / name / "leaderboard.csv"
        if not lb_path.exists():
            return jsonify({"error": f"leaderboard not found for {name}"}), 404
        import csv
        with open(lb_path, "r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        return jsonify({"name": name, "rows": rows})

    @app.get("/api/leaderboards/<name>/report")
    def get_report(name: str):
        if "/" in name or "\\" in name or ".." in name:
            return jsonify({"error": "invalid experiment name"}), 400
        report_path = EXPERIMENTS_ROOT / "results" / name / "reports" / "report.md"
        if not report_path.exists():
            return jsonify({"error": "report not found"}), 404
        return jsonify({"markdown": report_path.read_text(encoding="utf-8")})

    @app.post("/api/leaderboards/<name>/regenerate-report")
    def regenerate_report(name: str):
        if "/" in name or "\\" in name or ".." in name:
            return jsonify({"error": "invalid experiment name"}), 400
        exp_root = EXPERIMENTS_ROOT / "results" / name
        if not exp_root.exists():
            return jsonify({"error": "experiment not found"}), 404
        try:
            from runner.report_generator import ReportGenerator
            gen = ReportGenerator(exp_root)
            out = exp_root / "reports" / "report.md"
            gen.write(out)
        except Exception as e:
            return jsonify({"error": str(e)}), 500
        return jsonify({"ok": True, "path": str(out.relative_to(EXPERIMENTS_ROOT))})

    # =================================================================
    # Training tab — training/ infrastructure integration
    # =================================================================

    TRAINING_ROOT = (EXPERIMENTS_ROOT.parent / "training").resolve()

    @app.get("/api/training/configs")
    def list_training_configs():
        """Catalog of training configs for the GUI Train tab.

        Reads training/configs/finetune/*.yaml + training/configs/data/*.yaml,
        returns a flat list with summary fields.
        """
        if not TRAINING_ROOT.exists():
            return jsonify({"configs": [], "trainers": []})

        # Trainer install status
        trainers_info: list[dict] = []
        try:
            sys.path.insert(0, str(TRAINING_ROOT))
            try:
                from trainers import list_trainers as _list_trainers  # type: ignore
                trainers_info = _list_trainers()
            finally:
                if str(TRAINING_ROOT) in sys.path:
                    sys.path.remove(str(TRAINING_ROOT))
        except Exception as e:
            trainers_info = [{"error": str(e)}]

        # Collect finetune configs
        configs_out: list[dict] = []
        finetune_dir = TRAINING_ROOT / "configs" / "finetune"
        if finetune_dir.exists():
            for yaml_path in sorted(finetune_dir.glob("*.yaml")):
                try:
                    data = load_yaml(yaml_path)
                except Exception as e:
                    configs_out.append({
                        "name": yaml_path.stem, "error": str(e),
                        "config_path": yaml_path.name,
                    })
                    continue

                exp = data.get("experiment", {}) or {}
                model = data.get("model", {}) or {}
                training_block = data.get("training", {}) or {}

                # Match trainer to availability
                trainer_name = model.get("name", "")
                trainer_status = next(
                    (t for t in trainers_info if t.get("name") == trainer_name),
                    None,
                )
                available = bool(trainer_status and trainer_status.get("available"))
                hint = trainer_status.get("hint") if trainer_status else None

                configs_out.append({
                    "name": yaml_path.stem,
                    "config_path": f"configs/finetune/{yaml_path.name}",  # rel to TRAINING_ROOT
                    "experiment_name": exp.get("name", yaml_path.stem),
                    "description": exp.get("description", ""),
                    "module_type": exp.get("module_type", ""),
                    "trainer": trainer_name,
                    "base_model": model.get("base_model") or model.get("base_weights") or "",
                    "epochs": training_block.get("epochs"),
                    "batch_size": training_block.get("batch_size"),
                    "device": data.get("device"),
                    "available": available,
                    "hint": hint,
                })

        return jsonify({"configs": configs_out, "trainers": trainers_info})

    @app.post("/api/training/dry-run")
    def training_dry_run():
        """Synchronously call ``python train.py dry-run --config <path>`` and return its stdout."""
        import subprocess
        payload = request.get_json(silent=True) or {}
        config_path = payload.get("config_path")
        if not config_path:
            return jsonify({"error": "config_path is required"}), 400

        if "/" in config_path and ".." in config_path:
            return jsonify({"error": "invalid config_path"}), 400
        cfg_abs = (TRAINING_ROOT / config_path).resolve()
        if not cfg_abs.exists():
            return jsonify({"error": f"config not found: {config_path}"}), 404
        try:
            cfg_abs.relative_to(TRAINING_ROOT)
        except ValueError:
            return jsonify({"error": "config must be under training/"}), 400

        cmd = [sys.executable, "train.py", "dry-run", "--config", str(cfg_abs)]
        run_name = (payload.get("name") or "").strip()
        if run_name:
            cmd += ["--name", run_name]
        try:
            import os
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            proc = subprocess.run(
                cmd, cwd=str(TRAINING_ROOT), capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                env=env, timeout=120,
            )
        except subprocess.TimeoutExpired:
            return jsonify({"error": "dry-run timed out"}), 500
        return jsonify({
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        })

    @app.post("/api/training/run")
    def training_run():
        """Start a background training job. Reuses the existing job manager."""
        payload = request.get_json(silent=True) or {}
        config_path = payload.get("config_path")
        if not config_path:
            return jsonify({"error": "config_path is required"}), 400

        if "/" in config_path and ".." in config_path:
            return jsonify({"error": "invalid config_path"}), 400
        cfg_abs = (TRAINING_ROOT / config_path).resolve()
        if not cfg_abs.exists():
            return jsonify({"error": f"config not found: {config_path}"}), 404
        try:
            cfg_abs.relative_to(TRAINING_ROOT)
        except ValueError:
            return jsonify({"error": "config must be under training/"}), 400

        cmd = [sys.executable, "train.py", "train", "--config", str(cfg_abs)]
        run_name = (payload.get("name") or "").strip()
        if run_name:
            cmd += ["--name", run_name]
        if payload.get("epochs"):
            cmd += ["--epochs", str(int(payload["epochs"]))]
        if payload.get("batch"):
            cmd += ["--batch", str(int(payload["batch"]))]
        if payload.get("device"):
            cmd += ["--device", str(payload["device"])]
        if payload.get("no_register"):
            cmd += ["--no-register"]

        label = f"train: {Path(config_path).name}"
        if run_name:
            label += f" ({run_name})"
        job = gui_jobs.start(
            command=cmd,
            cwd=str(TRAINING_ROOT),
            label=label,
        )
        return jsonify({"job_id": job.job_id, "status": job.status})

    @app.get("/api/training/runs")
    def list_training_runs():
        """List training run directories with status + best metric if available."""
        runs_dir = TRAINING_ROOT / "runs"
        out: list[dict] = []
        if not runs_dir.exists():
            return jsonify({"runs": []})
        for run in sorted(runs_dir.iterdir(), reverse=True):
            if not run.is_dir() or run.name.startswith("."):
                continue
            best_pt = run / "weights" / "best.pt"
            results_csv = run / "results.csv"
            entry = {
                "name": run.name,
                "has_best_weights": best_pt.exists(),
                "has_results_csv": results_csv.exists(),
                "modified": run.stat().st_mtime,
            }
            # Try to extract last-row metric quickly
            if results_csv.exists():
                try:
                    import csv
                    with open(results_csv, encoding="utf-8") as f:
                        rows = list(csv.DictReader(f))
                        if rows:
                            last = rows[-1]
                            entry["epochs_done"] = len(rows)
                            for k in ("metrics/mAP50(B)", "metrics/mAP_50", "val/mAP50"):
                                if k in last:
                                    try:
                                        entry["last_mAP50"] = float(last[k])
                                    except (ValueError, TypeError):
                                        pass
                                    break
                except Exception:
                    pass
            out.append(entry)
        return jsonify({"runs": out})

    @app.get("/api/training/runs/<name>/report")
    def get_training_report(name: str):
        if "/" in name or "\\" in name or ".." in name:
            return jsonify({"error": "invalid run name"}), 400
        report_path = TRAINING_ROOT / "runs" / name / "report.md"
        if not report_path.exists():
            return jsonify({"error": "report not found"}), 404
        return jsonify({"markdown": report_path.read_text(encoding="utf-8")})

    return app


def run_server(host: str = "127.0.0.1", port: int = 5173, debug: bool = False) -> None:
    app = create_app()
    print(f"[GUI] http://{host}:{port}")
    print(f"[GUI] experiments root: {EXPERIMENTS_ROOT}")
    print(f"[GUI] static:            {STATIC_DIR}")
    app.run(host=host, port=port, debug=debug, threaded=True)
