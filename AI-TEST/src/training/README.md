# P&ID 학습 인프라

`AI_파인튜닝_인프라_설계서.md` 기반의 학습 인프라. 평가 인프라(`experiments/`)와 sister 디렉토리.

## 빠른 시작

```bash
# 1. trainer 카탈로그 + 설치 상태 확인
cd training
python train.py list

# 2. 데이터셋 검증
python train.py validate --config configs/data/digitize_pid_v1.yaml

# 3. config 검증 + dry-run (실제 학습 안 함)
python train.py dry-run --config configs/finetune/m4_yolov8n.yaml

# 4. 학습 실행 (끝나면 자동으로 experiments grid yaml에 등록)
python train.py train --config configs/finetune/m4_yolov8n.yaml

# 5. 자동 등록 끄기
python train.py train --config configs/finetune/m4_yolov8n.yaml --no-register

# 6. 하이퍼파라미터 override
python train.py train --config configs/finetune/m4_yolov8n.yaml --epochs 10 --batch 4
```

GUI에서 학습하려면 experiments GUI를 띄우고 Train 탭으로:

```bash
cd ../experiments
python run.py gui --port 5173
# → 브라우저: http://127.0.0.1:5173 → Train 탭
```

## 디렉토리 구조

```
training/
├── train.py                    CLI 진입점
├── _bootstrap.py               sys.path + cv2 monkey-patch
│
├── configs/
│   ├── data/                   데이터셋 정의
│   │   ├── digitize_pid_v1.yaml
│   │   └── augmentation_default.yaml
│   └── finetune/               학습 설정
│       ├── m4_yolov8n.yaml         (RTX 4050 6GB 호환)
│       ├── m4_yolov8s.yaml         (12GB+ VRAM 필요)
│       ├── m6_trocr.yaml           (HF TrOCR + 합성 데이터)
│       ├── m7_relationformer.yaml  (stub — GT 그래프 필요)
│       └── m10_qwen_vl_lora.yaml   (24GB+ VRAM, peft 필요)
│
├── data_pipeline/
│   ├── converter.py            COCO ↔ YOLO ↔ VOC ↔ LabelMe
│   ├── validator.py            라벨 무결성 검증
│   ├── splitter.py             stratified train/val/test 분할
│   ├── version_manager.py      sha256 기반 데이터셋 스냅샷
│   ├── augmentor.py            albumentations + PIL fallback
│   └── synthetic_ocr.py        PIL로 P&ID 태그 합성 생성기
│
├── trainers/
│   ├── base.py                 BaseTrainer ABC + TrainResult
│   ├── yolo_trainer.py         ✅ ultralytics YOLO 파인튜닝
│   ├── trocr_trainer.py        ✅ HF TrOCR 파인튜닝
│   ├── vlm_lora_trainer.py     ✅ Qwen2.5-VL LoRA (peft 필요)
│   └── topology_trainer.py     ⚠️ Relationformer stub
│
├── callbacks/
│   ├── checkpoint.py           best/last/period 저장 정책
│   ├── early_stopping.py       patience monitor
│   └── metric_logger.py        CSV/JSON 실시간 로깅
│
├── reports/
│   └── training_report.py      마크다운 보고서 생성
│
├── registry_bridge.py          학습 → experiments grid yaml 자동 등록
│
├── runs/                       학습 결과 (런타임 생성)
│   └── <exp_name>/
│       ├── weights/best.pt
│       ├── results.csv
│       ├── dataset_snapshot.json
│       └── report.md
│
└── tests/                      pytest tests (47 currently passing)
```

## Trainer 매트릭스

| 모듈 | Trainer | 클래스 | 데이터 | 의존성 | 상태 |
|---|---|---|---|---|---|
| M4 detection | yolov8 | `YOLOv8Trainer` | digitize_pid (있음) | ultralytics | ✅ 완전 동작 |
| M6 OCR | trocr | `TrOCRTrainer` | 합성 (PIL 자동 생성) | transformers | ✅ 완전 동작 |
| M7 topology | relationformer | `RelationformerTrainer` | GT 그래프 (없음) | — | ⚠️ stub |
| M10 VLM | qwen_vl_lora | `QwenVLLoRATrainer` | YOLO 라벨에서 crop | peft, transformers | ✅ 완전 동작 (24GB+ VRAM) |

**완전 동작**이란 코드는 기능 완성이고 적절한 환경에서 실제 학습 가능. M10은 이 머신(RTX 4050 6GB)에서는 OOM이지만 24GB+ GPU에서 동작.

## 의존성 정책

모든 옵션 의존성은 **lazy + NotInstalledError**. 미설치 상태에서:
- `python train.py list` 에러 없이 동작
- 미설치 trainer는 `[NOT installed]` 표시 + 설치 안내
- import-time crash 절대 없음

| 기능 | 필수? | 설치 |
|---|---|---|
| ultralytics (YOLO) | M4 학습 시 | venv에 이미 있음 |
| transformers (TrOCR) | M6 학습 시 | venv에 이미 있음 |
| peft (VLM-LoRA) | M10 학습 시 | `pip install peft accelerate` |
| qwen_vl_utils | M10 학습 시 | `pip install qwen-vl-utils` |
| albumentations | 고급 증강 | `pip install albumentations` (PIL fallback 있음) |
| fiftyone | 데이터셋 시각 탐색 | `pip install fiftyone` (텍스트 stats fallback) |

## 자동 등록 흐름

학습 끝나면 `registry_bridge.py`가 `experiments/configs/grid/m4_symbol.yaml`(또는 모듈에 맞는 yaml)의 `grid.model[]`에 새 entry를 append한다:

```yaml
grid:
  model:
    - name: yolov8                      # 기존
      display: yolov8n_pid_finetuned
      weights: ../mockup/runs/finetune_local_4050/weights/best.pt
    - name: yolov8                      # ← 학습 직후 자동 추가
      display: m4_yolov8n_pid_v1
      weights: ../../../training/runs/m4_yolov8n_pid_v1/weights/best.pt
```

그 다음 GUI Run 탭을 새로고침하면 새 모델이 체크박스로 나타난다 → 그리드 평가 → leaderboard 갱신.

**중복 display name은 자동으로 `_v2`, `_v3`로 버전 bump.**

## 새 trainer 추가하기

1. `trainers/<your>_trainer.py` 작성:
   ```python
   from trainers.base import BaseTrainer, NotInstalledError, TrainResult

   class MyTrainer(BaseTrainer):
       name = "mytrainer"
       install_hint = "pip install mylib"

       def is_available(self) -> bool:
           try:
               import mylib  # noqa
               return True
           except ImportError:
               return False

       def setup(self, config): ...
       def train(self) -> dict: ...
       def evaluate(self, weights) -> dict: ...
       def export(self, weights, format="onnx"): return None
   ```

2. `trainers/__init__.py`의 `_TRAINER_REGISTRY`에 한 줄 추가:
   ```python
   "mytrainer": ("trainers.my_trainer", "MyTrainer"),
   ```

3. `configs/finetune/<my>.yaml` 작성. `model.name`을 위 키와 일치시킨다.

4. `python train.py list`로 등록 확인. `python train.py dry-run --config configs/finetune/<my>.yaml`로 setup 동작 확인.

## 새 데이터 추가하기

세메스에서 새 데이터 들어오면:

1. `configs/data/digitize_pid_v2.yaml` 새로 작성 (parent: v1 명시).
2. 포맷이 YOLO가 아니면 `data_pipeline/converter.py`로 변환:
   ```python
   from data_pipeline.converter import FormatConverter
   FormatConverter().convert(
       source_dir="path/to/labelme",
       source_fmt="labelme",
       target_dir="mockup/datasets/pid_v2",
       target_fmt="yolo",
   )
   ```
3. `python train.py validate --config configs/data/digitize_pid_v2.yaml`
4. `configs/finetune/m4_yolov8n.yaml`에서 `dataset.config`을 v2로 바꾸고 학습.

## 새 trainer 데이터 형식 (Relationformer / VLM)

### Relationformer (M7)

`data/graph_annotations/<image_name>.json`:

```json
{
  "image": "drawing_001.jpg",
  "nodes": [
    {"id": 0, "class": "valve", "bbox": [120, 200, 180, 260]},
    {"id": 1, "class": "pump", "bbox": [400, 300, 480, 380]}
  ],
  "edges": [
    {"from": 0, "to": 1, "via": "pipe_solid"}
  ]
}
```

이 형식의 어노테이션이 생기면 `topology_trainer.py`의 `train()` stub을 실제 모델 학습 루프로 채운다.

### VLM-LoRA (M10) — 데이터 자동 생성

따로 어노테이션 만들 필요 없음. YOLO 라벨에서 자동 crop:
- `dataset.config` → `digitize_pid_v1.yaml`
- 학습 시 setup() 단계에서 각 bbox를 PIL crop으로 잘라 `<run>/symbol_crops/`에 저장
- `(crop, class_name)` 쌍이 학습 입력

## 검증

```bash
# 단위 테스트 (training/)
pytest tests/ -m "not slow"

# slow 테스트 (실제 2 epoch YOLO 학습 — CUDA 필요)
pytest tests/ -m slow

# 통합: experiments/ 테스트도 포함
cd ../experiments && pytest tests/

# 전체 개수: training 47 + experiments 38 = 85 passing
```

## 기존 (mockup) 코드와의 관계

- `mockup/finetune.py`는 **건드리지 않는다**. Phase 0/0.5/1 측정 결과 보존용.
- `mockup/datasets/digitize_pid/`는 read-only로 사용. data.yaml 그대로 ultralytics에 전달.
- `mockup/runs/finetune_local_4050/`도 그대로. 비교 baseline 용도.
- 새 학습 결과는 `training/runs/<exp>/`에 저장. mockup/runs와 분리.
- experiments grid yaml의 model 엔트리가 둘을 모두 참조 가능 (`../mockup/runs/...`와 `../../../training/runs/...` 공존).

## 트러블슈팅

**`peft 미설치`** — VLM-LoRA 설정 사용 시 정상 동작. `pip install peft accelerate bitsandbytes qwen-vl-utils` 후 재시도.

**`CUDA out of memory`** — `--batch 4` 또는 `--batch 2`로 줄이거나 더 큰 GPU에서 실행. 학습 trainer는 fail-fast (CPU 폴백 안 함).

**`No graph annotations found`** — Relationformer는 GT 그래프 필요. 위 데이터 형식 참고.

**`cv2.imread returned None`** — `_bootstrap.py`가 자동 처리. 그래도 안 되면 `from modules.utils import load_image_as_bgr` 직접 호출.

**`HuggingFace 모델 다운로드 실패`** — 첫 실행 시 `~/.cache/huggingface/`에 수백 MB ~ 수 GB 다운로드. 네트워크 + 디스크 여유분 확인.

**Korean 콘솔 cp949 에러** — `set PYTHONIOENCODING=utf-8` (한 번만) 또는 `chcp 65001` (현재 cmd만).
