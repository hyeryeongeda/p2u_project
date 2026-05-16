# AI/pipeline — 트랙별 추론 파이프라인

backend (`backend/api/ml/engines/`) 가 호출하는 트랙별 추론 코드 모음.

## 폴더 구조 (2026-05-16 표준화)

```
AI/pipeline/
├── README.md
├── __init__.py
├── overlays/                ← 산출물 디렉토리
│
│   ── precision (= pid) ── 운영 디폴트, 평탄 구조 그대로 ──
├── config.py                ← exec_v3 설정
├── run.py                   ← exec_v3 entry (DXF → graph.json)
├── run_legacy.py            ← v7 호환 entry (보존)
├── stages/                  ← a~g (운영) + m01~m07 (legacy)
├── lib/                     ← classify / common / pipe / render / text
│
├── baseline/   ← 옛 v22 (m1~m12 + core), 폴더만 rename
├── robust/     ← 옛 v23 (m1~m7 + core + extract.py + vec_clf.py), 폴더만 rename
├── strict/     ← 옛 yh (pid_pipeline/m1~m11 + web/services), 폴더만 rename
└── omni/       ← multi-input — backend in-process (README 만)
```

## 트랙 ↔ backend 엔진 매핑

| 폴더 | backend 엔진 | 사용자 표시 이름 | 입력 |
|---|---|---|---|
| `./` (평탄) | `engines/pid.py` | **precision** | DXF, DWG |
| `baseline/` | `engines/v22_overfit.py` | **baseline** | DXF, DWG |
| `robust/` | `engines/v23_ood.py` | **robust** | DXF, DWG |
| `strict/` | `engines/yh.py` | **strict** | DXF, DWG |
| `omni/` (in-process) | `engines/omni.py` | **omni** | DXF, DWG, PDF, PNG, JPG, TIFF |

## 비대칭 설계 (의도)

- **precision (pid) 만 평탄 구조** — 운영 디폴트라 안전성 최우선. sub-package 화 시 `config.py` 의 `GS_AI = HERE.parent` 등 sys.path 의존성으로 깨질 위험 → 평탄 그대로.
- **baseline / robust / strict 는 각자 sub-package** — 자체 `m_X/__init__.py` 또는 `pid_pipeline/m_X/` 패턴.
- **omni 는 in-process** — backend worker 안에서 직접 실행. subprocess 미사용.

## 공통 CLI 인터페이스 (baseline / robust / strict / precision)

`{engine}/run.py` 또는 평탄 `run.py` 가 받는 표준 인자:
- `--dxf <path>` 또는 `--input <path>`
- `--out-root <path>`, `--name <str>`
- `--device cuda:0|cpu`
- (선택) `--weights <path>`
- (선택) `--skip <stage>` (debugging)

## 출력 위치

```
{out-root}/{name}/graph.json                  # robust, strict, precision (07_final/graph.json)
{out-root}/{name}/ai.json + backend.json      # baseline (일부)
```

## backend 호출 패턴

```python
# precision (평탄)
cmd = [str(python_bin), str(ai_pipeline_dir / "run.py"), ...]

# baseline / robust / strict (sub-dir)
cmd = [str(python_bin), str(ai_pipeline_dir / "<folder>" / "run.py"), ...]

# omni (in-process)
from ml.engines.omni import OmniEngine
OmniEngine().run(prepared_input, out_dir, ...)
```

## 모델 weight 위치 (`AI/models/`)

```
AI/models/
├── symbol_detect_v9.pt              ┐
├── symbol_essential_v2_yolov8x.pt   │ precision (pid)
├── cls_v3_valve_binary.pt           │
├── cls_v5_fine.pt                   ┘
├── v22_overfit_v2.pt                  baseline
├── v23_kfold_f{1,2,3}.pt            ┐
├── vec_clf_phase3.pt                ┘ robust + omni
├── v25_kfold_fold2_best.pt            omni PDF 업그레이드 후보 (MJ 신규 best)
└── v2_best.pt                         strict AI fallback (옵션)
```

env vars (docker-compose.yml worker):
- `AI_PIPELINE_DIR=/opt/ai/pipeline`
- `AI_MODELS_DIR=/opt/ai/models`
- `EXEC_V3_DETECT_WEIGHTS`, `EXEC_V3_VALVE_BIN_WEIGHTS`, `EXEC_V3_FINE_WEIGHTS` (precision 전용)

## 변경 이력

### 2026-05-16: 폴더명 표준화
- `v22 → baseline`, `v23 → robust`, `yh → strict`. `omni/` 신규.
- 내부 코드 변경 최소:
  - `baseline/run.py` 의 `from v22.m12_orchestrator` → `from baseline.m12_orchestrator` (1줄)
  - `robust/run.py` 의 `from v23.m7_orchestrator` → `from robust.m7_orchestrator` (1줄)
  - `strict/` 내부 코드는 폴더명에 안 의존 → 0 변경
  - `precision (pid)` 은 평탄 구조 그대로 → 0 변경
- backend `engines/v22_overfit.py`, `v23_ood.py`, `yh.py` 의 subprocess path 갱신.
- backend `engines/pid.py`, `omni.py` 는 변경 없음.

## 트랙별 자세한 명세

| 트랙 | README |
|---|---|
| precision | (현재 디렉토리, `run.py` 첫 docstring) |
| baseline  | `baseline/README.md` |
| robust    | `robust/README.md` |
| strict    | `strict/README.md` |
| omni      | `omni/README.md` |
