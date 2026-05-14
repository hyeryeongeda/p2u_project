# AI/pipeline — 트랙별 추론 파이프라인

backend (`backend/api/ml/engines/`) 가 subprocess 로 호출하는 트랙별 추론 코드 모음.

## 트랙별 현재 상태

| 디렉토리 | 트랙 | 입력 포맷 | 구조 | 상태 |
|---|---|---|---|---|
| `./` (run.py, stages/, lib/, config.py) | **pid** | DXF | 평탄 stages (a_render~g_export + m01~m07) | ✅ 동작 (운영 디폴트, 검증된 형태) |
| `v22/` | **v22** | DXF | ✓ yh-style 정식 패키지 (m1~m12 + core) | ✅ import 검증 완료 |
| `v23/` | **v23** | DXF / PDF / PNG | ✓ yh-style 정식 패키지 (m1~m7 + core) | ✅ import 검증 완료 |
| `yh/` | **yh** | DXF | ✓ yh 원본 패키지 (pid_pipeline/m1~m11 + web/services) | ✅ 활성 (build_hybrid_structure_from_dxf 호출) |

## 패턴 차이 (의도된 비대칭)

- **pid 만 평탄 구조**: stages/ 디렉토리에 stage 파일이 평탄 배치. **운영 디폴트라 안전성 최우선** — sub-package 화 시 sys.path 의존성 (config.py `GS_AI = HERE.parent`, run.py `HERE.parent`) 으로 깨질 위험 큼. 사용자 결정 (안전 우선) 에 따라 그대로 유지.
- **v22/v23/yh 는 sub-package**: 각 stage 가 `m_X/__init__.py` 형태. yh 의 원본 패턴.

운영상으론 셋 다 동일하게 동작 (stage marker stdout, subprocess 호출). 패턴 차이는 코드 구조만 영향.

## 공통 CLI 인터페이스

모든 트랙의 `run.py` 가 표준 인자:
- `--dxf <path>` 또는 `--input <path>` — 입력 파일
- `--out-root <path>` — 출력 루트
- `--name <str>` — 실행 이름 (출력 sub-folder)
- `--device cuda:0|cpu`
- (선택) `--weights <path>` — weight override
- (선택) `--skip <stage>` — 일부 단계 skip (v22/v23 만, debugging)

## 출력 위치
```
{out-root}/{name}/graph.json     # v23, yh
{out-root}/{name}/ai.json + backend.json   # pid, v22
```

## backend 호출 패턴

```python
# pid (평탄)
cmd_pid = [str(python_bin), str(ai_pipeline_dir / "run.py"), ...]

# v22, v23, yh (sub-dir)
cmd_other = [str(python_bin), str(ai_pipeline_dir / "<track>" / "run.py"), ...]
```

backend `engines/pid.py`, `v22_overfit.py`, `v23_ood.py`, `yh.py` 의 path 가 각각 위 위치 사용.

## 모델 weight 위치

모든 weight 가 `AI/models/` 에 평탄 배치:
```
AI/models/
├── symbol_detect_v9.pt              ┐
├── symbol_essential_v2_yolov8x.pt   │ pid
├── cls_v3_valve_binary.pt           │
├── cls_v5_fine.pt                   ┘
├── v22_overfit_v2.pt                 v22
├── v23_kfold_f{1,2,3}.pt            ┐
├── vec_clf_phase3.pt                ┘ v23
└── v2_best.pt                        yh (AI fallback, 옵션)
```

env vars (docker-compose.yml worker):
- `AI_PIPELINE_DIR=/opt/ai/pipeline`
- `AI_MODELS_DIR=/opt/ai/models`
- `EXEC_V3_DETECT_WEIGHTS`, `EXEC_V3_VALVE_BIN_WEIGHTS`, `EXEC_V3_FINE_WEIGHTS` (pid 전용)

## 검증 상태

| 검증 | pid | v22 | v23 | yh |
|---|:---:|:---:|:---:|:---:|
| syntax check | ✅ (운영) | ✅ | ✅ | ✅ |
| Python import (worker container) | ✅ (운영) | ✅ | ✅ | ⚠ (별도) |
| 실제 DXF 추론 (smoke test) | ✅ (운영) | ⚠ 미검증 | ⚠ 미검증 | ⚠ 미검증 |

> v22/v23 의 실제 DXF 추론 검증은 backend 통합 환경에서 사용자가 수행해야. import 검증은 통과했으나 inference path 의 weight 로딩 / 의존 lib 동작은 미확인.

## Step 2 작업 (남음)

- **실제 DXF 추론 검증** (사용자 환경): v22 → v23 → yh 순서 권장
  ```bash
  docker compose exec worker \
    /opt/ai_venv/bin/python /opt/ai/pipeline/v22/run.py \
    --dxf /tmp/test.dxf --name smoke --out-root /tmp --device cpu
  ```
- **issue 발견 시 fix** — 가장 흔한: weight path, sys.path, 의존 lib import
- **REPORT.md §7 갱신**: 패키지화 결과 반영

## 트랙별 자세한 명세

| 트랙 | README |
|---|---|
| pid | (현재 디렉토리, run.py 첫 docstring) |
| v22 | `v22/README.md` |
| v23 | `v23/README.md` |
| yh | `yh/README.md` |
