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
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from utils.graph_normalize import normalize_to_backend_schema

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

def _as_abs(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _models_dir(ai_root: Path, env: dict[str, str]) -> Path:
    """Resolve the model directory exactly as AI/pipeline/config.py will."""
    return _as_abs(
        env.get("EXEC_V3_MODELS_DIR")
        or env.get("AI_MODELS_DIR")
        or (ai_root / "models")
    )


def _ensure_weight_files(paths: dict[str, Path], *, engine_name: str) -> None:
    missing = {name: path for name, path in paths.items() if not path.exists()}
    if not missing:
        return

    details = ", ".join(f"{name}={path}" for name, path in missing.items())
    raise FileNotFoundError(
        f"{engine_name} required weight file(s) missing: {details}. "
        "Mount/copy the trained .pt files into AI/models (container: /opt/ai/models) "
        "or set the matching *_WEIGHTS environment variables."
    )


def _load_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        logger.exception("failed to read json metadata: %s", path)
        return {}



# ---------- 엔진 ----------

class PIDEngine:
    name = "precision"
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

        from ml.converters import dwg_to_dxf

        if fmt == "DXF":
            work_dir.mkdir(parents=True, exist_ok=True)
            prepared = work_dir / source.name
            if source.resolve() != prepared.resolve():
                shutil.copy2(source, prepared)
            if progress_cb:
                progress_cb(3, "prepare_dxf")
            return dwg_to_dxf.validate_or_repair_dxf(prepared)

        # DWG → DXF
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

        dxf = Path(prepared_input).expanduser().resolve()
        out_dir = Path(out_dir)
        if not dxf.exists():
            raise FileNotFoundError(f"DXF not found: {dxf}")

        ai_pipeline_dir = Path(settings.AI_PIPELINE_DIR).resolve()
        run_py = ai_pipeline_dir / "precision" / "run.py"
        if not run_py.exists():
            raise RuntimeError(
                f"precision (exec_v3) pipeline run.py not found at {run_py}. "
                "settings.AI_PIPELINE_DIR 를 AI/pipeline 폴더 경로로 설정 필요."
            )

        # 격리된 venv 우선 사용 (Dockerfile.worker entrypoint 가 생성).
        # venv 미존재 시 sys.executable fallback — dev 환경에서 worker 외부 실행할 때 동작.
        # Linux/POSIX: .venv/bin/python, Windows: .venv/Scripts/python.exe 둘 다 시도.
        # venv 위치는 AI/pipeline/.venv 가 아닌 AI/.venv (pipeline 의 부모, AI_ROOT) 기준.
        ai_root = ai_pipeline_dir.parent
        python_bin: Path | None = None
        python_candidates: list[Path] = []
        if os.environ.get("AI_VENV_PYTHON"):
            python_candidates.append(Path(os.environ["AI_VENV_PYTHON"]))
        if os.environ.get("AI_VENV_DIR"):
            env_venv = Path(os.environ["AI_VENV_DIR"])
            python_candidates.extend([
                env_venv / "bin" / "python",
                env_venv / "Scripts" / "python.exe",
            ])
        python_candidates.extend([
            ai_root / ".venv" / "bin" / "python",
            ai_root / ".venv" / "Scripts" / "python.exe",
            Path("/opt/ai_venv/bin/python"),
        ])
        for candidate in python_candidates:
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
        models_dir = _models_dir(ai_root, env)
        env["EXEC_V3_MODELS_DIR"] = str(models_dir)
        if weights is not None:
            env["EXEC_V3_DETECT_WEIGHTS"] = str(Path(weights).resolve())
        detect_weights = _as_abs(
            env.get("EXEC_V3_DETECT_WEIGHTS")
            or (models_dir / self.weights_filename)
        )
        env["EXEC_V3_DETECT_WEIGHTS"] = str(detect_weights)
        valve_bin_weights = _as_abs(
            env.get("EXEC_V3_VALVE_BIN_WEIGHTS")
            or (models_dir / "cls_v3_valve_binary.pt")
        )
        fine_weights = _as_abs(
            env.get("EXEC_V3_FINE_WEIGHTS")
            or (models_dir / "cls_v5_fine.pt")
        )
        env["EXEC_V3_VALVE_BIN_WEIGHTS"] = str(valve_bin_weights)
        env["EXEC_V3_FINE_WEIGHTS"] = str(fine_weights)
        _ensure_weight_files(
            {
                self.weights_filename: detect_weights,
                "symbol_essential_v2_yolov8x.pt": models_dir / "symbol_essential_v2_yolov8x.pt",
                "cls_v3_valve_binary.pt": valve_bin_weights,
                "cls_v5_fine.pt": fine_weights,
            },
            engine_name=self.name,
        )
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
            encoding="utf-8",
            errors="replace",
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

        # graph.json 위치 (exec_v3 g_export 출력).
        # graph.json 은 essential-only 추상화 + edge stitch 거친 결과인데, 우리 환경에서
        # stitch 가 불완전해 edge 의 from_node/to_node 가 대량 None 으로 남는 사고가
        # 확인됨 (101 edges 중 99개 dangling). graph_raw.json (raw 98 nodes + 118 edges)
        # 가 옆에 있으면 그쪽을 우선 사용 — frontend 가 어차피 essential 필드로 ghost
        # 노드 필터링 가능 (`node.essential == True`).
        final_dir = out_dir / run_name / "07_final"
        graph_raw_path = final_dir / "graph_raw.json"
        graph_path = final_dir / "graph.json"
        chosen = graph_raw_path if graph_raw_path.exists() else graph_path
        if not chosen.exists():
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"AI pipeline wrote no graph json at {final_dir}:\n{tail}")

        graph = json.loads(chosen.read_text(encoding="utf-8-sig"))
        render_meta = _load_json_if_exists(out_dir / run_name / "01_render" / "meta_color.json")
        result = normalize_to_backend_schema(graph, self.name, render_meta)

        stats = result.get("stats") or {}
        abstraction = stats.get("abstraction") or {}
        n_nodes = len(result.get("nodes", []))
        n_edges = len(result.get("edges", []))
        n_groups = len(result.get("groups", []))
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

        meta = {
            "engine": self.name,
            "model": detect_weights.stem,
            "device": device,
            "line_source": "dxf_vector",
            "totals": totals,
            "graph_path": str(graph_path),
        }
        if render_meta.get("dxf_bbox"):
            meta["dxf_bbox"] = render_meta["dxf_bbox"]
        if abstraction:
            meta["abstraction"] = abstraction
        graph_raw_path = graph_path.with_name("graph_raw.json")
        if graph_raw_path.exists():
            meta["graph_raw_path"] = str(graph_raw_path)
        result["_meta"] = meta
        return result
