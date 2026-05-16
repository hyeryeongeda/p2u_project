# AI/pipeline — 트랙별 추론 파이프라인

backend (`backend/api/ml/engines/`) 가 호출하는 트랙별 추론 코드 모음.

## 폴더 구조

```
AI/pipeline/
├── README.md
├── __init__.py
│
├── precision/   ← exec_v3, 운영 default (DXF/DWG)
│   ├── run.py   ← entry point
│   ├── config.py
│   ├── stages/  ← a_render ~ g_export
│   └── lib/     ← render / pipe / text / classify
├── baseline/    ← v22 (DXF/DWG)
├── robust/      ← v23 (DXF/DWG)
├── strict/      ← yh (DXF/DWG)
└── omni/        ← multi-input — backend in-process (README 만)
```

## 트랙 ↔ backend 엔진 매핑

| 폴더 | backend 엔진 | 사용자 표시 이름 | 입력 |
|---|---|---|---|
| `precision/` | `engines/pid.py` | **precision** | DXF, DWG |
| `baseline/` | `engines/v22_overfit.py` | **baseline** | DXF, DWG |
| `robust/` | `engines/v23_ood.py` | **robust** | DXF, DWG |
| `strict/` | `engines/yh.py` | **strict** | DXF, DWG |
| `omni/` (in-process) | `engines/omni.py` | **omni** | DXF, DWG, PDF, PNG, JPG, TIFF |

## 설계 원칙

- **모든 엔진 self-contained** — 각 폴더가 자신의 stages + lib 를 모두 보유. 폴더 간 import 없음.
- **omni 만 in-process** — backend worker 안에서 직접 실행. subprocess 미사용 (설계 근거: `omni/README.md` 참조).

## 공통 CLI 인터페이스 (precision / baseline / robust / strict)

`{engine}/run.py` 가 받는 표준 인자:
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
# precision / baseline / robust / strict — 모두 동일 패턴
cmd = [str(python_bin), str(ai_pipeline_dir / "<engine>" / "run.py"), ...]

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

### 2026-05-16: precision self-contained 구조 전환
- precision 을 pipeline/ 평탄 구조 → `pipeline/precision/` 서브폴더로 이동.
- `pipeline/precision/lib/legacy/` (v7 코드 사본) + `run_legacy.py` + `stages/m01~m07` 전면 삭제.
- `config.py` 에서 legacy 관련 심볼 (`_bootstrap_legacy_lib_paths`, `CFG`, `LEGACY_*`) 제거.
- backend 엔진 ID 통일: `pid→precision`, `v22→baseline`, `v23→robust`, `yh→strict`.

### 2026-05-16: 폴더명 표준화
- `v22 → baseline`, `v23 → robust`, `yh → strict`. `omni/` 신규.

## 트랙별 자세한 명세

| 트랙 | README |
|---|---|
| precision | `precision/run.py` docstring + `AI/README.md` |
| baseline  | `baseline/README.md` |
| robust    | `robust/README.md` |
| strict    | `strict/README.md` |
| omni      | `omni/README.md` |
