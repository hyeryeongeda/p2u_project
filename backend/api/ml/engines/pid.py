"""PID 엔진 — AI pipeline (DXF vector pipeline) 래퍼.

DXF entity 를 직접 읽어 (vector layer) symbol/pipe/text 를 추출하므로 raster
PDF 는 의미가 없다. 따라서 입력은 DXF 또는 DWG (→DXF) 만 허용.

격리 정책:
    AI pipeline 의 의존성 (ezdxf, ultralytics, paddle ...) 이 backend 의 의존성과
    충돌 가능 + AI pipeline 은 자체 sys.path 부트스트랩을 가지므로 in-process import 시
    side-effect 가 큼 → **subprocess** 로 격리. AI/pipeline/run.py 를 그대로 호출하고
    stdout 의 stage marker (`--- m01_render ---`, `--- m01_render done ...`) 를
    파싱해 progress 갱신.

산출물:
    {out_dir}/{name}/07_graph/graph.json    — pipeline m07 산출 (원본 schema)
    → 본 엔진이 in-memory 로 backend.json schema 변환 후 반환.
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
    "m01_render":       7,
    "m02_detect":      24,
    "m03_classify":    11,
    "m04_text_match":   9,
    "m05_pipe_filter": 20,
    "m06_pipe_assoc":  20,
    "m07_export":       9,
}

# stdout marker — run.py 가 각 stage 시작 시 `--- m01_render ---`, 끝에 ` done (X.Xs)` 출력.
_STAGE_START_RE    = re.compile(r"^---\s*(m0\d_\w+)\s*---\s*$")
_STAGE_DONE_RE     = re.compile(r"^---\s*(m0\d_\w+)\s+done\s*\(([^)]+)\)")
# 스테이지 내부 세부 진행: `[m02_detect] tile 3/12`, `[m05_pipe_filter] masking 6/60`, `[m06_pipe_assoc] pipe_status 3/30`
_SUB_PROGRESS_RE   = re.compile(r"^\[(m0\d_\w+)\]\s+(?:tile|masking|pipe_status)\s+(\d+)/(\d+)$")


# ---------- graph.json → backend.json 변환 ----------

CATEGORY_MAP = {
    "VALVE":      "valve",
    "FITTING":    "fitting",
    "INSTRUMENT": "instrument",
    "ALARM":      "instrument",   # backend 에 alarm type 없음
    "EQUIPMENT":  "equipment",
    "TANK":       "equipment",    # backend 에 tank type 없음
    "OTHER":      "annotation",
}
DEFAULT_TYPE = "annotation"


def _sym_idx(node_ref: str | None) -> int | None:
    if node_ref is None:
        return None
    return int(node_ref.split("_", 1)[1])


def _convert_graph(graph: dict, *, keep_dangling: bool = False) -> dict:
    w, h = graph["image_size_px"]

    nodes_out = []
    for n in graph["nodes"]:
        idx = _sym_idx(n["node_id"])
        x1, y1, x2, y2 = n["bbox_px"]
        category = (n.get("category") or "").upper()
        cls_raw = n.get("class_name") or n.get("block_name") or ""
        import re as _re
        nodes_out.append({
            "id": f"S_{idx:04d}",
            "type": "symbol",
            "category": CATEGORY_MAP.get(category, DEFAULT_TYPE).upper(),
            "symbol_type": _re.sub(r"[\s\-]+", "_", cls_raw).upper() if cls_raw else category or "UNKNOWN",
            "class_name": cls_raw,
            "tag": n.get("tag", "") or "",
            "x": x1,
            "y": y1,
            "width": x2 - x1,
            "height": y2 - y1,
            "rotation": 0,
            "confidence": round(float(n.get("confidence") or n.get("conf") or 0.0), 4),
        })

    edges_out = []
    next_idx = 0
    for e in graph["edges"]:
        f = _sym_idx(e.get("from_node"))
        t = _sym_idx(e.get("to_node"))
        if not keep_dangling and (f is None or t is None):
            continue
        polyline = e["polyline_px"]
        segs = [
            {"x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1]}
            for p1, p2 in zip(polyline, polyline[1:])
        ]
        edges_out.append({
            "id": f"E_{next_idx:04d}",
            "from": f"S_{f:04d}" if f is not None else None,
            "to":   f"S_{t:04d}" if t is not None else None,
            "pipe_segments": segs,
            "direction": "undirected",
        })
        next_idx += 1

    return {
        "schema_version": "0.4",
        "scene": {"width": w, "height": h},
        "nodes": nodes_out,
        "edges": edges_out,
    }


# ---------- 엔진 ----------

class PIDEngine:
    name = "pid"
    weights_filename = "symbol_detect_v7.pt"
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
        """DXF → backend.json dict.

        AI/pipeline/run.py 를 subprocess 로 호출. AI_OUTPUT_DIR 환경변수로 산출물 위치 지정.
        device="cuda:N" → AI_GPU_DEVICE=N 으로 매핑 ("cpu" 면 "" 로 GPU 비활성).
        weights override 시 AI_DETECT_WEIGHTS 로 전달.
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
            env["AI_DETECT_WEIGHTS"] = str(Path(weights).resolve())
        if device is not None:
            # "cuda:0" → "0", "cpu" → ""
            if device.startswith("cuda:"):
                env["AI_GPU_DEVICE"] = device.split(":", 1)[1]
            elif device == "cpu":
                env["AI_GPU_DEVICE"] = ""

        run_name = "backend_run"  # out_dir 안에 고정 이름. 이전 산출물 덮어씀.
        cmd = [
            str(python_bin), str(run_py),
            "--dxf", str(dxf),
            "--name", run_name,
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
        current_stage: dict = {"name": None, "elapsed_before": 0}

        def _emit(stage: str) -> None:
            nonlocal elapsed
            if stage in seen_stages:
                return
            pct = progress_offset + int(elapsed * progress_span / total)
            if progress_cb:
                progress_cb(pct, stage)
            logger.info("[%s] start (progress=%d%%)", stage, pct)
            current_stage["name"] = stage
            current_stage["elapsed_before"] = elapsed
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
            line_stripped = line.rstrip()
            log_lines.append(line_stripped)

            if line_stripped:
                logger.debug("[pid] %s", line_stripped)

            m = _STAGE_START_RE.match(line.strip())
            if m:
                _emit(m.group(1))
                continue

            md = _STAGE_DONE_RE.match(line.strip())
            if md:
                logger.info("[pid] %s done (%s)", md.group(1), md.group(2))
                continue

            ms = _SUB_PROGRESS_RE.match(line.strip())
            if ms:
                sname, cur, tot = ms.group(1), int(ms.group(2)), int(ms.group(3))
                logger.info("[pid] %s %d/%d", sname, cur, tot)
                if detail_cb:
                    detail_cb(sname, cur, tot)
                if progress_cb and tot > 0 and sname == current_stage["name"]:
                    eb = current_stage["elapsed_before"]
                    sw = STAGE_WEIGHTS.get(sname, 0)
                    sub_pct = progress_offset + int(
                        (eb + cur / tot * sw) * progress_span / total
                    )
                    progress_cb(sub_pct, sname)

        rc = proc.wait()
        if rc != 0:
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"AI pipeline run.py failed (rc={rc}):\n{tail}")

        # graph.json 위치
        graph_path = out_dir / run_name / "07_graph" / "graph.json"
        if not graph_path.exists():
            tail = "\n".join(log_lines[-40:])
            raise RuntimeError(f"AI pipeline wrote no graph.json at {graph_path}:\n{tail}")

        graph = json.loads(graph_path.read_text(encoding="utf-8-sig"))
        backend = _convert_graph(graph, keep_dangling=False)

        # 디버깅용 메타
        n_nodes = len(graph.get("nodes", []))
        n_edges_in = len(graph.get("edges", []))
        n_edges_out = len(backend["edges"])
        backend["_meta"] = {
            "engine": self.name,
            "model": Path(self.weights_filename).stem,   # "symbol_detect_v7"
            "device": device,
            "line_source": "dxf_vector",                  # AI pipeline 은 항상 vector
            "dxf_bbox": graph.get("dxf_bbox"),           # overlay 뷰포트 정합용
            "totals": {
                "symbols": n_nodes,
                "edges_input": n_edges_in,
                "edges_output": n_edges_out,
                "edges_dropped_dangling": n_edges_in - n_edges_out,
            },
            "graph_path": str(graph_path),               # 원본 graph.json (디버깅용 보존)
        }
        return backend
