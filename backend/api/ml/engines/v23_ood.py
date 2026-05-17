"""V23 OOD 엔진 — v23-kfold ensemble + Phase 3 vector classifier 래퍼.

기반 스크립트: AI/pipeline/v23/run.py → single_extract.py (이식 완료).
weights: AI/models/v23_kfold_f{1,2,3}.pt + vec_clf_phase3.pt.

OOD 평가: F1 0.789 (detector raw), 0.838 (+ vec_clf), cls-acc 0.876.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from utils.graph_normalize import normalize_to_backend_schema

from .base import InferenceEngine, ProgressCb, UnsupportedInputFormat

logger = logging.getLogger(__name__)

_STAGE_START_RE = re.compile(r"^──\s*\[(\w+)\]\s*시작\s*──\s*$")


class V23OodEngine:
    name = "robust"
    weights_filename = "v23_kfold_f1.pt"
    weights_filenames = (
        "v23_kfold_f1.pt",
        "v23_kfold_f2.pt",
        "v23_kfold_f3.pt",
        "vec_clf_phase3.pt",
    )
    required_weights_filenames = weights_filenames
    supported_inputs = {"DXF", "DWG"}

    def supports(self, input_format: str) -> bool:
        return input_format.upper() in self.supported_inputs

    def prepare_input(self, source: Path, input_format: str, work_dir: Path,
                      progress_cb: ProgressCb = None) -> Path:
        """DWG → DXF, DXF 는 그대로."""
        fmt = input_format.upper()
        if not self.supports(fmt):
            raise UnsupportedInputFormat(self.name, fmt, self.supported_inputs)

        from ml.converters import dwg_to_dxf

        if fmt == "DXF":
            import shutil
            work_dir.mkdir(parents=True, exist_ok=True)
            prepared = work_dir / source.name
            if source.resolve() != prepared.resolve():
                shutil.copy2(source, prepared)
            if progress_cb:
                progress_cb(3, "prepare_dxf")
            return dwg_to_dxf.validate_or_repair_dxf(prepared)

        if progress_cb:
            progress_cb(2, "convert_dwg")
        return dwg_to_dxf.convert(source, work_dir)

    def run(self, prepared_input: Path, out_dir: Path, *,
            device: str | None = None,
            progress_cb: ProgressCb = None,
            detail_cb: Any = None,
            progress_offset: int = 5,
            progress_span: int = 90,
            weights: Path | None = None,
            **opts: Any) -> dict:
        """DXF → v23 graph dict."""
        from config import settings

        dxf = Path(prepared_input).expanduser().resolve()
        out_dir = Path(out_dir)
        if not dxf.exists():
            raise FileNotFoundError(f"DXF not found: {dxf}")

        ai_pipeline_dir = Path(settings.AI_PIPELINE_DIR).resolve()
        # 폴더 표준화 (2026-05-16): v23 → robust
        run_py = ai_pipeline_dir / "robust" / "run.py"
        if not run_py.exists():
            raise RuntimeError(f"robust (v23) pipeline run.py not found at {run_py}")

        ai_root = ai_pipeline_dir.parent
        python_bin: Path | None = None
        candidates = []
        if os.environ.get("AI_VENV_PYTHON"):
            candidates.append(Path(os.environ["AI_VENV_PYTHON"]))
        if os.environ.get("AI_VENV_DIR"):
            env_venv = Path(os.environ["AI_VENV_DIR"])
            candidates.extend([env_venv / "bin" / "python",
                                env_venv / "Scripts" / "python.exe"])
        candidates.extend([
            ai_root / ".venv" / "bin" / "python",
            ai_root / ".venv" / "Scripts" / "python.exe",
            Path("/opt/ai_venv/bin/python"),
        ])
        for c in candidates:
            if c.exists():
                python_bin = c
                break
        if python_bin is None:
            logger.warning("[v23] AI venv not found, fallback sys.executable")
            python_bin = Path(sys.executable)

        env = os.environ.copy()
        models_dir = Path(
            env.get("EXEC_V3_MODELS_DIR") or env.get("AI_MODELS_DIR") or (ai_root / "models")
        )
        env["EXEC_V3_MODELS_DIR"] = str(models_dir)

        for w in self.weights_filenames:
            p = models_dir / w
            if not p.exists():
                raise FileNotFoundError(f"v23 weight missing: {p}")

        run_name = "backend_run"
        cmd = [
            str(python_bin), str(run_py),
            "--dxf", str(dxf),
            "--name", run_name,
            "--out-root", str(out_dir.resolve()),
        ]
        if device is not None:
            cmd.extend(["--device", device])

        logger.info("[v23] subprocess: %s", " ".join(cmd))

        proc = subprocess.Popen(
            cmd, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )

        log_lines: list[str] = []
        assert proc.stdout is not None
        seen: set[str] = set()
        for line in proc.stdout:
            log_lines.append(line.rstrip())
            m = _STAGE_START_RE.match(line.strip())
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                if progress_cb:
                    progress_cb(progress_offset + int(50 * progress_span / 100), m.group(1))

        rc = proc.wait()
        if rc != 0:
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"v23 pipeline failed (rc={rc}):\n{tail}")

        # single_extract 가 out_dir 안에 graph.json / ai.json / backend.json 중 하나 출력 (실제 출력 파일명 확인 필요).
        out_subdir = out_dir / run_name
        for candidate in ("graph.json", "backend.json", "ai.json"):
            p = out_subdir / candidate
            if p.exists():
                result_path = p
                break
        else:
            # subdir 전체 listing
            files = list(out_subdir.glob("*.json")) if out_subdir.exists() else []
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"v23 wrote no graph json at {out_subdir} (json files: {files}):\n{tail}")

        import json
        graph = json.loads(result_path.read_text(encoding="utf-8-sig"))
        result = normalize_to_backend_schema(graph, self.name)
        result.setdefault("_meta", {}).update({
            "engine": self.name,
            "model": "v23_kfold_ensemble + vec_clf_phase3",
            "device": device,
            "result_path": str(result_path),
        })
        return result
