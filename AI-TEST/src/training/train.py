"""Training CLI entry point.

Usage:
  python train.py list                              # show all trainers + install state
  python train.py validate --config configs/data/digitize_pid_v1.yaml
  python train.py inspect  --config configs/data/digitize_pid_v1.yaml
  python train.py dry-run  --config configs/finetune/m4_yolov8n.yaml
  python train.py train    --config configs/finetune/m4_yolov8n.yaml
  python train.py train    --config configs/finetune/m4_yolov8n.yaml --epochs 2 --no-register
  python train.py scaffold --name yolov10 --module m4

Heavy imports (ultralytics, transformers, peft) live INSIDE subcommand
functions so ``--help`` and ``list`` are fast and don't fail when optional
deps are missing.
"""
from __future__ import annotations

import _bootstrap  # noqa: F401  # sys.path + cv2 monkey-patch

import argparse
import sys
from pathlib import Path

# After bootstrap, this resolves to experiments/runner/io_utils.py
from runner.io_utils import load_yaml  # type: ignore  # noqa: E402

TRAINING_ROOT = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------


def cmd_list(args: argparse.Namespace) -> int:
    """Show all registered trainers with their install status."""
    from trainers import list_trainers  # noqa

    print("=" * 60)
    print("Registered trainers")
    print("=" * 60)
    for t in list_trainers():
        status = "[available]" if t["available"] else "[NOT installed]"
        print(f"  {t['name']:20s} {status}  ({t['module_path']}.{t['class_name']})")
        if t.get("hint"):
            print(f"      → {t['hint']}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Run label-integrity validation on a dataset config."""
    from data_pipeline.validator import LabelValidator

    cfg = load_yaml(Path(args.config))
    src = cfg.get("source", {})
    images_dir = (TRAINING_ROOT / src.get("images_dir", "")).resolve()
    labels_dir = (TRAINING_ROOT / src.get("labels_dir", "")).resolve()
    nc = int(cfg.get("num_classes", 0))

    if not images_dir.exists() or not labels_dir.exists():
        print(f"ERROR: dataset paths not found")
        print(f"  images: {images_dir}")
        print(f"  labels: {labels_dir}")
        return 1

    # If using existing train/val split, validate both
    split = cfg.get("split", {})
    if split.get("use_existing", False):
        train_sub = split.get("train_subdir", "train")
        val_sub = split.get("val_subdir", "val")
        for subset in (train_sub, val_sub):
            print(f"\n--- {subset} ---")
            v = LabelValidator(
                images_dir=images_dir / subset,
                labels_dir=labels_dir / subset,
                num_classes=nc,
            )
            report = v.validate()
            print(report.format_summary())
            if report.has_errors():
                return 1
    else:
        v = LabelValidator(images_dir=images_dir, labels_dir=labels_dir, num_classes=nc)
        report = v.validate()
        print(report.format_summary())
        if report.has_errors():
            return 1

    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    """Show dataset statistics. Uses fiftyone if available, else fallback."""
    from data_pipeline.validator import LabelValidator

    cfg = load_yaml(Path(args.config))
    src = cfg.get("source", {})
    images_dir = (TRAINING_ROOT / src.get("images_dir", "")).resolve()
    labels_dir = (TRAINING_ROOT / src.get("labels_dir", "")).resolve()
    nc = int(cfg.get("num_classes", 0))

    # Try fiftyone first
    try:
        import fiftyone as fo  # type: ignore  # noqa
        print("[inspect] fiftyone is installed — launching app")
        # Note: keep simple — let user explore. Block until they close.
        ds = fo.Dataset.from_dir(
            dataset_dir=str(images_dir.parent),
            dataset_type=fo.types.YOLOv5Dataset,
        )
        sess = fo.launch_app(ds)
        sess.wait()
        return 0
    except ImportError:
        print("[inspect] fiftyone not installed — falling back to text stats")
        print("           install with: pip install fiftyone")
    except Exception as e:
        print(f"[inspect] fiftyone failed: {e}. Falling back to text stats.")

    # Fallback: validator stats
    split = cfg.get("split", {})
    if split.get("use_existing", False):
        for sub in (split.get("train_subdir", "train"), split.get("val_subdir", "val")):
            print(f"\n=== {sub} ===")
            v = LabelValidator(
                images_dir=images_dir / sub,
                labels_dir=labels_dir / sub,
                num_classes=nc,
            )
            print(v.validate().format_summary())
    else:
        v = LabelValidator(images_dir=images_dir, labels_dir=labels_dir, num_classes=nc)
        print(v.validate().format_summary())
    return 0


def cmd_dry_run(args: argparse.Namespace) -> int:
    """Print the loaded config + trainer availability without running anything."""
    return _train_or_dry_run(args, dry_run=True)


def cmd_train(args: argparse.Namespace) -> int:
    """Run a full training session and (optionally) auto-register the result."""
    return _train_or_dry_run(args, dry_run=False)


def _resolve_run_name(config: dict, explicit_name: str | None) -> str:
    """Determine the per-run experiment name (= subdirectory name in runs/).

    Precedence:
      1. --name CLI flag (explicit_name)
      2. config.experiment.name + timestamp suffix (auto, never overwrites)

    The base name from config alone is NEVER used directly because that
    would silently overwrite previous runs (ultralytics has exist_ok=True).

    Sanitisation rules for --name:
      - Allow Unicode word characters (Korean / CJK / Latin / digits) plus
        ``. - _``.
      - Replace whitespace, Windows-reserved chars (``\\/:*?"<>|``), shell
        metachars (``& ! $ % `` etc.) and any other punctuation with ``_``.
      - Collapse consecutive underscores; strip leading/trailing underscores.
    """
    import re
    from datetime import datetime

    if explicit_name:
        # \w in Python's re is Unicode-aware by default and matches Korean.
        # Anything that is NOT a word char or one of [.-] becomes underscore.
        clean = re.sub(r"[^\w.\-]+", "_", explicit_name, flags=re.UNICODE)
        # Collapse multiple underscores left over from the substitution.
        clean = re.sub(r"_+", "_", clean).strip("_")
        if not clean:
            raise ValueError(f"--name resulted in empty string after sanitisation")
        return clean

    base = config.get("experiment", {}).get("name", "training_run")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{base}_{ts}"


def _train_or_dry_run(args: argparse.Namespace, dry_run: bool) -> int:
    """Shared train/dry-run flow."""
    from trainers import get_trainer
    from trainers.base import NotInstalledError, DataNotFoundError

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        print(f"ERROR: config not found: {cfg_path}")
        return 1
    config = load_yaml(cfg_path)

    # CLI overrides
    if args.epochs is not None:
        config.setdefault("training", {})["epochs"] = int(args.epochs)
    if args.batch is not None:
        config.setdefault("training", {})["batch_size"] = int(args.batch)
    if args.device is not None:
        config["device"] = args.device

    # Resolve a unique run name (--name flag, or config-name + timestamp)
    try:
        run_name = _resolve_run_name(config, args.name)
    except ValueError as e:
        print(f"ERROR: {e}")
        return 1
    config.setdefault("experiment", {})["name"] = run_name

    trainer_name = config.get("model", {}).get("name") or config.get("trainer")
    if not trainer_name:
        print(f"ERROR: config missing model.name or trainer field")
        return 1

    save_dir = TRAINING_ROOT / "runs" / run_name

    print("=" * 60)
    print(f"Trainer:   {trainer_name}")
    print(f"Config:    {cfg_path}")
    print(f"Run name:  {run_name}")
    print(f"Save dir:  {save_dir}")
    print(f"Mode:      {'dry-run' if dry_run else 'train'}")
    print("=" * 60)
    if save_dir.exists() and not dry_run:
        print(f"WARNING: {save_dir} already exists — files inside may be overwritten")
        print()

    try:
        trainer = get_trainer(trainer_name)
    except KeyError as e:
        print(f"ERROR: {e}")
        return 1

    # Run lifecycle
    try:
        result = trainer.run(config, dry_run=dry_run)
    except NotInstalledError as e:
        print(f"\nSKIPPED: {e}")
        return 1
    except DataNotFoundError as e:
        print(f"\nSKIPPED: {e}")
        return 1

    print("=" * 60)
    print(f"Status: {result.status}  ({result.elapsed_s:.1f}s)")
    if result.status == "skipped":
        print(f"Reason: {result.skipped_reason}")
        return 1
    if result.status == "failed":
        print(f"Error:  {result.error}")
        return 1

    if dry_run:
        print("Dry-run complete. No training performed.")
        return 0

    if result.best_weights:
        print(f"Best:   {result.best_weights}")
    if result.eval_metrics:
        print(f"Metrics: {result.eval_metrics}")

    # Auto-register to experiments grid YAML
    if not args.no_register and result.status == "success" and result.best_weights:
        try:
            from registry_bridge import register_to_experiments
            entry = register_to_experiments(
                weights_path=result.best_weights,
                module_type=config.get("experiment", {}).get("module_type", "m4_detection"),
                trainer_name=trainer_name,
                display_name=result.experiment_name,
            )
            print(f"Registered: {entry['display']} → {entry['grid_yaml']}")
        except Exception as e:
            print(f"WARNING: registry_bridge failed: {e}")

    return 0


def cmd_scaffold(args: argparse.Namespace) -> int:
    """Generate a stub trainer + config for a new model."""
    print("scaffold not yet implemented — see README for manual instructions")
    return 1


# ---------------------------------------------------------------------------
# Argparse
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="train",
        description="P&ID training CLI — finetune models for the experiments grid",
    )
    sub = p.add_subparsers(dest="command", required=True)

    # list
    sub_list = sub.add_parser("list", help="show registered trainers and install status")
    sub_list.set_defaults(func=cmd_list)

    # validate
    sub_v = sub.add_parser("validate", help="run label integrity check on a dataset")
    sub_v.add_argument("--config", required=True, help="dataset config yaml")
    sub_v.set_defaults(func=cmd_validate)

    # inspect
    sub_i = sub.add_parser("inspect", help="show dataset stats (fiftyone if available)")
    sub_i.add_argument("--config", required=True, help="dataset config yaml")
    sub_i.set_defaults(func=cmd_inspect)

    # dry-run
    sub_d = sub.add_parser("dry-run", help="load config + verify trainer without running")
    sub_d.add_argument("--config", required=True, help="finetune config yaml")
    sub_d.add_argument("--name", default=None,
                       help="run name (= subdir under training/runs/). "
                            "If omitted, appends a timestamp to the config's experiment.name "
                            "to prevent silent overwrites.")
    sub_d.add_argument("--epochs", type=int, default=None)
    sub_d.add_argument("--batch", type=int, default=None)
    sub_d.add_argument("--device", default=None)
    sub_d.add_argument("--no-register", action="store_true")
    sub_d.set_defaults(func=cmd_dry_run)

    # train
    sub_t = sub.add_parser("train", help="run a full training session")
    sub_t.add_argument("--config", required=True, help="finetune config yaml")
    sub_t.add_argument("--name", default=None,
                       help="run name (= subdir under training/runs/). "
                            "If omitted, appends a timestamp to the config's experiment.name "
                            "to prevent silent overwrites.")
    sub_t.add_argument("--epochs", type=int, default=None, help="override config epochs")
    sub_t.add_argument("--batch", type=int, default=None, help="override config batch")
    sub_t.add_argument("--device", default=None, help="override config device")
    sub_t.add_argument("--no-register", action="store_true",
                       help="do not auto-register the trained weights to experiments")
    sub_t.set_defaults(func=cmd_train)

    # scaffold
    sub_s = sub.add_parser("scaffold", help="generate a stub trainer for a new model")
    sub_s.add_argument("--name", required=True)
    sub_s.add_argument("--module", required=True, choices=["m4", "m6", "m7", "m10"])
    sub_s.set_defaults(func=cmd_scaffold)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
