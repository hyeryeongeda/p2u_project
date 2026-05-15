# AI 폴더 재구성 + 후처리 Plugin화 요청문서

> 이 문서는 작업자(동료 Claude)가 cold-start 로 읽고 자력 수행 가능하도록 작성됨.
> 모든 경로는 레포 루트 `S14P31S306/` 기준 상대경로.

## TL;DR

**목표**: `AI/pipeline/` 을 *model-per-folder* plugin 구조로 정리.
**최종 모양**: 신규 모델 추가 시 → 폴더 1개 + 가중치 + BE 엔진 클래스 1개 + REGISTRY 한 줄 등록만으로 끝.

작업은 **3개 PR로 분할**. 각 PR은 독립적으로 머지 가능.

| PR | 내용 | 분량 | 리스크 |
|---|---|---|---|
| PR1 | PID 폴더화 (`stages/`, `lib/`, `config.py`, `run.py` → `pid/` 로 이동) | ~1.5h | 낮음 |
| PR2 | YH 로직만 남기고 `yh/web/` FE/BE 데모 삭제 + BE import 경로 수정 | ~3h | 중간 |
| PR3 | `engine.postprocess()` 도입 — `utils/symbol_remap.py` 분산 | ~4h | 중간 |

---

## 1. 배경

### 1.1 시스템 구성
- **FE (C#)**: 사용자가 모델 dropdown 으로 엔진 선택 → 업로드 시 `engine` 필드 전송
- **BE (FastAPI + Celery)**: `drawing.engine` 컬럼 기반 dispatcher (`backend/api/ml/inference.py`)
- **AI**: `AI/pipeline/<model>/run.py` 가 실제 추론 수행, BE 가 subprocess 로 호출

### 1.2 BE 는 이미 plugin 구조다
[backend/api/ml/engines/__init__.py](backend/api/ml/engines/__init__.py):
```python
REGISTRY: dict[str, InferenceEngine] = {
    PIDEngine.name: PIDEngine(),       # "pid"  (default)
    V22OverfitEngine.name: V22OverfitEngine(),
    V23OodEngine.name: V23OodEngine(),
    YHEngine.name: YHEngine(),
}
```
[backend/api/ml/engines/base.py](backend/api/ml/engines/base.py) 의 `InferenceEngine` Protocol 이 contract (`supports / prepare_input / run`).

→ BE 측은 신규 모델 추가 절차가 이미 정립됨. **AI 측만 PID 가 폴더 밖에 펼쳐져 있어 정합이 깨진 상태.**

### 1.3 AI 현재 상태
```
AI/pipeline/
├── run.py            ← PID 전용 진입점이 pipeline/ 루트에 노출됨 ★
├── config.py         ← PID 전용 ★
├── stages/           ← PID 전용 (a~g, m01~m07) ★
├── lib/              ← PID 전용 (classify/common/pipe/render/text) ★
├── overlays/         ← __init__.py 만
├── runs/             ← 산출물 디렉토리
├── v22/              ← 이미 self-contained ✓
├── v23/              ← 이미 self-contained ✓
└── yh/               ← self-contained (단 yh/web/ 분리 필요)
    ├── run.py
    ├── pid_pipeline/
    └── web/          ← 별도 데모 SPA (BE 가 web/services/ 일부 import 중)
```

### 1.4 의존성 분석 결과 (정리의 근거)
`pipeline.lib`, `pipeline.config`, `pipeline.stages` 를 import 하는 모듈:

| 호출자 | 건수 |
|---|---|
| `pipeline/stages/*.py` + `pipeline/run.py` | 8 |
| `pipeline/v22/**` | **0** |
| `pipeline/v23/**` | **0** |
| `pipeline/yh/**` | **0** |

→ PID 전용 코드가 `pipeline/` 루트를 점거 중. v22/v23/yh 는 이미 자기완결이라 폴더 이동만 하면 됨.

---

## 2. 목표 구조

```
AI/
├── lib/                          ← 그대로 (pc/sc/sd/tm — 진짜 공용 utils로 추정)
├── models/                       ← 그대로 (BE 도 같은 경로 참조)
├── pipeline/
│   ├── pid/                      ← NEW: 현 stages/+lib/+config.py+run.py 통합
│   │   ├── run.py
│   │   ├── config.py
│   │   ├── stages/
│   │   └── lib/
│   ├── v22/                      ← 그대로
│   ├── v23/                      ← 그대로
│   ├── yh/
│   │   ├── run.py
│   │   ├── pid_pipeline/
│   │   └── services/             ← yh/web/services/ 에서 끌어올림 (PR2)
│   └── _shared/                  ← (선택) 진짜 공용 생기면 여기. 지금은 비워둠
├── tools/
│   └── graph_to_backend.py       ← 그대로 (graph.json → backend.json 변환기)
└── requirements.txt
```

**정리 정책**: legacy 코드와 YH 의 FE/BE 데모 부분은 **archive 없이 시원하게 삭제**.
- `pipeline/stages/` 의 옛 이름 파일 (`a_render.py` ~ `g_export.py`) → 삭제
- `pipeline/yh/web/` 의 데모 SPA + server (`frontend/`, `*.html`, `server*.py`) → 삭제
- YH 에서 남길 것은 **로직 (`pid_pipeline/`, `run.py`, `services/`) 뿐**

---

## 3. PR1 — PID 폴더화

### 3.1 작업 목록

1. **파일 이동** (git mv 권장, 히스토리 유지):
   - `AI/pipeline/run.py`     → `AI/pipeline/pid/run.py`
   - `AI/pipeline/config.py`  → `AI/pipeline/pid/config.py`
   - `AI/pipeline/stages/`    → `AI/pipeline/pid/stages/`
   - `AI/pipeline/lib/`       → `AI/pipeline/pid/lib/`

2. **import 경로 일괄 치환** — 영향 파일 8개 (의존성 분석에서 확인됨):
   - `AI/pipeline/run.py` → `AI/pipeline/pid/run.py`
   - `AI/pipeline/stages/a_render.py` ~ `g_export.py` 7개

   치환 패턴:
   ```
   from pipeline.lib.        → from pipeline.pid.lib.
   from pipeline.config      → from pipeline.pid.config
   from pipeline.stages.     → from pipeline.pid.stages.
   import pipeline.lib       → import pipeline.pid.lib
   import pipeline.config    → import pipeline.pid.config
   import pipeline.stages    → import pipeline.pid.stages
   ```

3. **`config.py` 의 경로 상수 수정** ([AI/pipeline/pid/config.py](AI/pipeline/pid/config.py)):
   ```python
   # AS-IS
   HERE   = Path(__file__).resolve().parent
   GS_AI  = HERE.parent                # = AI/
   # TO-BE
   HERE   = Path(__file__).resolve().parent  # = AI/pipeline/pid/
   GS_AI  = HERE.parent.parent               # = AI/  ← 한 단계 더
   ```
   `LEGACY_LIB_ROOT`, `DEFAULT_MODELS`, `DEFAULT_QWEN` 등이 `GS_AI` 기준이라 자동 보정됨.

4. **BE engine 경로 수정** ([backend/api/ml/engines/pid.py](backend/api/ml/engines/pid.py)):
   - subprocess 가 `AI/pipeline/run.py` 를 호출하는 부분 → `AI/pipeline/pid/run.py` 로 변경.
   - 정확한 변수명은 코드 검색해서 확인 (`AI_PIPELINE_DIR` 또는 `run.py` 하드코딩 위치).

5. **legacy stage 파일 삭제**:
   - `pipeline/stages/` 안에 `a_render.py` ~ `g_export.py` 와 `m01_render.py` ~ `m07_export.py` 가 **공존**.
   - 어느 쪽이 현행인지 [AI/pipeline/run.py](AI/pipeline/run.py) 가 import 하는 것 기준으로 확인 → 안 쓰는 쪽을 **`git rm` 으로 삭제** (archive 안 함).
   - **사용자 지침**: legacy 는 시원하게 삭제 OK.
   - **다른 후보도 같이 정리**: `AI/pipeline/run_legacy.py` 등 명백한 legacy 파일도 함께 삭제.

### 3.2 손대지 말 것
- `AI/pipeline/v22/`, `v23/`, `yh/` — 의존성 0건이라 자동으로 호환됨
- `AI/models/` 가중치
- `backend/api/inference_kits/pid_extract/` — PID 의 BE 내부 이식본. PR1 과 무관.
- BE 의 다른 engine 파일 (`v22_overfit.py`, `v23_ood.py`, `yh.py`)

### 3.3 검증
1. **import 정합성**: `python -c "from pipeline.pid.run import *"` 가 통과
2. **스모크 테스트**:
   ```
   BE 띄우고 → DXF 1장 업로드 → engine=pid 선택 → COMPLETED 도달 확인
   ```
3. **결과 동일성**: 변경 전 같은 입력으로 받은 `drawings.result` JSON 과 nodes/edges 개수 비교 (정확히 일치해야 함 — 단순 이동이라 결과 변할 수 없음).

### 3.4 체크리스트
- [ ] git mv 4건 완료
- [ ] import 치환 8파일 완료, grep 로 잔존 `from pipeline.lib`/`from pipeline.config`/`from pipeline.stages` 0건 확인
- [ ] `pipeline/pid/config.py` 의 `GS_AI` 경로 수정
- [ ] `backend/api/ml/engines/pid.py` 의 run.py 경로 한 줄 수정
- [ ] legacy stage 파일 + `run_legacy.py` 삭제 (archive X)
- [ ] 스모크 테스트 통과
- [ ] PID 결과 JSON nodes/edges 개수가 변경 전과 동일

---

## 4. PR2 — `yh/web/` 정리 (로직만 남기고 FE/BE 삭제)

### 4.1 배경 + 정책
[AI/pipeline/yh/web/](AI/pipeline/yh/web/) 는 YH 팀이 만든 별도 풀스택 데모 (FastAPI server + Vite/React SPA).
- 운영 BE 는 `S14P31S306/backend/`, 운영 FE 는 `S14P31S306/frontend/` 가 별도로 존재 — 즉 `yh/web/` 의 server/frontend 는 **데모용 사이드 앱**.
- 단, **[backend/api/ml/engines/yh.py](backend/api/ml/engines/yh.py) 가 `yh/web/services/hybrid_extract.py` 의 `build_hybrid_structure_from_dxf` 를 import** 중.

**정책 (사용자 지침)**:
- YH 에서 **로직만 남기고 FE/BE 데모는 시원하게 삭제** (archive 안 함).
- 남길 것: `pid_pipeline/`, `run.py`, **`web/services/` (=실제 추론 로직)**
- 버릴 것: `web/frontend/` (Vite/React SPA), `web/server.py`, `web/server_legacy.py`, `web/*.html` (4개)

### 4.2 작업 목록

1. **`web/services/` 끌어올리기** — 운영 BE 가 의존하므로 yh 본진으로:
   - `AI/pipeline/yh/web/services/`  → `AI/pipeline/yh/services/`
   - 안에 7개 파일: `hybrid_extract.py`, `dxf_structure.py`, `structure.py`, `image_analyze.py`, `evaluation.py`, `dexpi_export.py`, `team_schema_adapter.py`

2. **나머지 `web/` 전체 삭제** — `git rm -r`:
   - `AI/pipeline/yh/web/frontend/`          ← Vite/React SPA 전체
   - `AI/pipeline/yh/web/server.py`          ← 데모 FastAPI
   - `AI/pipeline/yh/web/server_legacy.py`   ← 옛 데모
   - `AI/pipeline/yh/web/dashboard.html`
   - `AI/pipeline/yh/web/demo.html`
   - `AI/pipeline/yh/web/dxf_page.html`
   - `AI/pipeline/yh/web/ssafy.html`
   - 결과적으로 빈 `web/` 디렉토리도 제거

3. **BE 의 yh 엔진 import 경로 수정** ([backend/api/ml/engines/yh.py](backend/api/ml/engines/yh.py)):
   - `from web.services.hybrid_extract import ...` 같은 패턴 또는 subprocess 가 PYTHONPATH 로 web/ 을 잡는 부분.
   - **반드시 grep 으로 yh.py 안의 `web` / `hybrid_extract` / `services` 언급 위치를 먼저 확인** 후 수정.

4. **yh 내부 import 경로 수정**:
   - `services/` 안의 7개 파일이 서로 상대 import 하던 게 있으면 그대로 동작 (같은 폴더 안 이동).
   - **`services/` 가 `web/` 의 다른 파일(`server.py` 등) 을 import 하면** → server.py 는 삭제 대상이므로 그 의존을 끊어야 함. 함수가 server.py 안에 있으면 services/ 로 이동 후 삭제.
   - `services/` 가 `web/frontend/` 의 무언가를 참조하는 일은 없어야 정상 (FE→BE 호출은 HTTP 라). 만약 있다면 stub 화.

5. **루트 산출물 정리 (선택)** — YH 관련 산출물이 레포 루트(`semeslab/`)에도 흩어져 있음. 이 PR 범위는 아니지만, 따로 청소할 거면:
   - `semeslab/YH_AI_summary.md`, `발표대본_YH_model.md`, `semes_YH_model.pptx`
   - `semeslab/build_yh_style_decks.py`, `_inspect_yh.py`, `build_3decks.py`
   - `semeslab/semes_*_yhstyle.pptx` (3개)
   - `S14P31S306/TIL/YH/`
   - → 사용자 확인 후 일괄 삭제 또는 `docs/yh/` 로 이전. **이 PR 에선 건드리지 말 것**.

### 4.3 검증
1. `python -c "from pipeline.yh.services.hybrid_extract import build_hybrid_structure_from_dxf"` 통과
2. BE 띄우고 → DXF 업로드 → **engine=yh** 선택 → COMPLETED 도달 확인
3. 결과 JSON nodes/edges 개수 변경 전과 동일

### 4.4 체크리스트
- [ ] `web/services/` → `yh/services/` 이동
- [ ] yh 데모 (`frontend/`, `server.py`, `server_legacy.py`, `*.html`) 전부 **삭제** (`git rm -r`)
- [ ] 빈 `web/` 디렉토리 제거
- [ ] BE `engines/yh.py` import/경로 수정
- [ ] yh 엔진 스모크 테스트 통과
- [ ] grep 으로 레포 전체에 `yh/web` 또는 `pipeline.yh.web` 잔존 0건 확인

---

## 5. PR3 — `engine.postprocess()` 도입

### 5.1 배경 — 현재 후처리 흐름

후처리는 **3겹**:

```
[AI engine.run]        → raw graph.json
        ↓
[AI 측 어댑터]          tools/graph_to_backend.py (PID 가 자체 호출하는 경우만)
        ↓
[BE engine 래퍼]        engines/<name>.py 가 _meta 부착
        ↓
[BE 후처리]            ★ utils/symbol_remap.py :: remap_to_frontend_classes()
        ↓
[BE 부가산출]           services/overlay_service.py — overlay png
        ↓
[DB]                    drawings.result (JSONB) + 파일 저장
```

후처리 호출 지점은 [backend/api/tasks/inference.py:131-132](backend/api/tasks/inference.py#L131-L132):
```python
result = run_detection(...)
result = remap_to_frontend_classes(result)   # ← 모든 엔진 통합 후처리
```

### 5.2 `utils/symbol_remap.py` 가 하는 일

[backend/api/utils/symbol_remap.py](backend/api/utils/symbol_remap.py) — 4단계:

1. **클래스 정규화** — SSAFY 39-class → FE 10-class (`_SSAFY_39_TO_FRONTEND` 사전)
2. **Edge 재배선** — 제거된 노드 통과 edge 를 BFS 로 추적 → 유지 노드 간 직접 연결로 재구성
3. **Template key 부착** — `_assign_template_keys()`: `class_name` → `(type, template_key, symbol_asset_key)`. **FE renderer 가 `template_key` 없으면 generic symbol 처리해버리므로 필수.**
4. **Portrait→Landscape 회전** — `_ensure_landscape_scene()`: 90° CW (씬/노드/파이프 segments).

### 5.3 현재 분기 — plugin 추상화가 깨진 지점

```python
# symbol_remap.py:254-256
engine = ((result.get("_meta") or {}).get("engine") or "").lower()
if engine == "pid":
    return result   # PID 는 스킵 (이미 stitched polyline 보존, 깨짐 방지)
```

| 엔진 | 현 동작 | 문제 |
|---|---|---|
| pid | remap 스킵 | OK (의도된 동작) |
| v22 / v23 / yh | remap 적용 | **잠재 버그**: 자기 클래스 체계가 SSAFY 39-class 가 아니면 nodes 가 다 떨어져 `kept_ids=∅` 폴백으로 통과. 의도된 분기인지 검증 필요 |
| dummy | 통과 | OK |

→ 모델이 늘어나면 이 if 분기도 늘어남. **엔진별 후처리 정책이 BE utils 모듈에 박혀있다는 게 핵심 결함.**

### 5.4 작업 목록

1. **Protocol 확장** ([backend/api/ml/engines/base.py](backend/api/ml/engines/base.py)):
   ```python
   class InferenceEngine(Protocol):
       name: str
       weights_filename: str
       weights_filenames: tuple[str, ...]
       required_weights_filenames: tuple[str, ...]
       supported_inputs: set[str]

       def supports(self, input_format: str) -> bool: ...
       def prepare_input(self, source, input_format, work_dir, progress_cb=None) -> Any: ...
       def run(self, prepared_input, out_dir, **kwargs) -> dict: ...
       def postprocess(self, result: dict) -> dict:    # ← NEW
           """엔진 결과 → FE 호환 result. 기본 identity."""
           return result
   ```
   기본 구현은 identity (= 변환 없이 통과). 각 엔진이 필요하면 override.

2. **공통 후처리 추출** — `backend/api/ml/postprocess_common.py` (NEW):
   ```python
   def ensure_landscape_scene(result): ...           # symbol_remap._ensure_landscape_scene 이동
   def assign_template_keys(result): ...             # symbol_remap._assign_template_keys 이동
   def remap_ssafy_39_to_frontend_10(result): ...    # 기존 remap 로직 (engine 분기 제외)
   ```
   각 엔진이 chaining 으로 조합:
   ```python
   class V22OverfitEngine:
       def postprocess(self, result):
           from ml.postprocess_common import remap_ssafy_39_to_frontend_10, assign_template_keys, ensure_landscape_scene
           result = remap_ssafy_39_to_frontend_10(result)  # v22 는 SSAFY 클래스 사용 시
           result = assign_template_keys(result)
           result = ensure_landscape_scene(result)
           return result
   ```

3. **엔진별 postprocess 구현**:
   - `PIDEngine.postprocess` → `ensure_landscape_scene` 만 (또는 identity)
   - `V22OverfitEngine.postprocess` → 위 chaining (단 SSAFY 39-class 인지 먼저 검증)
   - `V23OodEngine.postprocess` → 동일 (또는 v23 자체 클래스 매핑)
   - `YHEngine.postprocess` → 동일 패턴

4. **호출 지점 단순화** ([backend/api/tasks/inference.py:118-132](backend/api/tasks/inference.py#L118-L132)):
   ```python
   # AS-IS
   from utils.symbol_remap import remap_to_frontend_classes
   result = run_detection(..., engine=getattr(drawing, "engine", None), ...)
   result = remap_to_frontend_classes(result)

   # TO-BE
   from ml.engines import get_engine_for_input
   result = run_detection(..., engine=getattr(drawing, "engine", None), ...)
   eng = get_engine_for_input(getattr(drawing, "engine", None), drawing.input_format)
   result = eng.postprocess(result)
   ```

5. **`utils/symbol_remap.py` 정리**:
   - 함수 본체는 `ml/postprocess_common.py` 로 이동
   - `symbol_remap.py` 는 **호환 wrapper** 또는 삭제 (호출자 확인 후 결정)
   - **호출자 grep**: `remap_to_frontend_classes` 가 tasks/inference.py 외에 어디서 쓰이는지 먼저 확인

### 5.5 검증

**중요**: PR3 는 **결과가 변하면 안 됨** (단순 위치 이동). 회귀 테스트 필수.

1. **변경 전 baseline 저장**: 4개 엔진 (pid/v22/v23/yh) 각각 동일 입력으로 1회씩 추론 → `drawings.result` JSON 저장
2. **변경 후 비교**: 동일 입력으로 1회씩 → JSON diff. **0 byte diff 또는 의미 변화 없음 확인**.
3. **잠재 버그 확인** (5.3 참고): v22/v23/yh 가 변경 전에 nodes 가 다 떨어져 빈 결과를 반환했다면 → 변경 후에도 동일 (= 잠재 버그는 PR3 에서 *건드리지 않음*, 별도 이슈로 분리).

### 5.6 체크리스트
- [ ] `InferenceEngine` Protocol 에 `postprocess` 추가
- [ ] `ml/postprocess_common.py` 신설, 공통 함수 3개 추출
- [ ] 4개 엔진 (pid/v22/v23/yh) 각자 `postprocess` 구현
- [ ] `tasks/inference.py` 호출 지점 변경
- [ ] `utils/symbol_remap.py` 정리 (이동 or wrapper)
- [ ] 4개 엔진 회귀 테스트 통과 (변경 전/후 JSON 동일)

---

## 6. 손대지 말 것 (전 PR 공통)

| 항목 | 이유 |
|---|---|
| `AI/models/*.pt` | 가중치. 코드 변경과 무관 |
| `backend/api/inference_kits/pid_extract/` | PID 의 BE 내부 이식본. 이번 정리와 별개 트랙 |
| `backend/api/routers/*.py` | API 표면. 결과 스키마는 `extra="allow"` 라 후처리 변경에 영향 없음 |
| `frontend/` | 별도 FE 팀. `template_key`/`symbol_asset_key` 계약은 유지 |
| `AI-TEST/`, `AI-GS/` | 학습/테스트용 별도 트랙. 운영 hot path 아님 |
| `AI/lib/` (= `pc/sc/sd/tm`) | 진짜 공용 utils 로 추정. `pipeline/lib/` 와 혼동 주의 |

---

## 7. 모델 추가 SOP (3개 PR 완료 후)

정리가 끝나면 신규 모델 추가는 **5단계, ~30분**:

1. `AI/pipeline/<model_name>/` 폴더 생성 — 자체 `run.py` + 자체 구조 (자유)
2. `AI/models/<model_name>.pt` 가중치 배치
3. `backend/api/ml/engines/<model_name>.py` 작성 — `InferenceEngine` 4개 메서드:
   ```python
   class ModelXEngine:
       name = "model_x"
       weights_filename = "model_x.pt"
       weights_filenames = (weights_filename,)
       required_weights_filenames = weights_filenames
       supported_inputs = {"DXF", "DWG"}
       def supports(self, fmt): ...
       def prepare_input(self, src, fmt, work_dir, progress_cb=None): ...
       def run(self, prepared, out_dir, **opts): ...
       def postprocess(self, result): ...   # ← PR3 후
   ```
4. `backend/api/ml/engines/__init__.py` REGISTRY 등록:
   ```python
   REGISTRY = {..., "model_x": ModelXEngine()}
   ```
5. (필요시) `assign_template_keys` 의 `_CLASS_TO_TEMPLATE` 에 신규 클래스 매핑 추가

**FE 작업 0**. `GET /api/engines` (`list_engines()`) 가 자동으로 신규 모델 노출 → dropdown 자동 갱신.

---

## 8. 핵심 참조 파일 (작업 전 반드시 읽기)

| 파일 | 왜 |
|---|---|
| [backend/api/ml/engines/__init__.py](backend/api/ml/engines/__init__.py) | REGISTRY, `list_engines()` |
| [backend/api/ml/engines/base.py](backend/api/ml/engines/base.py) | `InferenceEngine` Protocol |
| [backend/api/ml/engines/pid.py](backend/api/ml/engines/pid.py) | PR1 에서 path 한 줄 수정 |
| [backend/api/ml/engines/yh.py](backend/api/ml/engines/yh.py) | PR2 에서 `web/services` import 수정 |
| [backend/api/ml/inference.py](backend/api/ml/inference.py) | dispatcher |
| [backend/api/tasks/inference.py](backend/api/tasks/inference.py) | 후처리 호출 지점 (PR3) |
| [backend/api/utils/symbol_remap.py](backend/api/utils/symbol_remap.py) | 후처리 본체 (PR3 분산 대상) |
| [backend/api/schemas/drawing.py](backend/api/schemas/drawing.py) | `AnalysisResult` (extra="allow"라 스키마 변경 불필요) |
| [AI/tools/graph_to_backend.py](AI/tools/graph_to_backend.py) | graph.json → backend.json 어댑터 |
| [AI/pipeline/yh/web/services/hybrid_extract.py](AI/pipeline/yh/web/services/hybrid_extract.py) | PR2 이동 대상, BE 가 의존 |

---

## 9. 진행 권장 순서

1. **PR1 머지 → 스모크 테스트** (모든 엔진 정상 동작 확인)
2. **PR2 머지 → yh 엔진 회귀 테스트**
3. **PR3 머지 → 4개 엔진 결과 JSON diff 검증**

PR1 ↔ PR2 는 독립이라 병렬 진행 가능. PR3 는 PR1/PR2 의존 (이동된 경로 기준으로 작업해야 충돌 회피).

## 10. 미해결 질문 (작업 중 의사결정 필요)

작업자가 자체 판단 또는 사용자 확인 후 진행:

1. **legacy stage 파일** (`stages/a_render.py` ~ `g_export.py`) — 현재 사용 여부를 [AI/pipeline/run.py](AI/pipeline/run.py) import 로 확인 후, 사용 안 하면 archive. 사용자 지침: legacy 삭제 OK.
2. **`pipeline/overlays/`, `pipeline/runs/`** — `runs/` 는 BE 의 work_dir 과 별개인지 (PID 가 자체 산출물 두는지) 확인. BE 와 중복이면 정리 후보.
3. **`graph_to_backend.py` 가 v22/v23/yh 도 처리하는지** — graph.json 스키마가 모델별로 다르면 어댑터 분기 추가 필요. 현재는 PID 출력 가정.
4. **v22/v23/yh 의 출력 클래스가 SSAFY 39 인지** — PR3 의 5.3 잠재 버그 검증. 변경 전 baseline 결과 살펴보면 답 나옴.
