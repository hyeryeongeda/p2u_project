"""End-to-end CLI tests for train.py.

Uses subprocess so the test exercises the actual argparse + entry-point
codepath rather than just main()'s function dispatch.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import _bootstrap  # noqa: F401

import pytest


TRAINING_ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def _run(args: list[str], timeout: float = 60.0) -> subprocess.CompletedProcess:
    """Run train.py as a subprocess with UTF-8 stdout — Korean Windows console
    defaults to cp949 which can't decode the install-hint arrows."""
    import os
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [PYTHON, "train.py", *args],
        cwd=str(TRAINING_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )


def test_help_runs():
    p = _run(["--help"])
    assert p.returncode == 0
    assert "train" in p.stdout.lower()
    assert "list" in p.stdout.lower()


def test_list_command():
    p = _run(["list"])
    assert p.returncode == 0
    out = p.stdout
    assert "yolov8" in out
    assert "trocr" in out
    assert "qwen_vl_lora" in out
    assert "relationformer" in out


def test_validate_digitize_pid():
    """Real dataset validation against the bundled digitize_pid."""
    p = _run([
        "validate", "--config",
        "configs/data/digitize_pid_v1.yaml",
    ])
    assert p.returncode == 0, p.stdout + "\n" + p.stderr
    assert "Dataset validation report" in p.stdout
    assert "ERRORS:" in p.stdout


def test_dry_run_yolo():
    p = _run([
        "dry-run", "--config",
        "configs/finetune/m4_yolov8n.yaml",
    ], timeout=120)
    # Should reach setup() and report dry-run success
    assert p.returncode == 0, p.stdout + "\n" + p.stderr
    assert "Status: success" in p.stdout
    assert "Dry-run complete" in p.stdout
    # No --name → auto-timestamp suffix appended
    assert "Run name:" in p.stdout
    assert "m4_yolov8n_pid_v1_" in p.stdout  # base + timestamp


def test_dry_run_explicit_name():
    p = _run([
        "dry-run", "--config",
        "configs/finetune/m4_yolov8n.yaml",
        "--name", "test_explicit_name",
    ], timeout=120)
    assert p.returncode == 0, p.stdout + "\n" + p.stderr
    assert "Run name:  test_explicit_name" in p.stdout
    # No timestamp suffix when --name is provided
    assert "test_explicit_name_2026" not in p.stdout
    # Save dir reflects the explicit name
    assert "runs\\test_explicit_name" in p.stdout or "runs/test_explicit_name" in p.stdout


def test_dry_run_name_sanitisation():
    """Spaces and special chars get sanitised to underscores."""
    p = _run([
        "dry-run", "--config",
        "configs/finetune/m4_yolov8n.yaml",
        "--name", "with spaces & chars!",
    ], timeout=120)
    assert p.returncode == 0, p.stdout + "\n" + p.stderr
    assert "with_spaces_chars" in p.stdout


def test_dry_run_name_preserves_korean():
    """Korean (and other Unicode word chars) survive sanitisation."""
    p = _run([
        "dry-run", "--config",
        "configs/finetune/m4_yolov8n.yaml",
        "--name", "내_첫_학습_v1",
    ], timeout=120)
    assert p.returncode == 0, p.stdout + "\n" + p.stderr
    # Korean preserved verbatim, ASCII tail intact
    assert "내_첫_학습_v1" in p.stdout


def test_dry_run_relationformer_skipped():
    """Stub trainer should exit non-zero with a clear skipped message."""
    p = _run([
        "dry-run", "--config",
        "configs/finetune/m7_relationformer.yaml",
    ])
    assert p.returncode == 1
    assert "graph annotations" in p.stdout.lower()


def test_dry_run_vlm_skipped_when_peft_missing():
    """If peft is not installed, the VLM dry-run should report skip cleanly."""
    p = _run([
        "dry-run", "--config",
        "configs/finetune/m10_qwen_vl_lora.yaml",
    ])
    # If peft IS installed, this test reaches setup and may need GPU.
    # We accept either skip-due-to-peft (returncode 1) or success.
    if p.returncode == 1:
        assert "peft" in p.stdout.lower() or "skipped" in p.stdout.lower()


def test_unknown_subcommand_fails():
    p = _run(["nonexistent"])
    assert p.returncode != 0
