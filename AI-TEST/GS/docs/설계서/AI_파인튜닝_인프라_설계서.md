# AI 파인튜닝 인프라 설계서

> **목적**: P&ID 도메인 파인튜닝을 체계적으로 관리. 데이터 버전 · 학습 설정 · 평가까지 config 하나로 재현 가능하게.  
> **작성일**: 2026.04.07  
> **원칙**: 같은 config로 돌리면 같은 결과가 나와야 한다 (재현성). 데이터가 바뀌면 버전이 올라가야 한다.

---

## 1. 전체 구조

```
training/
├── configs/
│   ├── finetune/                    # 파인튜닝 설정
│   │   ├── m4_yolov8l.yaml         # M4 YOLOv8-L 파인튜닝
│   │   ├── m4_yolov8l_aug.yaml     # 증강 전략 변형
│   │   ├── m6_easyocr.yaml         # M6 OCR 파인튜닝
│   │   ├── m7_relationformer.yaml  # M7 Topology 파인튜닝
│   │   └── m10_qwen_vl.yaml        # M10 VLM 파인튜닝 (LoRA)
│   └── data/
│       ├── dataset_v1.yaml          # 데이터셋 버전별 정의
│       ├── dataset_v2.yaml
│       └── augmentation.yaml        # 증강 전략 정의
│
├── data_pipeline/                   # 데이터 준비 파이프라인
│   ├── converter.py                # 포맷 변환 (COCO ↔ YOLO ↔ VOC)
│   ├── splitter.py                 # train/val/test 분할
│   ├── augmentor.py                # 도메인 특화 증강
│   ├── validator.py                # 라벨 무결성 검증
│   └── version_manager.py          # 데이터셋 버전 관리
│
├── trainers/                        # 모델별 학습기
│   ├── base.py                     # 추상 인터페이스
│   ├── yolo_trainer.py             # YOLOv8 파인튜닝
│   ├── grounding_dino_trainer.py   # GroundingDINO 파인튜닝
│   ├── detectron2_trainer.py       # Detectron2 파인튜닝
│   ├── ocr_trainer.py              # EasyOCR/PaddleOCR 파인튜닝
│   ├── relationformer_trainer.py   # Relationformer 파인튜닝
│   └── vlm_lora_trainer.py         # VLM LoRA 파인튜닝
│
├── callbacks/                       # 학습 중 이벤트 처리
│   ├── checkpoint.py               # 체크포인트 저장 전략
│   ├── early_stopping.py           # 조기 종료
│   ├── metric_logger.py            # 메트릭 실시간 기록
│   └── notification.py             # 학습 완료 알림
│
├── runs/                            # 학습 결과 자동 저장
│   ├── m4_yolov8l_v1_20260407/
│   │   ├── config_snapshot.yaml    # 이 학습에 쓴 config 스냅샷
│   │   ├── weights/
│   │   │   ├── best.pt
│   │   │   ├── last.pt
│   │   │   └── epoch_050.pt
│   │   ├── metrics/
│   │   │   ├── train_log.csv       # epoch별 loss/metric
│   │   │   └── val_metrics.json    # 최종 검증 결과
│   │   ├── plots/
│   │   │   ├── loss_curve.png
│   │   │   ├── mAP_curve.png
│   │   │   ├── confusion_matrix.png
│   │   │   └── pr_curve.png
│   │   └── eval/                   # 학습 후 자동 평가 결과
│   │       ├── predictions/
│   │       └── failure_cases/      # 오탐/미탐 시각화
│   └── summary/
│       └── training_history.csv    # 전체 학습 이력
│
└── train.py                         # 진입점
```

---

## 2. 데이터 파이프라인 — 파인튜닝의 기초

### 데이터셋 버전 관리

P&ID 데이터는 계속 변한다. 세메스가 도면 10장 더 주면 v2, 라벨 수정하면 v3. **어떤 데이터로 학습했는지 추적 못 하면 재현 불가**.

```yaml
# configs/data/dataset_v1.yaml
dataset:
  name: "pid_semes_v1"
  version: "1.0.0"
  created: "2026-04-07"
  description: "Roboflow P&ID 1,065장 + Dataset-P&ID 합성 500장"

sources:
  - name: "roboflow_pid"
    path: "data/raw/roboflow_pid/"
    count: 1065
    format: "yolo"
    classes: 32

  - name: "dataset_pid_paliwal"
    path: "data/raw/dataset_pid_2021/"
    count: 500
    format: "coco"
    classes: 32

split:
  strategy: "stratified"          # 클래스 비율 유지 분할
  train: 0.8
  val: 0.15
  test: 0.05
  seed: 42                        # 재현성

classes:                           # 통합 클래스 맵
  0: gate_valve
  1: globe_valve
  2: check_valve
  3: ball_valve
  4: butterfly_valve
  5: control_valve
  6: safety_valve
  7: pump_centrifugal
  8: pump_positive
  9: compressor
  10: heat_exchanger
  11: tank
  12: vessel
  13: column
  14: reactor
  15: filter
  16: reducer
  17: tee
  18: elbow
  19: flange
  20: flow_indicator
  21: pressure_indicator
  22: temperature_indicator
  23: level_indicator
  24: flow_controller
  25: pressure_controller
  26: temperature_controller
  27: level_controller
  28: orifice_plate
  29: spectacle_blind
  30: steam_trap
  31: strainer
```

```yaml
# configs/data/dataset_v2.yaml
dataset:
  name: "pid_semes_v2"
  version: "2.0.0"
  created: "2026-04-15"
  description: "v1 + 세메스 제공 실도면 30장 추가"
  parent: "pid_semes_v1"          # 어디서 파생되었는지

sources:
  - name: "roboflow_pid"
    path: "data/raw/roboflow_pid/"
    count: 1065
  - name: "dataset_pid_paliwal"
    path: "data/raw/dataset_pid_2021/"
    count: 500
  - name: "semes_real"            # 신규
    path: "data/raw/semes_batch1/"
    count: 30
    format: "labelme"             # 세메스가 LabelMe로 라벨링했다고 가정
    needs_conversion: true

changelog:
  - "세메스 실도면 30장 추가 (밸브 중심)"
  - "gate_valve / globe_valve 라벨 수정 12건"
  - "소형 심볼 라벨 누락 보완 8건"
```

### 포맷 변환기

세메스가 어떤 포맷으로 줄지 모르니까, 주요 포맷 간 양방향 변환을 지원한다.

```python
# data_pipeline/converter.py

class FormatConverter:
    """COCO ↔ YOLO ↔ VOC ↔ LabelMe 양방향 변환"""
    
    SUPPORTED = ["coco", "yolo", "voc", "labelme"]
    
    def convert(self, source_dir: str, source_fmt: str, target_fmt: str, output_dir: str):
        """
        어떤 포맷이든 → 통일 중간 포맷(COCO) → 타겟 포맷
        """
        # 1. source → COCO (중간 포맷)
        if source_fmt != "coco":
            coco_data = getattr(self, f"_{source_fmt}_to_coco")(source_dir)
        else:
            coco_data = self._load_coco(source_dir)
        
        # 2. COCO → target
        if target_fmt != "coco":
            getattr(self, f"_coco_to_{target_fmt}")(coco_data, output_dir)
        else:
            self._save_coco(coco_data, output_dir)
    
    def _labelme_to_coco(self, source_dir):
        """LabelMe JSON → COCO 포맷"""
        ...
    
    def _coco_to_yolo(self, coco_data, output_dir):
        """COCO → YOLO txt 포맷 (YOLOv8 학습용)"""
        ...
    
    def _yolo_to_coco(self, source_dir):
        """YOLO txt → COCO"""
        ...
```

### 라벨 무결성 검증

학습 전에 데이터가 깨져 있으면 모든 게 무의미. 자동 검증 필수.

```python
# data_pipeline/validator.py

class LabelValidator:
    """학습 시작 전 데이터 무결성 자동 검증"""
    
    def validate(self, dataset_config: dict) -> dict:
        report = {}
        
        # 1. 기본 검증
        report['missing_images'] = self._check_missing_images()      # 라벨은 있는데 이미지 없음
        report['missing_labels'] = self._check_missing_labels()      # 이미지는 있는데 라벨 없음
        report['empty_labels'] = self._check_empty_labels()          # 라벨 파일이 비어있음
        
        # 2. bbox 검증
        report['invalid_bbox'] = self._check_bbox_bounds()           # bbox가 이미지 밖으로 삐져나감
        report['tiny_bbox'] = self._check_tiny_boxes(min_px=5)       # 5px 미만 bbox (라벨링 실수)
        report['huge_bbox'] = self._check_huge_boxes(max_ratio=0.5)  # 이미지 50% 이상 차지
        
        # 3. 클래스 검증
        report['unknown_classes'] = self._check_class_ids()          # 정의 안 된 class ID
        report['class_distribution'] = self._class_stats()           # 클래스별 개수 (불균형 체크)
        
        # 4. 중복 검증
        report['duplicate_images'] = self._check_duplicate_images()  # 해시 기반 중복 이미지
        report['overlapping_boxes'] = self._check_overlapping()      # 같은 이미지에서 bbox 과다 겹침
        
        return report
    
    def _class_stats(self) -> dict:
        """
        클래스 불균형 리포트:
        gate_valve:     312 ████████████████ (20.1%)
        globe_valve:    198 ██████████ (12.8%)
        ...
        steam_trap:       8 █ (0.5%)  ⚠️ 극소
        """
        ...
```

### P&ID 도메인 특화 증강

일반 증강(flip, rotate)은 기본이고, **P&ID에서만 의미 있는 증강**을 설계한다.

```yaml
# configs/data/augmentation.yaml
augmentation:
  # 기본 증강 (albumentations)
  basic:
    horizontal_flip: 0.5
    vertical_flip: 0.0            # P&ID는 상하 반전하면 의미 달라짐 → 끔
    rotate_90: 0.3                # 도면이 가끔 90도 회전되어 있음
    brightness_contrast: 0.2
    gaussian_noise: 0.1           # 스캔 노이즈 시뮬레이션
    jpeg_compression:             # 저품질 PDF 시뮬레이션
      quality_range: [60, 95]
      p: 0.2

  # P&ID 도메인 특화 증강
  domain:
    line_thickness_jitter:        # 선 굵기 변화 (도면마다 다름)
      range: [0.8, 1.5]          # 원본 대비 비율
      p: 0.3

    symbol_scale_jitter:          # 심볼 크기 변화
      range: [0.85, 1.15]
      p: 0.2

    background_grid:              # 격자 배경 추가 (그리드 있는 도면 시뮬레이션)
      grid_spacing: [20, 50]     # px
      grid_alpha: [0.05, 0.15]
      p: 0.2

    scan_artifact:                # 스캔 아티팩트 시뮬레이션
      shadow: 0.1                 # 가장자리 그림자
      skew_degree: [-2, 2]       # 미세 기울기
      p: 0.15

    partial_occlusion:            # 부분 가림 (접힌 도면, 스탬프)
      max_area_ratio: 0.05
      p: 0.1

  # 클래스 불균형 보정용 오버샘플링 증강
  minority_oversample:
    enabled: true
    target_min_count: 100         # 최소 100장이 되도록 소수 클래스 증강
    strategy: "mosaic"            # mosaic 합성으로 자연스럽게 증강
```

---

## 3. 학습기 (Trainer)

### 추상 인터페이스

```python
# trainers/base.py
from abc import ABC, abstractmethod

class BaseTrainer(ABC):
    """모든 파인튜닝 학습기의 공통 인터페이스"""
    
    @abstractmethod
    def setup(self, config: dict):
        """모델 로드 + 데이터 준비"""
        pass
    
    @abstractmethod
    def train(self) -> dict:
        """학습 실행, 결과 반환"""
        pass
    
    @abstractmethod
    def evaluate(self, weights: str) -> dict:
        """학습된 weights로 평가"""
        pass
    
    @abstractmethod
    def export(self, weights: str, format: str):
        """배포용 포맷 변환 (ONNX, TensorRT 등)"""
        pass
    
    def run(self, config: dict) -> dict:
        """전체 파이프라인: setup → train → evaluate"""
        self.setup(config)
        train_result = self.train()
        eval_result = self.evaluate(train_result['best_weights'])
        
        return {
            "train": train_result,
            "eval": eval_result,
            "config_snapshot": config,
        }
```

### M4 — YOLOv8 파인튜닝

```yaml
# configs/finetune/m4_yolov8l.yaml
experiment:
  name: "m4_yolov8l_semes_v1"
  description: "YOLOv8-L P&ID 심볼 탐지 파인튜닝"
  tags: ["m4", "yolov8", "symbol_detection"]

model:
  name: "yolov8"
  base_weights: "yolov8l.pt"          # COCO pretrained
  architecture: "yolov8l"             # n / s / m / l / x

dataset:
  config: "configs/data/dataset_v1.yaml"
  augmentation: "configs/data/augmentation.yaml"

training:
  epochs: 150
  batch_size: 16
  image_size: 1280                    # 타일 크기와 동일
  optimizer: "AdamW"
  lr0: 0.001                          # 초기 학습률
  lrf: 0.01                           # 최종 학습률 (cosine decay)
  warmup_epochs: 5
  weight_decay: 0.0005
  
  # 파인튜닝 전략
  freeze_backbone: 10                 # 처음 10 에폭은 backbone freeze
  unfreeze_at: 10                     # 10 에폭 후 전체 unfreeze
  
  # 조기 종료
  early_stopping:
    monitor: "val/mAP50"
    patience: 20
    min_delta: 0.001

  # 체크포인트
  checkpoint:
    save_period: 10                   # 10 에폭마다 저장
    save_best: true                   # val/mAP50 기준 best 저장
    save_last: true

device: "cuda:0"
seed: 42
```

```python
# trainers/yolo_trainer.py
from trainers.base import BaseTrainer

class YOLOTrainer(BaseTrainer):
    name = "yolov8"
    
    def setup(self, config: dict):
        from ultralytics import YOLO
        
        self.config = config
        self.model = YOLO(config['model']['base_weights'])
        
        # 데이터셋 준비 (포맷 변환 + 분할)
        self._prepare_dataset(config['dataset'])
    
    def train(self) -> dict:
        tc = self.config['training']
        
        results = self.model.train(
            data=self.data_yaml_path,         # 자동 생성된 YOLO data.yaml
            epochs=tc['epochs'],
            batch=tc['batch_size'],
            imgsz=tc['image_size'],
            optimizer=tc['optimizer'],
            lr0=tc['lr0'],
            lrf=tc['lrf'],
            warmup_epochs=tc['warmup_epochs'],
            weight_decay=tc['weight_decay'],
            freeze=tc.get('freeze_backbone', None),
            patience=tc['early_stopping']['patience'],
            seed=self.config['seed'],
            device=self.config['device'],
            project=f"runs/{self.config['experiment']['name']}",
            name="train",
        )
        
        return {
            "best_weights": str(results.save_dir / "weights" / "best.pt"),
            "last_weights": str(results.save_dir / "weights" / "last.pt"),
            "best_mAP50": results.results_dict.get('metrics/mAP50(B)', 0),
            "best_epoch": results.best_epoch,
        }
    
    def evaluate(self, weights: str) -> dict:
        model = YOLO(weights)
        metrics = model.val(data=self.data_yaml_path, split="test")
        
        return {
            "mAP50": metrics.box.map50,
            "mAP50_95": metrics.box.map,
            "precision": metrics.box.mp,
            "recall": metrics.box.mr,
            "per_class_ap": dict(zip(metrics.names.values(), metrics.box.ap50.tolist())),
        }
    
    def export(self, weights: str, format: str = "onnx"):
        model = YOLO(weights)
        model.export(format=format, imgsz=self.config['training']['image_size'])
```

### M10 — VLM LoRA 파인튜닝

VLM은 풀 파인튜닝이 비현실적이므로 **LoRA**로 경량 파인튜닝한다.

```yaml
# configs/finetune/m10_qwen_vl.yaml
experiment:
  name: "m10_qwen_vl_lora_v1"
  description: "Qwen2.5-VL P&ID 심볼 분류 LoRA 파인튜닝"
  tags: ["m10", "vlm", "lora", "classification"]

model:
  name: "qwen2.5_vl"
  base_model: "Qwen/Qwen2.5-VL-7B-Instruct"
  
  # LoRA 설정
  lora:
    r: 16                             # rank
    alpha: 32
    dropout: 0.05
    target_modules: ["q_proj", "v_proj", "k_proj", "o_proj"]
    
dataset:
  config: "configs/data/dataset_v1.yaml"
  
  # VLM 학습용 데이터 구성
  # 각 심볼 crop 이미지 + 질의-응답 쌍
  prompt_template: |
    이 P&ID 도면에서 잘라낸 심볼 이미지입니다.
    다음 중 어떤 종류의 심볼인지 분류하세요: {class_list}
    심볼 종류:
  
  # 네거티브 샘플 (심볼이 아닌 것도 학습)
  include_negatives: true
  negative_ratio: 0.1                 # 전체의 10%를 비심볼로

training:
  epochs: 20
  batch_size: 4                       # VLM은 메모리 많이 먹음
  learning_rate: 0.0002
  scheduler: "cosine"
  warmup_ratio: 0.1
  gradient_accumulation: 4            # effective batch = 16
  bf16: true                          # mixed precision
  
  early_stopping:
    monitor: "val/accuracy"
    patience: 5

device: "cuda:0"
seed: 42
```

```python
# trainers/vlm_lora_trainer.py
from trainers.base import BaseTrainer

class VLMLoRATrainer(BaseTrainer):
    name = "qwen2.5_vl_lora"
    
    def setup(self, config: dict):
        from transformers import Qwen2_5_VLForConditionalGeneration, AutoProcessor
        from peft import LoraConfig, get_peft_model
        
        self.config = config
        mc = config['model']
        
        # 베이스 모델 로드
        self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
            mc['base_model'], torch_dtype="auto", device_map="auto"
        )
        self.processor = AutoProcessor.from_pretrained(mc['base_model'])
        
        # LoRA 어댑터 장착
        lora_config = LoraConfig(
            r=mc['lora']['r'],
            lora_alpha=mc['lora']['alpha'],
            lora_dropout=mc['lora']['dropout'],
            target_modules=mc['lora']['target_modules'],
            task_type="CAUSAL_LM",
        )
        self.model = get_peft_model(self.model, lora_config)
        self.model.print_trainable_parameters()
        # → "trainable params: 12.5M || all params: 7.6B || 0.16%"
        
        # 데이터 준비: GT bbox로 crop → (이미지, 질의, 정답) 쌍 생성
        self._prepare_vlm_dataset(config['dataset'])
    
    def train(self) -> dict:
        from transformers import TrainingArguments, Trainer
        
        tc = self.config['training']
        
        training_args = TrainingArguments(
            output_dir=f"runs/{self.config['experiment']['name']}",
            num_train_epochs=tc['epochs'],
            per_device_train_batch_size=tc['batch_size'],
            learning_rate=tc['learning_rate'],
            lr_scheduler_type=tc['scheduler'],
            warmup_ratio=tc['warmup_ratio'],
            gradient_accumulation_steps=tc['gradient_accumulation'],
            bf16=tc['bf16'],
            save_strategy="epoch",
            evaluation_strategy="epoch",
            load_best_model_at_end=True,
            metric_for_best_model="accuracy",
            seed=self.config['seed'],
        )
        
        trainer = Trainer(
            model=self.model,
            args=training_args,
            train_dataset=self.train_dataset,
            eval_dataset=self.val_dataset,
            compute_metrics=self._compute_metrics,
        )
        
        trainer.train()
        
        # LoRA adapter만 저장 (수십 MB)
        best_path = f"runs/{self.config['experiment']['name']}/best_adapter"
        self.model.save_pretrained(best_path)
        
        return {"best_weights": best_path}
    
    def export(self, weights: str, format: str = "merged"):
        """LoRA adapter를 베이스 모델에 merge하여 단일 모델로 내보내기"""
        from peft import PeftModel
        
        base = Qwen2_5_VLForConditionalGeneration.from_pretrained(
            self.config['model']['base_model']
        )
        model = PeftModel.from_pretrained(base, weights)
        merged = model.merge_and_unload()
        merged.save_pretrained(f"{weights}_merged")
```

### M6 — OCR 파인튜닝

```yaml
# configs/finetune/m6_easyocr.yaml
experiment:
  name: "m6_easyocr_pid_v1"
  description: "EasyOCR P&ID 태그 인식 파인튜닝"
  tags: ["m6", "ocr", "easyocr"]

model:
  name: "easyocr"
  base_model: "en"                    # 영문 pretrained

dataset:
  # OCR 학습 데이터: (이미지 crop, 텍스트 GT) 쌍
  source: "data/ocr_crops/"
  
  # P&ID 태그 패턴으로 합성 데이터 생성
  synthetic:
    enabled: true
    count: 5000
    patterns:                         # P&ID 태그 형식
      - "V-{3digit}"                  # V-101, V-202
      - "FI-{3digit}"                # FI-301
      - "PI-{3digit}"                # PI-401
      - "TI-{3digit}"                # TI-501
      - "LI-{3digit}"                # LI-601
      - "FC-{3digit}"                # FC-301
      - "L-{3digit}-{letter}{digit}" # L-101-A3 (배관 라벨)
    fonts: ["Arial", "Courier", "ISOCPEUR"]  # CAD 폰트
    backgrounds: ["white", "grid", "noisy"]
    rotations: [0, 90, -90, 45, -45]

training:
  epochs: 50
  batch_size: 32
  learning_rate: 0.001
```

### M7 — Relationformer 파인튜닝

```yaml
# configs/finetune/m7_relationformer.yaml
experiment:
  name: "m7_relationformer_pid_v1"
  description: "Relationformer 심볼-배관 관계 추출 파인튜닝"
  tags: ["m7", "topology", "relationformer"]

model:
  name: "relationformer"
  base_weights: "weights/relationformer_pretrained.pth"
  backbone: "resnet50"

dataset:
  config: "configs/data/dataset_v1.yaml"
  
  # Topology GT: 노드(심볼) + 엣지(배관 연결) 그래프
  graph_annotation:
    format: "pid2graph"               # PID2Graph 벤치마크 포맷
    node_classes: 32
    edge_types: ["pipe_solid", "pipe_dashed", "signal_line"]

training:
  epochs: 100
  batch_size: 4
  image_size: 1024
  optimizer: "AdamW"
  lr: 0.0001
  backbone_lr: 0.00001               # backbone은 낮은 lr
  
  loss_weights:
    node_loss: 1.0                    # 심볼 위치 loss
    edge_loss: 2.0                    # 연결 관계 loss (핵심이라 가중)
    class_loss: 1.0                   # 심볼 분류 loss
```

---

## 4. 학습 파이프라인 자동화

### 전체 흐름

```
데이터 준비 → 검증 → 증강 → 학습 → 평가 → 보고서 → 실험 인프라 등록
```

```python
# train.py (진입점)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--validate-only", action="store_true")  # 데이터 검증만
    parser.add_argument("--dry-run", action="store_true")        # config 확인만, 실행 안 함
    args = parser.parse_args()
    
    config = load_config(args.config)
    
    # 1. 데이터 검증 (항상 먼저)
    validator = LabelValidator()
    report = validator.validate(config['dataset'])
    if report.has_errors():
        print("❌ 데이터 오류 발견:")
        report.print_errors()
        if not args.force:
            sys.exit(1)
    
    if args.validate_only:
        return
    
    # 2. 데이터 준비 (포맷 변환 + 증강)
    pipeline = DataPipeline(config['dataset'])
    pipeline.convert()
    pipeline.augment(config.get('augmentation'))
    pipeline.split()
    
    if args.dry_run:
        print(f"총 학습 이미지: {pipeline.train_count}")
        print(f"총 검증 이미지: {pipeline.val_count}")
        return
    
    # 3. 학습
    trainer = get_trainer(config['model']['name'])
    result = trainer.run(config)
    
    # 4. 보고서 생성
    report = TrainingReportGenerator()
    report.generate(result, output_dir=f"runs/{config['experiment']['name']}")
    
    # 5. 실험 인프라에 자동 등록 (그리드 탐색에서 바로 쓸 수 있도록)
    register_to_experiment_infra(
        model_name=config['model']['name'],
        weights=result['train']['best_weights'],
        metrics=result['eval'],
        config=config,
    )
```

### 학습 → 실험 인프라 자동 연결

파인튜닝 끝나면, 그 weights가 **실험 인프라의 그리드 탐색에 자동 등록**된다.

```python
def register_to_experiment_infra(model_name, weights, metrics, config):
    """
    파인튜닝 결과를 실험 인프라에 등록
    → 다음 그리드 탐색에서 자동으로 후보에 포함됨
    """
    registry_entry = {
        "name": f"{model_name}_finetuned_{config['dataset']['config'].split('_')[-1]}",
        "weights": weights,
        "source": "finetune",
        "dataset_version": config['dataset']['config'],
        "metrics": metrics,
        "registered_at": datetime.now().isoformat(),
    }
    
    # experiments/registry/models.json에 추가
    registry_path = "experiments/registry/models.json"
    registry = json.load(open(registry_path))
    registry.append(registry_entry)
    json.dump(registry, open(registry_path, 'w'), indent=2)
    
    print(f"✅ 실험 인프라에 등록 완료: {registry_entry['name']}")
    print(f"   → 'python run.py grid' 에서 자동으로 후보에 포함됩니다")
```

---

## 5. 학습 결과 보고서

### 자동 생성 보고서 구성

```markdown
# m4_yolov8l_semes_v1 — 학습 결과 보고서

> 모델: YOLOv8-L | 데이터: pid_semes_v1 (1,565장) | GPU: RTX 4090

## 학습 요약

| 항목 | 값 |
|------|------|
| 총 에폭 | 127 / 150 (조기 종료) |
| Best Epoch | 107 |
| 학습 시간 | 4시간 23분 |
| Best val/mAP@50 | 0.934 |

## 학습 곡선

[loss_curve.png] — train/val loss가 에폭 80 이후 수렴
[mAP_curve.png] — mAP@50이 에폭 107에서 피크

## 테스트셋 성능

| 메트릭 | Pretrained (COCO) | Finetuned (v1) | 향상 |
|--------|-------------------|----------------|------|
| mAP@50 | 0.312 | 0.934 | +199% |
| mAP@50-95 | 0.198 | 0.712 | +260% |
| Precision | 0.445 | 0.921 | +107% |
| Recall | 0.287 | 0.948 | +230% |

## 클래스별 AP (취약 클래스 하이라이트)

| 클래스 | AP@50 | 학습 샘플 수 | 판정 |
|--------|-------|-------------|------|
| gate_valve | 0.97 | 312 | 안정 |
| pump_centrifugal | 0.96 | 89 | 안정 |
| ... | | | |
| steam_trap | 0.61 | 8 | ⚠️ 데이터 부족 |
| orifice_plate | 0.58 | 11 | ⚠️ 데이터 부족 |

→ steam_trap, orifice_plate는 데이터 추가 수집 또는 증강 필요

## 실패 사례 시각화

[failure_cases/false_positive_01.png] — 배관 교차점을 tee로 오탐
[failure_cases/false_negative_01.png] — 소형 check_valve 미탐지
[failure_cases/misclass_01.png] — globe_valve ↔ gate_valve 혼동
```

---

## 6. CLI 사용법

```bash
# 데이터 검증만
python train.py --config configs/finetune/m4_yolov8l.yaml --validate-only

# 드라이런 (config 확인, 데이터 통계만 출력)
python train.py --config configs/finetune/m4_yolov8l.yaml --dry-run

# 학습 실행
python train.py --config configs/finetune/m4_yolov8l.yaml

# VLM LoRA 파인튜닝
python train.py --config configs/finetune/m10_qwen_vl.yaml

# 학습 완료 후 → 실험 인프라에서 바로 비교
python run.py grid --config configs/grid/m4_symbol.yaml
# → finetuned weights가 자동으로 후보에 포함되어 있음
```

---

## 7. 파인튜닝 → 실험 인프라 연결 흐름

```
[파인튜닝 인프라]                    [실험 인프라]
                                    
데이터 v1 준비                       
    ↓                               
YOLOv8-L 학습                       
    ↓                               
best.pt 생성 ──── 자동 등록 ────→  registry/models.json에 추가
    ↓                                   ↓
학습 보고서 생성                     그리드 탐색 시 후보에 포함
                                        ↓
세메스 도면 추가                     pretrained vs finetuned_v1 vs finetuned_v2
    ↓                               자동 비교 보고서 생성
데이터 v2 준비                       
    ↓                               
YOLOv8-L 재학습                      
    ↓                               
best_v2.pt ──── 자동 등록 ────→  v1 vs v2 성능 차이 즉시 확인
```

---

## 8. 구현 우선순위

```
Phase 1 (1~2일) — 데이터 기반
├── data_pipeline/converter.py     포맷 변환 (YOLO ↔ COCO)
├── data_pipeline/validator.py     라벨 무결성 검증
├── data_pipeline/splitter.py      train/val/test 분할
└── configs/data/dataset_v1.yaml   첫 데이터셋 정의

Phase 2 (2~3일) — M4 학습기
├── trainers/yolo_trainer.py       YOLOv8 파인튜닝
├── configs/finetune/m4_yolov8l.yaml
├── callbacks/                     체크포인트 + 조기 종료
└── 학습 → 실험 인프라 자동 등록 연결

Phase 3 (2~3일) — 나머지 학습기
├── trainers/vlm_lora_trainer.py   M10 VLM LoRA
├── trainers/ocr_trainer.py        M6 OCR
└── trainers/relationformer_trainer.py  M7 Topology

Phase 4 (1~2일) — 보고서 + 증강
├── 학습 보고서 자동 생성
├── data_pipeline/augmentor.py     P&ID 특화 증강
└── configs/data/augmentation.yaml
```

---

*데이터 버전이 올라가면 재학습, 재학습 끝나면 실험 인프라에 자동 등록, 그리드 탐색에서 즉시 비교.*
