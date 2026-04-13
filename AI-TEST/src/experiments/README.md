# P&ID Experiment Infrastructure

> 모델 후보를 통합 비교하는 그리드 탐색 환경. config만 바꿔서 모델을 갈아끼울 수 있도록 설계됨.
> 설계 원천: `../AI_실험_인프라_설계서.md`
> 베이스라인: `../mockup/` (Phase 0 / 0.5 / 1 측정 결과는 `../reports/`에)

이 디렉토리는 mockup 코드를 **수정하지 않고** sys.path 부트스트랩으로 import해서 래퍼로 감싼다.
mockup의 Phase 0/0.5/1 결과와 동일한 코드 경로를 사용하므로 측정값을 직접 비교할 수 있다.

---

## 빠른 시작

### GUI 띄우기 (config 편집 + 실행 + 결과 브라우징)

```bash
python run.py gui
# → http://127.0.0.1:5173
```

브라우저로 접속하면 탭 4개:
- **Configs**: 파일 트리(`configs/grid/*.yaml`, `configs/base.yaml`, `data/*/metadata.json`) 편집 — 모델/파라미터 축 CRUD, dry-run, 바로 grid 실행
- **Registry**: 설치된 모델 목록 (`list_all()` 결과)
- **Jobs**: 백그라운드 실행 상태 + 실시간 stdout 스트림 (SSE)
- **Leaderboards**: 실험별 leaderboard.csv + 리포트 재생성 버튼

**확장**: 새 편집 대상 추가는 `gui/registry.py`의 `STATIC_ENTRIES` 또는 `FILE_GROUPS`에 한 줄. 새 파일 형식은 `gui/editors.py`에 `Editor` 서브클래스 추가 + `EDITORS` 딕셔너리 등록.

### 등록된 모델 확인 (모델 로드 없음)

```bash
python run.py list
```

설치되지 않은 모델은 `MISSING` 표시 + 설치 안내가 출력된다.

### 5장 스모크 테스트 (YOLOv8 COCO 베이스라인)

```bash
python run.py eval --module m4_detection --model yolov8 \
    --weights ../mockup/yolov8n.pt --data data/samples \
    --conf 0.25 --iou 0.5 --imgsz 640
```

기대값: `mAP_50 ≈ 0` (COCO 클래스에 P&ID 심볼 없음).

### 5장 스모크 테스트 (Phase 1 finetuned weights)

```bash
python run.py eval --module m4_detection --model yolov8 \
    --weights ../mockup/runs/finetune_local_4050/weights/best.pt \
    --data data/samples --conf 0.25 --iou 0.5 --imgsz 1280
```

기대값: `mAP_50 ≈ 0.15` (5장 서브셋 기준, 풀 val에서는 0.196이 progress review에 기록되어 있음).

### M4 그리드 탐색 — 골라서 돌리기 (증분 누적)

**핵심 워크플로우**: YAML에 모델을 계속 추가하되, `--only-models`로 이번에 돌릴 모델만 선택. 결과는 같은 디렉토리에 **해시 기반 exp_id**로 누적되므로 기존 결과를 덮어쓰지 않는다.

```bash
# 1. 전체 조합 미리 보기 (실행 안 함)
python run.py grid --config configs/grid/m4_symbol.yaml --dry-run

# 2. 새로 추가한 model_c만 돌림 (다른 모델들 건드리지 않음)
python run.py grid --config configs/grid/m4_symbol.yaml \
    --only-models model_c

# 3. 여러 모델 지정 (쉼표 구분)
python run.py grid --config configs/grid/m4_symbol.yaml \
    --only-models yolov8n_pid_finetuned,gdino_tiny_hf

# 4. 특정 모델 제외 (나머지만 실행)
python run.py grid --config configs/grid/m4_symbol.yaml \
    --exclude-models detectron2_stub

# 5. 이미 돌린 건 건너뛰고 새로 추가된 것만 (크래시 후 재개)
python run.py grid --config configs/grid/m4_symbol.yaml --skip-existing

# 6. 전체 그리드 (48 조합 × 100장 풀 val) — RTX 4050에서 ~25-40분
python run.py grid --config configs/grid/m4_symbol.yaml

# 7. 스모크: 5장 + 작은 서브셋
python run.py grid --config configs/grid/m4_symbol.yaml \
    --data data/samples --limit 4
```

**매칭 규칙**: `--only-models`와 `--exclude-models`는 `model.display` **또는** `model.name`에 대소문자 무시로 매칭.
- `--only-models yolov8` → `name: yolov8`인 모든 엔트리 (coco + finetuned 둘 다)
- `--only-models yolov8n_pid_finetuned` → `display: yolov8n_pid_finetuned`만

**exp_id는 이제 해시 기반**: `exp_<display>_<8자해시>` 형식 (예: `exp_yolov8n_pid_finetuned_e2a8a291`). 해시는 모델 config + 모든 파라미터로 결정되므로:
- 같은 조합 재실행 → 같은 exp_id → 덮어씀 (멱등)
- 다른 조합 → 다른 exp_id → 누적

결과: `results/m4_symbol_grid_search/{exp_<display>_<hash>/metrics.json, leaderboard.csv, grid_config_snapshot.yaml, index.json}`

`leaderboard.csv`는 매 run 끝날 때마다 디렉토리를 다시 스캔해서 재생성되므로, `--only-models` 실행 후에도 **기존 결과 + 새 결과**가 모두 정렬되어 나온다.

### 리포트 생성

```bash
python run.py report --experiment m4_symbol_grid_search
```

→ `results/m4_symbol_grid_search/reports/report.md` 7개 섹션 마크다운.

### 두 실험 비교

```bash
python run.py compare --exp1 exp_0012 --exp2 exp_0031
```

---

## 디렉토리 구조

```
experiments/
├── _bootstrap.py            # ../mockup을 sys.path에 삽입 + cv2.imread Unicode 패치
├── run.py                   # CLI 진입점 (eval / grid / report / compare / list)
├── README.md
│
├── configs/
│   ├── base.yaml            # 공통 기본값
│   └── grid/
│       ├── m4_symbol.yaml   # YOLOv8 + GroundingDINO + stubs
│       ├── m5_pipe.yaml     # Hough + stubs
│       ├── m6_ocr.yaml      # EasyOCR + stubs
│       ├── m7_topology.yaml # 규칙 기반 + stubs
│       └── m10_vlm.yaml     # Qwen2.5-VL (skeleton, 라벨 crop 필요)
│
├── registry/                # 모델 래퍼 (mockup 모듈에 위임)
│   ├── base.py              # 5 dataclass + 5 ABC + NotInstalledError
│   ├── m4_detectors.py      # YOLOv8, GroundingDINO, Detectron2(stub), DETR(stub)
│   ├── m5_pipe_detectors.py # Hough, DeepHough(stub), Skeleton(stub)
│   ├── m6_ocr_engines.py    # EasyOCR, PaddleOCR(stub), Tesseract(stub)
│   ├── m7_topology.py       # RuleBased, Relationformer(stub)
│   └── m10_vlm.py           # Qwen2.5-VL, PaliGemma(stub)
│
├── runner/
│   ├── io_utils.py          # YAML/JSON 로드/세이브, ${var} 보간, 경로 처리
│   ├── eval_metrics.py      # IoU, AP, mAP, CER, edge_f1 (numpy 순수 함수)
│   ├── evaluator.py         # Detection/Line/OCR/Topology/VLM Evaluator + factory
│   ├── single_run.py        # SingleRun.execute() — 단일 모델 × 단일 파라미터
│   ├── grid_search.py       # GridSearchRunner — cartesian + sequential + crash-safe
│   ├── leaderboard.py       # CSV 읽기/쓰기/재정렬
│   ├── tracker.py           # local JSON / 옵션 MLflow
│   └── report_generator.py  # 마크다운 리포트 7 섹션
│
├── data/
│   ├── eval_set/metadata.json    # ../mockup/datasets/digitize_pid val 100장
│   └── samples/metadata.json     # 5장 서브셋 (스모크용)
│
├── results/                 # 런타임 생성, .gitignore
│
└── tests/                   # pytest
    ├── test_bootstrap.py
    ├── test_registry.py
    ├── test_grid_combo.py
    └── test_smoke_e2e.py
```

---

## 핵심 설계 결정

### 1. mAP 계산 — 이중 트랙

| 모델 | 경로 | 이유 |
|---|---|---|
| YOLOv8 (data.yaml + use_full_val) | `ultralytics model.val()` | 학습 시 메트릭과 동일, 검증된 빠른 경로 |
| 그 외 (GroundingDINO, samples 서브셋) | DIY `eval_metrics.compute_map()` (numpy) | 학습 의존성 없음, 11-point AP |
| GroundingDINO | DIY + `class_agnostic=True` | GDINO 텍스트 라벨이 32 클래스 ID에 매핑 안 됨 |

`metric_mode` 컬럼이 leaderboard에 들어있어 `class_aware`와 `class_agnostic` 행을 직접 비교하면 안 됨 (리포트가 그룹화해서 보여줌).

### 2. 5개 dataclass + 단일 RunMeta envelope

`DetectionResult / LineResult / OCRResult / TopologyResult / VLMResult` — 모듈 타입별로 다른 필드. 공통은 `RunMeta(model_name, params, inference_time_s, device, error)` 하나뿐. 단일 `Prediction` 클래스로 강제하면 dict 떡칠이 됨.

### 3. lazy import + NotInstalledError

미설치 모델 (`detectron2`, `paddleocr`, `tesseract`, `paligemma2`, `relationformer`, `deep_hough`, `skeleton`)은 stub class. `is_available()`은 False, `load()`는 명확한 install 안내와 함께 `NotInstalledError` raise. `SingleRun`이 catch해서 `status="skipped"`로 leaderboard에 기록하고 그리드는 계속 진행 → **process가 안 죽음.**

### 4. 모델별 kwargs는 model dict 내부에

```yaml
grid:
  model:
    - name: yolov8
      weights: ../mockup/yolov8n.pt
      # text_prompt 없음 — yolov8는 사용 안 함
    - name: grounding_dino
      text_prompt: "valve. pump. tank."   # 모델 특화
      box_threshold: 0.35
  conf_threshold: [0.1, 0.25, 0.5]   # 공통 — 모든 모델 × 모든 값으로 cartesian
  nms_iou: [0.5, 0.7]
```

`text_prompt`를 grid axis로 만들고 싶으면 `model:` 리스트에 prompt 다른 항목을 여러 개 넣는다.

### 5. cv2.imread Unicode 패치

`mockup/modules/utils.load_image_as_bgr`는 `cv2.imread`를 직접 호출하는데, Windows에서 한글 경로 (`자율`)를 처리 못 함. `_bootstrap.py`가 import 시 `cv2.imread`를 `np.fromfile + cv2.imdecode` 변형으로 monkey-patch해서 우회한다 (mockup 코드는 안 건드림).

### 6. per-experiment leaderboard

글로벌 leaderboard 안 만든다. `results/<experiment_name>/leaderboard.csv` 하나씩. 모듈 타입이 다르면 메트릭이 다르므로 공통 정렬이 무의미.

---

## 데이터셋

`data/eval_set/metadata.json`은 `../mockup/datasets/digitize_pid/{images,labels}/val`을 가리킨다.

- 100장 val
- 32 클래스 (`class_0`..`class_31` placeholder 이름)
- 7168 × 4561 고해상도 (작은 심볼 30~60px)
- YOLO 포맷 (normalized cx/cy/w/h)
- `use_full_val: true` → ultralytics val 패스트패스 활성화

`data/samples/metadata.json`은 같은 디렉토리의 5장 서브셋을 명시 (`100.jpg, 109.jpg, 11.jpg, 111.jpg, 112.jpg`). 스모크 테스트 전용.

---

## 의존성

이미 `../mockup/.venv/`에 설치된 것:
- `ultralytics 8.4.34`
- `torch 2.5.1+cu121` (RTX 4050 기준 CUDA 12.1)
- `transformers 5.5.0` (GroundingDINO HF 변형 + Qwen2.5-VL)
- `easyocr 1.7.2`
- `opencv-python 4.13`
- `networkx 3.6`, `shapely 2.1`
- `pyyaml`, `numpy`, `pillow`

추가로 필요한 것:
- `pytest` (단위 테스트용) — 자동 설치됨

설치 안 된 것 (stub로 처리됨, 필요시 안내 따라 설치):
- `detectron2`, `peft`, `paddleocr`, `pytesseract`, `mlflow`

---

## 알려진 한계 / 추후 작업

- **GPU 병렬 실행** — 단일 GPU 순차로 충분 (~25-40분 / 48 조합 100장). 필요시 후일 multiprocessing.Pool 추가.
- **MLflow 통합** — `tracker.py`에 stub만, 기본 backend는 local JSON.
- **HTML 리포트** — 마크다운만. HTML 필요 시 `pandoc report.md -o report.html`.
- **Detectron2/DETR/PaddleOCR/Tesseract/PaliGemma/Relationformer/DeepHough 실제 구현** — 모두 stub.
- **VLM 평가** — `m10_vlm.yaml`은 라벨링된 심볼 crop이 따로 필요. 현재는 템플릿만.
- **Per-image prediction PNG 덤프** — 미구현 (`--save-predictions` 플래그는 자리만 있음).

---

## 알려진 메트릭 베이스라인 (mockup Phase 측정 → 본 인프라 재현 기대값)

| Phase | 모델 | 데이터셋 | mAP@50 | 비고 |
|---|---|---|---|---|
| 0 | yolov8n COCO | 1장 sample (Wikipedia) | 0 | 클래스 미스매치 |
| 0.5 v2 | GroundingDINO-tiny + M4-b 필터 | 1장 sample | n/a (13 심볼/8 연결) | 위치만 정확 |
| 1 | yolov8n finetuned (digitize-pid 50ep imgsz 640) | digitize_pid val (100장) | 0.196 | 학습 미완 + imgsz 부족 |

본 인프라에서 동일 weights로 동일 데이터를 돌리면 같은 수치가 나와야 함.

---

## 트러블슈팅

### `FileNotFoundError: 이미지 읽기 실패`
한글 경로 cv2.imread 이슈. `_bootstrap.py`가 자동 패치하지만, 다른 도구 (예: ultralytics 내부) 가 직접 cv2를 import하면 패치가 적용 안 됨. 해결: `from experiments import _bootstrap`을 항상 가장 먼저.

### `CUDA out of memory`
`SingleRun`이 자동 CPU 폴백을 시도. 그래도 안 되면 `--device cpu`로 직접 강제.

### EasyOCR 첫 실행이 매우 느림
`~/.EasyOCR/`에 ~100MB 모델 다운로드. 첫 실행 후는 빠름.

### GroundingDINO HF 다운로드 (~700MB) 실패
`~/.cache/huggingface/hub/`에 캐시된 게 있으면 그걸 씀. 처음이면 인터넷 필요. 실패시 `NotInstalledError`로 전환되어 grid는 계속 진행됨.

### `unicode` mojibake in 콘솔 출력 (`���`)
Windows cmd 코드페이지 이슈. PowerShell이나 `chcp 65001` 후 사용 권장. 결과 파일(JSON/CSV/MD)은 UTF-8로 정상 저장됨.

---

## 단위 테스트 실행

```bash
python -m pytest tests/ -v
```

기대: `33 passed`.

## 전형적인 모델 추가 워크플로우

```bash
# 1. registry/m4_detectors.py에 ModelCDetector 클래스 추가 + DETECTOR_REGISTRY에 등록
# 2. configs/grid/m4_symbol.yaml의 grid.model 리스트에 model_c 엔트리 추가
# 3. 등록 확인
python run.py list
#    → m4_detection에 model_c가 OK 또는 MISSING으로 떠야 함

# 4. 새 모델만 단독 dry-run
python run.py grid --config configs/grid/m4_symbol.yaml \
    --only-models model_c --dry-run

# 5. 5장 스모크
python run.py grid --config configs/grid/m4_symbol.yaml \
    --only-models model_c --data data/samples

# 6. 풀 eval (100장)
python run.py grid --config configs/grid/m4_symbol.yaml \
    --only-models model_c

# 7. 리포트 재생성 (기존 모델들 + 새 model_c가 같이 비교됨)
python run.py report --experiment m4_symbol_grid_search

# 8. 새 모델 vs 기존 best 비교
python run.py compare \
    --exp1 exp_yolov8n_pid_finetuned_7c02b90f \
    --exp2 exp_model_c_<hash>
```

**핵심**: 2~6 단계는 `--only-models model_c`만 건드리므로 기존 YOLO/GroundingDINO 결과는 그대로 유지. 7 단계에서 리포트를 재생성하면 모두 한 표에 들어감.
