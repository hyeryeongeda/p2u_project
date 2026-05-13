"""PID 엔진 — AI pipeline (DXF vector pipeline, exec_v3 이식) 래퍼.

DXF entity 를 직접 읽어 (vector layer) symbol/pipe/text 를 추출하므로 raster
PDF 는 의미가 없다. 따라서 입력은 DXF 또는 DWG (→DXF) 만 허용.

격리 정책:
    AI pipeline 의 의존성 (ezdxf, ultralytics, paddle ...) 이 backend 의 의존성과
    충돌 가능 + AI pipeline 은 자체 sys.path 부트스트랩을 가지므로 in-process import 시
    side-effect 가 큼 → **subprocess** 로 격리. AI/pipeline/run.py 를 그대로 호출하고
    stdout 의 stage marker (`── [A_render] 시작 ──` 형식) 를 파싱해 progress 갱신.

산출물:
    {out_dir}/{name}/07_final/graph.json    — g_export 단일 출력
    → frontend 의 AiGraphResultDto 와 1:1 매칭이라 schema 변환 없이 _meta 만 부착.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .base import InferenceEngine, ProgressCb, UnsupportedInputFormat

logger = logging.getLogger(__name__)


# pipeline 의 stage 진행률 분배 — 합계 100 (퍼센트 단위).
# m04 (text_match) 은 VLM off 면 짧음 — 작게. m02 detect / m05 pipe_filter / m06 pipe_assoc 가 무거운 편.
# 진행률은 호출 측 progress_span 으로 normalize 되므로 합이 정확히 100 이 아니어도 동작.
STAGE_WEIGHTS: dict[str, int] = {
    # exec_v3 7-stage. 합 100, progress_span (5~95) 안에 들어감. 시간 비율은 시연 후 보정 권장.
    "A_render":        5,
    "B_detect":       22,
    "C_text_extract":  8,
    "D_text_match":   10,
    "E_pipe":         25,   # 옛 m05+m06 통합 (filter→snap→chain→assoc→line_text→union)
    "F_classify":     20,   # 4-pass: is_valve → standalone → 재매핑/흡수 → fine
    "G_export":       10,
}

# stdout marker — exec_v3 StageTimer 가 `── [A_render] 시작 ──` 형태 출력.
_STAGE_START_RE = re.compile(r"^──\s*\[(\w+)\]\s*시작\s*──\s*$")

LEGACY_STAGE_WEIGHTS: dict[str, int] = {
    "m01_render":       7,
    "m02_detect":      24,
    "m03_classify":    11,
    "m04_text_match":   9,
    "m05_pipe_filter": 20,
    "m06_pipe_assoc":  20,
    "m07_export":       9,
}
_LEGACY_STAGE_START_RE = re.compile(r"^---\s*(m0\d_\w+)\s*---\s*$")


# ---------- 엔진 ----------

class PIDEngine:
    name = "pid"
    weights_filename = "symbol_detect_v9.pt"
    weights_filenames = (
        weights_filename,
        "symbol_essential_v2_yolov8x.pt",
        "cls_v3_valve_binary.pt",
        "cls_v5_fine.pt",
    )
    required_weights_filenames = weights_filenames
    supported_inputs = {"DXF", "DWG"}

    def supports(self, input_format: str) -> bool:
        return input_format.upper() in self.supported_inputs

    def prepare_input(self, source: Path, input_format: str, work_dir: Path,
                      progress_cb: ProgressCb = None) -> Path:
        """DWG → DXF, DXF 는 그대로. raster 입력 미지원."""
        fmt = input_format.upper()
        if not self.supports(fmt):
            raise UnsupportedInputFormat(self.name, fmt, self.supported_inputs)

        if fmt == "DXF":
            return source

        # DWG → DXF
        from ml.converters import dwg_to_dxf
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
        """DXF → exec_v3 graph dict.

        AI/pipeline/run.py 를 subprocess 로 호출. AI_OUTPUT_DIR 환경변수로 산출물 위치 지정.
        device="cuda:N" → AI_GPU_DEVICE=N 으로 매핑 ("cpu" 면 "" 로 GPU 비활성).
        weights override 시 EXEC_V3_DETECT_WEIGHTS 로 전달.
        """
        from config import settings

        dxf = Path(prepared_input)
        out_dir = Path(out_dir)
        if not dxf.exists():
            raise FileNotFoundError(f"DXF not found: {dxf}")

        ai_pipeline_dir = Path(settings.AI_PIPELINE_DIR).resolve()
        run_py = ai_pipeline_dir / "run.py"
        if not run_py.exists():
            raise RuntimeError(
                f"AI pipeline run.py not found at {run_py}. "
                "settings.AI_PIPELINE_DIR 를 AI/pipeline 폴더 경로로 설정 필요."
            )

        # 격리된 venv 우선 사용 (Dockerfile.worker entrypoint 가 생성).
        # venv 미존재 시 sys.executable fallback — dev 환경에서 worker 외부 실행할 때 동작.
        # Linux/POSIX: .venv/bin/python, Windows: .venv/Scripts/python.exe 둘 다 시도.
        # venv 위치는 AI/pipeline/.venv 가 아닌 AI/.venv (pipeline 의 부모, AI_ROOT) 기준.
        ai_root = ai_pipeline_dir.parent
        python_bin: Path | None = None
        for candidate in (
            ai_root / ".venv" / "bin" / "python",
            ai_root / ".venv" / "Scripts" / "python.exe",
        ):
            if candidate.exists():
                python_bin = candidate
                break
        if python_bin is None:
            logger.warning(
                "[pid] AI venv not found at %s/.venv — falling back to sys.executable. "
                "deps (ultralytics, ezdxf 등) 가 worker venv 에 없으면 ImportError.",
                ai_root,
            )
            python_bin = Path(sys.executable)

        # 환경변수 — pipeline/config.py 의 CFG 가 읽음
        env = os.environ.copy()
        env["AI_OUTPUT_DIR"] = str(out_dir.resolve())
        if weights is not None:
            env["EXEC_V3_DETECT_WEIGHTS"] = str(Path(weights).resolve())
        if device is not None:
            # "cuda:0" → "0", "cpu" → ""
            if device.startswith("cuda:"):
                env["AI_GPU_DEVICE"] = device.split(":", 1)[1]
            elif device == "cpu":
                env["AI_GPU_DEVICE"] = ""

        run_name = "backend_run"  # out_dir 안에 고정 이름. 이전 산출물 덮어씀.
        # exec_v3 run.py 는 --out-root 를 받음. AI_OUTPUT_DIR env 는 안 봐서 명시 필요.
        # 산출 경로: <out_dir>/<run_name>/07_final/graph.json
        cmd = [
            str(python_bin), str(run_py),
            "--dxf", str(dxf),
            "--name", run_name,
            "--out-root", str(out_dir.resolve()),
        ]
        # opts → CLI flag pass-through. 공백 구분 dict 형태.
        for k, v in (opts or {}).items():
            if v is None or v is False:
                continue
            cli_key = "--" + k.replace("_", "-")
            if v is True:
                cmd.append(cli_key)
            else:
                cmd.extend([cli_key, str(v)])

        logger.info("[pid] subprocess: %s", " ".join(cmd))

        # 진행률 추적 — stage marker 파싱.
        # total 은 progress_span 으로 normalize 되므로 100 이든 다른 값이든 동작.
        elapsed = 0
        total = sum(STAGE_WEIGHTS.values())
        assert total > 0, "STAGE_WEIGHTS 가 비어있거나 음수 합"
        seen_stages: set[str] = set()

        def _emit(stage: str) -> None:
            nonlocal elapsed
            if stage in seen_stages:
                return
            pct = progress_offset + int(elapsed * progress_span / total)
            if progress_cb:
                progress_cb(pct, stage)
            logger.info("[%s] start (progress=%d%%)", stage, pct)
            elapsed += STAGE_WEIGHTS.get(stage, 0)
            seen_stages.add(stage)

        proc = subprocess.Popen(
            cmd, env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        log_lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            log_lines.append(line.rstrip())
            m = _STAGE_START_RE.match(line.strip())
            if m:
                _emit(m.group(1))

        rc = proc.wait()
        if rc != 0:
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"AI pipeline run.py failed (rc={rc}):\n{tail}")

        # graph.json 위치 (exec_v3 g_export 출력)
        graph_path = out_dir / run_name / "07_final" / "graph.json"
        if not graph_path.exists():
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"AI pipeline wrote no graph.json at {graph_path}:\n{tail}")

        graph = json.loads(graph_path.read_text(encoding="utf-8-sig"))

        stats = graph.get("stats") or {}
        abstraction = stats.get("abstraction") or {}
        n_nodes = len(graph.get("nodes", []))
        n_edges = len(graph.get("edges", []))
        n_groups = len(graph.get("groups", []))
        totals = {
            "symbols": n_nodes,
            "edges": n_edges,
            "groups": n_groups,
        }
        if abstraction:
            totals.update({
                "symbols_total": abstraction.get("nodes_total", n_nodes),
                "symbols_essential": abstraction.get("nodes_essential", n_nodes),
                "edges_total": abstraction.get("edges_total", n_edges),
                "edges_stitched": abstraction.get("edges_stitched", n_edges),
            })

        result = dict(graph)
        meta = {
            "engine": self.name,
            "model": Path(self.weights_filename).stem,
            "device": device,
            "line_source": "dxf_vector",
            "totals": totals,
            "graph_path": str(graph_path),
        }
        if abstraction:
            meta["abstraction"] = abstraction
        graph_raw_path = graph_path.with_name("graph_raw.json")
        if graph_raw_path.exists():
            meta["graph_raw_path"] = str(graph_raw_path)
        result["_meta"] = meta
        return result


class PIDV7Engine(PIDEngine):
    """legacy m01~m07 pipeline wrapper for symbol_detect_v7.pt."""

    name = "pid_v7"
    weights_filename = "symbol_detect_v7.pt"
    weights_filenames = (
        weights_filename,
        "symbol_essential_v2_yolov8x.pt",
    )
    required_weights_filenames = weights_filenames

    def run(self, prepared_input: Path, out_dir: Path, *,
            device: str | None = None,
            progress_cb: ProgressCb = None,
            detail_cb: Any = None,
            progress_offset: int = 5,
            progress_span: int = 90,
            weights: Path | None = None,
            **opts: Any) -> dict:
        """DXF → legacy v7 graph dict."""
        from config import settings

        dxf = Path(prepared_input)
        out_dir = Path(out_dir)
        if not dxf.exists():
            raise FileNotFoundError(f"DXF not found: {dxf}")

        ai_pipeline_dir = Path(settings.AI_PIPELINE_DIR).resolve()
        run_py = ai_pipeline_dir / "run_legacy.py"
        if not run_py.exists():
            raise RuntimeError(
                f"AI legacy pipeline run_legacy.py not found at {run_py}. "
                "settings.AI_PIPELINE_DIR 를 AI/pipeline 폴더 경로로 설정 필요."
            )

        ai_root = ai_pipeline_dir.parent
        python_bin: Path | None = None
        for candidate in (
            ai_root / ".venv" / "bin" / "python",
            ai_root / ".venv" / "Scripts" / "python.exe",
        ):
            if candidate.exists():
                python_bin = candidate
                break
        if python_bin is None:
            logger.warning(
                "[pid_v7] AI venv not found at %s/.venv — falling back to sys.executable.",
                ai_root,
            )
            python_bin = Path(sys.executable)

        models_dir = Path(os.environ.get("AI_MODELS_DIR", str(settings.PP_WEIGHTS.parent)))
        env = os.environ.copy()
        env["AI_OUTPUT_DIR"] = str(out_dir.resolve())
        env["AI_MODELS_DIR"] = str(models_dir.resolve())
        env["AI_DETECT_WEIGHTS"] = str(
            Path(weights).resolve() if weights is not None
            else (models_dir / self.weights_filename).resolve()
        )
        env["AI_ESS_WEIGHTS"] = str((models_dir / "symbol_essential_v2_yolov8x.pt").resolve())
        if device is not None:
            if device.startswith("cuda:"):
                env["AI_GPU_DEVICE"] = device.split(":", 1)[1]
            elif device == "cpu":
                env["AI_GPU_DEVICE"] = ""

        run_name = "backend_run"
        cmd = [
            str(python_bin), str(run_py),
            "--dxf", str(dxf),
            "--name", run_name,
            "--out-root", str(out_dir.resolve()),
        ]
        for k, v in (opts or {}).items():
            if v is None or v is False:
                continue
            cli_key = "--" + k.replace("_", "-")
            if v is True:
                cmd.append(cli_key)
            else:
                cmd.extend([cli_key, str(v)])

        logger.info("[pid_v7] subprocess: %s", " ".join(cmd))

        elapsed = 0
        total = sum(LEGACY_STAGE_WEIGHTS.values())
        assert total > 0, "LEGACY_STAGE_WEIGHTS 가 비어있거나 음수 합"
        seen_stages: set[str] = set()

        def _emit(stage: str) -> None:
            nonlocal elapsed
            if stage in seen_stages:
                return
            pct = progress_offset + int(elapsed * progress_span / total)
            if progress_cb:
                progress_cb(pct, stage)
            logger.info("[%s] start (progress=%d%%)", stage, pct)
            elapsed += LEGACY_STAGE_WEIGHTS.get(stage, 0)
            seen_stages.add(stage)

        proc = subprocess.Popen(
            cmd, env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        log_lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            log_lines.append(line.rstrip())
            m = _LEGACY_STAGE_START_RE.match(line.strip())
            if m:
                _emit(m.group(1))

        rc = proc.wait()
        if rc != 0:
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"AI legacy pipeline run_legacy.py failed (rc={rc}):\n{tail}")

        graph_path = out_dir / run_name / "07_graph" / "graph.json"
        if not graph_path.exists():
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"AI legacy pipeline wrote no graph.json at {graph_path}:\n{tail}")

        graph = json.loads(graph_path.read_text(encoding="utf-8-sig"))
        n_nodes = len(graph.get("nodes", []))
        n_edges = len(graph.get("edges", []))
        n_groups = len(graph.get("groups", []))

        result = dict(graph)
        result["_meta"] = {
            "engine": self.name,
            "model": Path(self.weights_filename).stem,
            "device": device,
            "line_source": "dxf_vector",
            "totals": {"symbols": n_nodes, "edges": n_edges, "groups": n_groups},
            "graph_path": str(graph_path),
        }
        return result
