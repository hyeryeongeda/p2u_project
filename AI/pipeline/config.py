"""exec_v3 — 모든 단계의 path / hyperparameter 한 곳.

외부 의존 (env var override 가능):
- EXEC_V3_MODELS_DIR : 모델 .pt 가 있는 디렉토리 (default: $GS_AI/models/yolo)
- EXEC_V3_QWEN_DIR   : Qwen VLM 디렉토리 (default: $GS_AI/models/qwen3.6-27b)

DXF 입력은 run.py 의 --dxf 인자로 받음.
모델 weights / 입력 DXF 외 모든 코드 + 사전은 exec_v3/ 안에 self-contained.
"""
from __future__ import annotations

import os
from pathlib import Path


# ── exec_v3 자체 경로 ──────────────────────────
HERE = Path(__file__).resolve().parent
RUNS_DIR = HERE / "runs"

# ── 외부 의존 (env var 가능) ───────────────────
GS_AI = HERE.parent
DEFAULT_MODELS = GS_AI / "models" / "yolo"
DEFAULT_QWEN = GS_AI / "models" / "qwen3.6-27b"

MODELS_DIR = Path(os.environ.get("EXEC_V3_MODELS_DIR", str(DEFAULT_MODELS)))
QWEN_DIR = Path(os.environ.get("EXEC_V3_QWEN_DIR", str(DEFAULT_QWEN)))

# 개별 모델 (env override 가능)
DETECT_WEIGHTS = Path(os.environ.get(
    "EXEC_V3_DETECT_WEIGHTS",
    str(GS_AI / "semes" / "symbol_detect" / "runs" / "detect" / "runs"
        / "symbol_v9_yolov8x_tank" / "weights" / "best.pt"),
))
CLS_ESS_WEIGHTS = MODELS_DIR / "symbol_essential_v2_yolov8x.pt"
# cls_v3 valve binary / cls_v5 fine — 우리 학습 산물. 현재 symbol_classify/runs/ 안에.
# 외부 (또는 사용자 지정) path 로도 OK.
CLS_VALVE_BINARY_WEIGHTS = Path(os.environ.get(
    "EXEC_V3_VALVE_BIN_WEIGHTS",
    str(GS_AI / "semes" / "symbol_classify" / "runs" / "cls_v3_valve_binary_yolov8x" / "weights" / "best.pt"),
))
CLS_FINE_WEIGHTS = Path(os.environ.get(
    "EXEC_V3_FINE_WEIGHTS",
    str(GS_AI / "semes" / "symbol_classify" / "runs" / "cls_v5_fine_yolov8x" / "weights" / "best.pt"),
))

# ── GPU 정책 ─────────────────────────────────
# AI_GPU_DEVICE 환경변수 우선 (backend pid.py 가 subprocess 호출 시 셋팅):
#   미설정       → cuda:0  (이 환경은 GPU 1 개)
#   ""           → cpu     (backend 가 runtime=cpu 일 때)
#   "0","1",...  → cuda:N
_gpu_env = os.environ.get("AI_GPU_DEVICE")
if _gpu_env is None:
    GPU_DEVICE = "cuda:0"
    GPU_INDEX = "0"
elif _gpu_env == "":
    GPU_DEVICE = "cpu"
    GPU_INDEX = ""
else:
    GPU_DEVICE = f"cuda:{_gpu_env}"
    GPU_INDEX = _gpu_env

# ── Stage hyperparameters ─────────────────────
# A Render
RENDER_TARGET_HEIGHT_IN = 40.0
RENDER_DPI = 200
# B Detection
DETECT_CONF = 0.25
DETECT_IOU = 0.45
DETECT_IMGSZ = 1024
DETECT_OVERLAP = 256
# C Text — 외부 사전만, 별도 hyperparam 없음
# D Text Match
MATCH_MAX_DIST = 200.0
MATCH_CATEGORY_FILTER = {"TAG", "SPEC", "UNKNOWN"}
MATCH_CARDINALITY = {"TAG": 1}
# Direction weights (P3 directional)
MATCH_DIRECTION_WEIGHTS = {"up": 1.0, "side": 1.2, "down": 1.8}
# E Pipe
PIPE_ASSOC_TOL = 50.0
PIPE_TEXT_MAX_DIST = 60.0     # Phase 1 적용된 값
PIPE_UNION_EPS_ENDPOINT = 10.0
PIPE_UNION_T_THR = 8.0
PIPE_UNION_OPEN_END_EPS = 25.0
PIPE_UNION_OPEN_END_ANGLE = 30.0
# F Classify
CLS_IMGSZ = 224
CLS_PADDING = 0.1
REDISTRIBUTE_MAX_DIST = 250.0
ABSORB_MAX_DIST = 350.0

# VLM (optional)
SKIP_VLM_DEFAULT = False
VLM_MAX_CALLS_PER_DXF = 100
