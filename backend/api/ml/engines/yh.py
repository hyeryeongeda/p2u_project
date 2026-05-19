"""YH 엔진 — YH-Ai pid-pipeline (DXF deterministic + AI fallback) 래퍼.

기반 스크립트: AI/pipeline/strict/run.py → strict/services/hybrid_extract.build_hybrid_structure_from_dxf.
deterministic 디폴트: 가중치 없이 P/R/F1 = 1.0 (검증된 회귀선).
AI fallback (옵션): AI/models/v2_best.pt 로 보강.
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


class YHEngine:
    name = "strict"
    weights_filename = "v2_best.pt"  # AI fallback 옵션
    weights_filenames = (weights_filename,)
    required_weights_filenames = ()  # deterministic 디폴트라 필수 weight 없음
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
        """DXF → yh graph dict (deterministic + optional AI)."""
        from config import settings

        dxf = Path(prepared_input).expanduser().resolve()
        out_dir = Path(out_dir)
        if not dxf.exists():
            raise FileNotFoundError(f"DXF not found: {dxf}")

        ai_pipeline_dir = Path(settings.AI_PIPELINE_DIR).resolve()
        # 폴더 표준화 (2026-05-16): yh → strict
        run_py = ai_pipeline_dir / "strict" / "run.py"
        if not run_py.exists():
            raise RuntimeError(f"strict (yh) pipeline run.py not found at {run_py}")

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
            logger.warning("[yh] AI venv not found, fallback sys.executable")
            python_bin = Path(sys.executable)

        env = os.environ.copy()
        models_dir = Path(
            env.get("EXEC_V3_MODELS_DIR") or env.get("AI_MODELS_DIR") or (ai_root / "models")
        )
        env["EXEC_V3_MODELS_DIR"] = str(models_dir)

        run_name = "backend_run"
        cmd = [
            str(python_bin), str(run_py),
            "--dxf", str(dxf),
            "--name", run_name,
            "--out-root", str(out_dir.resolve()),
        ]
        if device is not None:
            cmd.extend(["--device", device])

        # opts 에서 AI fallback 활성/weight override
        enable_ai = opts.get("enable_ai_fallback", False)
        if enable_ai:
            cmd.append("--enable-ai-fallback")
            if weights is not None:
                cmd.extend(["--weights", str(Path(weights).resolve())])

        logger.info("[yh] subprocess: %s", " ".join(cmd))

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
            raise RuntimeError(f"yh pipeline failed (rc={rc}):\n{tail}")

        graph_path = out_dir / run_name / "graph.json"
        if not graph_path.exists():
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"yh wrote no graph.json at {graph_path}:\n{tail}")

        import json
        graph = json.loads(graph_path.read_text(encoding="utf-8-sig"))
        result = normalize_to_backend_schema(graph, self.name)
        result.setdefault("_meta", {}).update({
            "engine": self.name,
            "device": device,
            "ai_fallback": enable_ai,
            "result_path": str(graph_path),
        })
        return result

    def overlay_hints(self, result: dict, source_path: Path,
                      input_format: str) -> dict:
        """strict subprocess 의 ai.json 에서 DXF 모델 좌표 bbox 추출.

        strict pipeline 은 객체 위치를 DXF 모델 좌표 (mm·음수 가능) 로 내놓는다.
        ai.json.objects[].bounding_box (topX/topY/bottomX/bottomY) 를 모아 viewport
        bbox 를 만들고, overlay_service 가 그 bbox 로 DXF 를 raster 화 + 좌표 변환.

        ai.json 위치는 _meta.result_path (= graph.json) 의 형제 파일.
        """
        meta = (result or {}).get("_meta") or {}
        graph_path = meta.get("result_path")
        if not graph_path:
            return {}
        ai_path = Path(graph_path).with_name("ai.json")
        if not ai_path.exists():
            return {}
        try:
            import json
            ai = json.loads(ai_path.read_text(encoding="utf-8-sig"))
        except Exception:
            logger.exception("[yh] overlay_hints: ai.json read failed")
            return {}

        xs: list[float] = []
        ys: list[float] = []
        for o in ai.get("objects") or []:
            b = o.get("bounding_box") or {}
            try:
                xs.extend([float(b["topX"]), float(b["bottomX"])])
                ys.extend([float(b["topY"]), float(b["bottomY"])])
            except (KeyError, TypeError, ValueError):
                continue
        if not xs or not ys:
            return {}

        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        # 5% margin — 박스 가장자리가 잘리지 않도록.
        mx = max((x_max - x_min) * 0.05, 1.0)
        my = max((y_max - y_min) * 0.05, 1.0)
        return {
            "dxf_bbox": [x_min - mx, y_min - my, x_max + mx, y_max + my],
            "coord_space": "dxf_model",
        }
