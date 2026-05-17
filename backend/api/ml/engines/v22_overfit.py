"""V22 OVERFIT 엔진 — DXF-native pipe/connection 추출 파이프라인 래퍼.

기반 스크립트: AI/pipeline/v22/run.py → extract.py (이식 완료).
weight: AI/models/v22_overfit_v2.pt (39MB, mAP50 0.993).

산출: D3 connections 130 → 839 (+545% vs raster baseline).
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

# pipeline 의 stage marker (run.py 가 "── [v22_extract] 시작 ──" 출력)
_STAGE_START_RE = re.compile(r"^──\s*\[(\w+)\]\s*시작\s*──\s*$")


class V22OverfitEngine:
    name = "baseline"
    weights_filename = "v22_overfit_v2.pt"
    weights_filenames = (weights_filename,)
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
        """DXF → v22 graph dict.

        subprocess 로 AI/pipeline/v22/run.py 호출. pid 엔진과 동일 패턴.
        """
        from config import settings

        dxf = Path(prepared_input).expanduser().resolve()
        out_dir = Path(out_dir)
        if not dxf.exists():
            raise FileNotFoundError(f"DXF not found: {dxf}")

        ai_pipeline_dir = Path(settings.AI_PIPELINE_DIR).resolve()
        # 폴더 표준화 (2026-05-16): v22 → baseline
        run_py = ai_pipeline_dir / "baseline" / "run.py"
        if not run_py.exists():
            raise RuntimeError(
                f"baseline (v22) pipeline run.py not found at {run_py}. "
                "settings.AI_PIPELINE_DIR 또는 baseline 디렉토리 확인 필요."
            )

        # AI venv (pid 와 공유)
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
            logger.warning("[v22] AI venv not found, falling back to sys.executable")
            python_bin = Path(sys.executable)

        env = os.environ.copy()
        models_dir = Path(
            env.get("EXEC_V3_MODELS_DIR") or env.get("AI_MODELS_DIR") or (ai_root / "models")
        )
        env["EXEC_V3_MODELS_DIR"] = str(models_dir)
        if weights is not None:
            weights_path = Path(weights).resolve()
        else:
            weights_path = models_dir / self.weights_filename
        if not weights_path.exists():
            raise FileNotFoundError(f"v22 weights missing: {weights_path}")

        run_name = "backend_run"
        cmd = [
            str(python_bin), str(run_py),
            "--dxf", str(dxf),
            "--name", run_name,
            "--out-root", str(out_dir.resolve()),
            "--weights", str(weights_path),
        ]
        if device is not None:
            cmd.extend(["--device", device])

        logger.info("[v22] subprocess: %s", " ".join(cmd))

        proc = subprocess.Popen(
            cmd, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )

        log_lines: list[str] = []
        assert proc.stdout is not None
        seen_stages: set[str] = set()
        for line in proc.stdout:
            log_lines.append(line.rstrip())
            m = _STAGE_START_RE.match(line.strip())
            if m and m.group(1) not in seen_stages:
                seen_stages.add(m.group(1))
                pct = progress_offset + int(50 * progress_span / 100)
                if progress_cb:
                    progress_cb(pct, m.group(1))

        rc = proc.wait()
        if rc != 0:
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"v22 pipeline failed (rc={rc}):\n{tail}")

        # graph.json (ai_graph_schema 준수) → backend.json (구버전) → ai.json 순으로 탐색.
        out_subdir = out_dir / run_name
        result_path = None
        for candidate in ("graph.json", "backend.json", "ai.json"):
            p = out_subdir / candidate
            if p.exists():
                result_path = p
                break
        if result_path is None:
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"v22 pipeline wrote no output at {out_subdir}:\n{tail}")

        import json
        graph = json.loads(result_path.read_text(encoding="utf-8-sig"))

        # baseline 의 graph.json edges 는 pipe geometry 만 담음 (direct endpoint 매칭
        # 7/126 수준 = 5%). 진짜 symbol↔symbol 연결은 ai.json 의 `connections` 에
        # hyperedge 형태로 보관됨 (rule="dxf_graph_reach" — group 통한 도달성).
        # FE 가 그래프를 그리려면 양쪽 다 필요 → connections 를 edges 로 변환해 보강.
        # graph.json 의 pipe edges 는 그대로 두고, connections 는 별도 prefix 로 추가.
        ai_path = result_path.with_name("ai.json") if result_path.name != "ai.json" else result_path
        if ai_path.exists() and ai_path != result_path:
            try:
                ai = json.loads(ai_path.read_text(encoding="utf-8-sig"))
            except Exception:
                ai = None
            if ai and ai.get("connections"):
                graph.setdefault("edges", [])
                for idx, c in enumerate(ai["connections"]):
                    a, b = c.get("a"), c.get("b")
                    if not a or not b:
                        continue
                    # id 누락/중복 방지: ai.json connection id 가 비어 있거나 같은 값을
                    # 여러 번 쓰는 경우가 있어 enumerate idx 로 fallback.
                    cid = c.get("id") or f"idx{idx:04d}"
                    graph["edges"].append({
                        "edge_id": f"C_{cid}",  # R_xxxx → C_R_xxxx 로 prefix
                        "from_node": a,
                        "to_node": b,
                        "polyline_px": [],   # geometry 없음 (FE 가 직선)
                        "status": "connected_via_group",
                        "pipe_group_id": c.get("pipe_group_id"),
                        "via_pipe_count": c.get("via_pipe_count"),
                        "via_pipes": c.get("via_pipes"),
                        "type": "symbol_link",
                    })

        # AI 측 graph.json → DiagramScene contract (schema_version 0.4). precision 과 동일 양식.
        result = normalize_to_backend_schema(graph, self.name)
        result.setdefault("_meta", {}).update({
            "engine": self.name,
            "model": weights_path.stem,
            "device": device,
            "result_path": str(result_path),
        })
        return result
