"""CLI entry point for the experiment infrastructure.

Subcommands:
    eval     — Run a single model × params on an eval dataset
    grid     — Run a grid search defined by configs/grid/*.yaml
    report   — Regenerate a markdown report from existing experiment results
    compare  — Compare two experiment runs side by side
    list     — List available models in every registry

Heavy imports (torch, ultralytics, transformers) are deferred to inside each
subcommand handler so that `python run.py --help` and `python run.py list`
stay light and don't crash on missing optional deps.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure experiments/ is on sys.path when run as a script
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import experiments._bootstrap  # noqa: F401, E402  installs mockup on sys.path


def _cmd_list(args: argparse.Namespace) -> int:
    from registry import list_all
    snapshot = list_all()
    print("Registered models per module type:")
    for module_type, items in snapshot.items():
        print(f"\n  [{module_type}]")
        for it in items:
            mark = "OK" if it.get("available") else "MISSING"
            line = f"    {mark:8s}  {it.get('name', '?')}"
            if it.get("hint") and not it.get("available"):
                line += f"\n              hint: {it['hint']}"
            print(line)
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    from runner.evaluator import load_eval_metadata
    from runner.io_utils import ensure_dir, experiment_id
    from runner.single_run import SingleRun

    eval_meta = load_eval_metadata(args.data)
    if args.quick:
        eval_meta["use_full_val"] = False
        if not eval_meta.get("image_files"):
            eval_meta["_image_files"] = eval_meta["_image_files"][: args.limit or 5]

    output_root = ensure_dir(Path(args.output_root))
    run_id = args.run_id or experiment_id(0)

    model_config: dict = {"name": args.model}
    if args.weights:
        model_config["weights"] = args.weights
    if args.text_prompt:
        model_config["text_prompt"] = args.text_prompt

    params: dict = {}
    if args.conf is not None:
        params["conf_threshold"] = args.conf
    if args.iou is not None:
        params["nms_iou"] = args.iou
    if args.imgsz is not None:
        params["imgsz"] = args.imgsz

    runner = SingleRun(
        run_id=run_id,
        module_type=args.module,
        model_config=model_config,
        params=params,
        eval_dataset_metadata=eval_meta,
        output_root=output_root,
        device=args.device,
    )
    result = runner.execute()

    print(f"[{result['status']}] {run_id}")
    if result["status"] == "success":
        m = result["metrics"]
        for k in ("mAP_50", "mAP_50_95", "precision", "recall", "f1",
                  "num_lines_mean", "num_texts_mean", "num_edges_mean",
                  "avg_inference_time_s"):
            if k in m and m[k] is not None:
                v = m[k]
                if isinstance(v, float):
                    print(f"  {k}: {v:.4f}")
                else:
                    print(f"  {k}: {v}")
    elif result.get("error"):
        print(f"  error: {result['error']}")

    return 0 if result["status"] in ("success", "skipped") else 1


def _cmd_grid(args: argparse.Namespace) -> int:
    from runner.grid_search import GridSearchRunner
    from runner.io_utils import combo_run_id, ensure_dir

    only_models = _split_csv(args.only_models)
    exclude_models = _split_csv(args.exclude_models)

    output_root = ensure_dir(Path(args.output_root))
    grid = GridSearchRunner(
        grid_config_path=Path(args.config),
        output_root=output_root,
        device=args.device,
    )
    if args.dry_run:
        combos = grid.generate_combinations(
            only_models=only_models,
            exclude_models=exclude_models,
        )
        print(f"[dry-run] {len(combos)} combinations")
        for c in combos[: args.limit or len(combos)]:
            run_id = combo_run_id(c)
            model_disp = c["model"].get("display") or c["model"].get("name")
            params_str = ", ".join(f"{k}={v}" for k, v in c.items() if k != "model")
            print(f"  {run_id}  {model_disp:30s}  {params_str}")
        return 0
    leaderboard = grid.run(
        limit=args.limit,
        eval_dataset_override=args.data,
        only_models=only_models,
        exclude_models=exclude_models,
        skip_existing=args.skip_existing,
    )
    print(f"\nLeaderboard written to: {leaderboard}")
    return 0


def _split_csv(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [x.strip() for x in value.split(",") if x.strip()]


def _cmd_report(args: argparse.Namespace) -> int:
    from runner.io_utils import ensure_dir
    from runner.report_generator import ReportGenerator

    experiment_root = Path(args.output_root) / args.experiment
    if not experiment_root.exists():
        print(f"Error: experiment results not found at {experiment_root}", file=sys.stderr)
        return 1
    gen = ReportGenerator(experiment_root)
    out_dir = ensure_dir(experiment_root / "reports")
    out_path = out_dir / "report.md"
    gen.write(out_path)
    print(f"Report written to: {out_path}")
    return 0


def _cmd_gui(args: argparse.Namespace) -> int:
    from gui.server import run_server
    run_server(host=args.host, port=args.port, debug=args.debug)
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    from runner.io_utils import load_json
    output_root = Path(args.output_root)

    def _find(exp_id: str) -> Path | None:
        # Search results/<*>/<exp_id>/metrics.json
        for p in output_root.rglob(f"{exp_id}/metrics.json"):
            return p
        return None

    p1 = _find(args.exp1)
    p2 = _find(args.exp2)
    if p1 is None or p2 is None:
        print(f"Error: could not find {args.exp1} or {args.exp2} under {output_root}",
              file=sys.stderr)
        return 1
    r1 = load_json(p1)
    r2 = load_json(p2)
    print(f"Comparing {args.exp1}  vs  {args.exp2}")
    print(f"  Models: {r1['model'].get('name')} vs {r2['model'].get('name')}")
    print(f"  Params: {r1['params']} vs {r2['params']}")
    print()
    keys = set(r1["metrics"].keys()) | set(r2["metrics"].keys())
    for k in sorted(keys):
        v1 = r1["metrics"].get(k)
        v2 = r2["metrics"].get(k)
        if isinstance(v1, (int, float)) and isinstance(v2, (int, float)):
            delta = v2 - v1
            print(f"  {k:30s}  {v1:>10.4f}  ->  {v2:>10.4f}   ({delta:+.4f})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="experiments", description="P&ID experiment infra")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # eval
    p_eval = sub.add_parser("eval", help="Single model evaluation")
    p_eval.add_argument("--module", default="m4_detection",
                        choices=["m4_detection", "m5_line", "m6_ocr", "m7_topology"])
    p_eval.add_argument("--model", required=True)
    p_eval.add_argument("--weights", default=None)
    p_eval.add_argument("--data", required=True, help="Path to data dir containing metadata.json")
    p_eval.add_argument("--conf", type=float, default=None)
    p_eval.add_argument("--iou", type=float, default=None)
    p_eval.add_argument("--imgsz", type=int, default=None)
    p_eval.add_argument("--text-prompt", default=None)
    p_eval.add_argument("--device", default="cuda")
    p_eval.add_argument("--quick", action="store_true",
                        help="Force a small subset and disable ultralytics val fast path")
    p_eval.add_argument("--limit", type=int, default=None)
    p_eval.add_argument("--run-id", default=None)
    p_eval.add_argument("--output-root", default="results/eval_one_off")
    p_eval.set_defaults(func=_cmd_eval)

    # grid
    p_grid = sub.add_parser("grid", help="Grid search from config")
    p_grid.add_argument("--config", required=True)
    p_grid.add_argument("--data", default=None,
                        help="Override eval_dataset from config")
    p_grid.add_argument("--device", default="cuda")
    p_grid.add_argument("--limit", type=int, default=None,
                        help="Run only the first N combinations after filtering")
    p_grid.add_argument("--only-models", default=None,
                        help="Comma-separated model names or displays to include. "
                             "E.g. --only-models model_c,yolov8n_pid_finetuned")
    p_grid.add_argument("--exclude-models", default=None,
                        help="Comma-separated model names or displays to skip.")
    p_grid.add_argument("--skip-existing", action="store_true",
                        help="Skip combinations whose metrics.json already exists "
                             "(idempotent resume — useful after crash or partial run).")
    p_grid.add_argument("--dry-run", action="store_true")
    p_grid.add_argument("--output-root", default="results")
    p_grid.set_defaults(func=_cmd_grid)

    # report
    p_report = sub.add_parser("report", help="Regenerate markdown report from results")
    p_report.add_argument("--experiment", required=True,
                          help="Name of experiment subdir under results/")
    p_report.add_argument("--output-root", default="results")
    p_report.set_defaults(func=_cmd_report)

    # compare
    p_compare = sub.add_parser("compare", help="Compare two experiment results")
    p_compare.add_argument("--exp1", required=True)
    p_compare.add_argument("--exp2", required=True)
    p_compare.add_argument("--output-root", default="results")
    p_compare.set_defaults(func=_cmd_compare)

    # list
    p_list = sub.add_parser("list", help="List registered models per module type")
    p_list.set_defaults(func=_cmd_list)

    # gui
    p_gui = sub.add_parser("gui", help="Launch the web GUI")
    p_gui.add_argument("--host", default="127.0.0.1", help="bind address (default: localhost only)")
    p_gui.add_argument("--port", type=int, default=5173)
    p_gui.add_argument("--debug", action="store_true")
    p_gui.set_defaults(func=_cmd_gui)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
