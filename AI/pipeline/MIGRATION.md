# AI pipeline 구조 변경 이력 & 디버깅 체크리스트

> 디버깅 참고용. 코드 변경 이후 뭔가 안 될 때 여기부터 확인.

---

## 변경 요약 (2026-05-16)

### 1. precision 경로 이동 (평탄 → 서브폴더)

| 구분 | 변경 전 | 변경 후 |
|---|---|---|
| 진입점 | `AI/pipeline/run.py` | `AI/pipeline/precision/run.py` |
| 설정 | `AI/pipeline/config.py` | `AI/pipeline/precision/config.py` |
| stages | `AI/pipeline/stages/a~g + m01~m07` | `AI/pipeline/precision/stages/a~g` |
| lib | `AI/pipeline/lib/` | `AI/pipeline/precision/lib/` |

### 2. legacy v7 전면 삭제

삭제된 항목:
- `AI/pipeline/precision/run_legacy.py`
- `AI/pipeline/precision/stages/m01_render.py` ~ `m07_export.py`
- `AI/pipeline/precision/lib/legacy/` (sd / sc / tm / pc 사본)
- `AI/pipeline/precision/config.py` 내 `_bootstrap_legacy_lib_paths`, `CFG`, `LEGACY_*` 심볼
- 전역 `AI/lib/{sd,sc,tm,pc}/` (이미 이전 리팩토링에서 제거됨)

### 3. 백엔드 엔진 ID 통일

| 구 ID | 신 ID | 엔진 파일 |
|---|---|---|
| `pid` | `precision` | `backend/api/ml/engines/pid.py` |
| `v22` | `baseline` | `backend/api/ml/engines/v22_overfit.py` |
| `v23` | `robust` | `backend/api/ml/engines/v23_ood.py` |
| `yh` | `strict` | `backend/api/ml/engines/yh.py` |
| `omni` | `omni` | `backend/api/ml/engines/omni.py` (변경 없음) |

### 4. FE 모델 선택 옵션

| 구분 | 내용 |
|---|---|
| 제거 | `V21 모델` (`v21`), `도면 벡터 모델` (`pid`) |
| 추가 | precision / baseline / robust / strict / omni |

### 5. symbol_remap.py bypass 조건

```python
# 변경 전
if engine in ("pid", "v22", "v23", "yh", "omni"):

# 변경 후
if engine in ("precision", "baseline", "robust", "strict", "omni"):
```

---

## 디버깅 체크리스트

### ❌ `FileNotFoundError: precision pipeline run.py not found`

```
backend/api/ml/engines/pid.py 가 호출하는 경로 확인
```

- [ ] `settings.AI_PIPELINE_DIR` 이 `AI/pipeline` 을 가리키는지 확인
- [ ] `AI/pipeline/precision/run.py` 파일이 존재하는지 확인
- [ ] docker-compose worker 컨테이너 마운트: `../AI:/opt/ai` → `/opt/ai/pipeline/precision/run.py` 존재?

---

### ❌ `unknown engine: 'pid'` / `unknown engine: 'v22'`

구 엔진 ID가 DB 또는 API 요청에 남아있는 경우.

- [ ] DB `drawings.engine` 컬럼에 구 ID(`pid`/`v22`/`v23`/`yh`) 가 들어있으면 null 로 업데이트 (default 사용)
  ```sql
  UPDATE drawings SET engine = NULL WHERE engine IN ('pid', 'v22', 'v23', 'yh', 'v21');
  ```
- [ ] FE 가 구 옵션값을 캐시해서 보내는 경우 → 앱 재시작 또는 캐시 초기화

---

### ❌ `ModuleNotFoundError` (precision 파이프라인 실행 중)

`AI/pipeline/precision/run.py` 에서 import 실패.

- [ ] `sys.path` 에 `HERE` (`precision/`) 와 `HERE.parent` (`pipeline/`) 둘 다 추가됐는지 확인
  ```python
  # run.py 상단에 있어야 함
  sys.path.insert(0, str(HERE))        # config.py 직접 import
  sys.path.insert(0, str(HERE.parent)) # precision.stages.* 패키지 import
  ```
- [ ] `from precision.stages import a_render` 형식인지 확인 (평탄 `from stages import` 아님)

---

### ❌ AiGraph 결과가 FE에서 제대로 안 그려짐 (baseline/robust/strict)

symbol_remap bypass 가 작동 안 한 경우.

- [ ] `backend/api/utils/symbol_remap.py` 의 bypass 조건 확인
  ```python
  if engine in ("precision", "baseline", "robust", "strict", "omni"):
  ```
- [ ] 저장된 result JSON 의 `_meta.engine` 값 확인 → 구 ID(`v22` 등)면 DB 레코드 문제

---

### ❌ FE 에서 모델 선택 후 서버 500 오류

- [ ] FE 가 보내는 `engine` 파라미터 값 확인 (Network 탭)
- [ ] `v21` / `pid` 가 아닌 신 ID로 보내는지 확인
- [ ] `NormalizeAnalysisModelKey()` 가 해당 값을 인식하는지 확인
  - `frontend/ViewModels/Workflow/UploadViewModel.cs` 참조

---

### ❌ precision 결과 파일 못 찾음 (`graph.json not found`)

- [ ] `out_dir / run_name` 아래에 `graph.json` / `backend.json` / `ai.json` 중 하나 있는지 확인
- [ ] precision 파이프라인 로그에서 `07_final/graph.json` 생성 여부 확인
- [ ] `--out-root` 가 기대 경로를 가리키는지 확인

---

### ❌ `UnicodeDecodeError: 'cp949'` (subprocess 출력)

Windows 환경에서 AI 파이프라인 subprocess 출력 읽기 실패.

- [ ] 엔진 `Popen` 호출에 `encoding="utf-8", errors="replace"` 있는지 확인
  - `pid.py`, `v22_overfit.py`, `v23_ood.py`, `yh.py` 4개 모두

---

## 주요 파일 위치 빠른 참조

| 무엇을 바꿔야 할 때 | 파일 |
|---|---|
| precision 경로·모델 설정 | `AI/pipeline/precision/config.py` |
| precision subprocess 호출 | `backend/api/ml/engines/pid.py` |
| 엔진 REGISTRY / default 변경 | `backend/api/ml/engines/__init__.py` |
| AiGraph bypass 조건 | `backend/api/utils/symbol_remap.py:306` |
| FE 모델 선택 옵션 | `frontend/ViewModels/Workflow/UploadViewModel.cs` |
| FE 렌더 라우팅 (AiGraph vs legacy) | `frontend/Services/Analysis/` (`LooksLikeAiGraphResult`) |
