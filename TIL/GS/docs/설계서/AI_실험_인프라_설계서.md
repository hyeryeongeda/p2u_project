# AI 실험 인프라 설계서

> **목적**: P&ID 파이프라인의 모듈별 모델 후보를 체계적으로 교체·비교하고, 그리드 탐색 결과를 자동으로 보고서로 생성하는 실험 인프라  
> **작성일**: 2026.04.07  
> **원칙**: 모델 하나 바꾸는 데 코드 수정 0줄. config만 바꾸면 실험이 돌아가야 한다.

---

## 1. 전체 구조

```
experiments/
├── configs/                    # 실험 설정 파일
│   ├── base.yaml              # 공통 기본값
│   ├── grid/                  # 그리드 탐색 정의
│   │   ├── m4_symbol.yaml     # M4 심볼 탐지 그리드
│   │   ├── m6_ocr.yaml        # M6 OCR 그리드
│   │   └── m10_vlm.yaml       # M10 VLM 그리드
│   └── runs/                  # 자동 생성된 개별 실험 config
│       ├── exp_001.yaml
│       └── exp_002.yaml
│
├── registry/                   # 모델 레지스트리
│   ├── __init__.py
│   ├── base.py                # 추상 인터페이스
│   ├── m4_detectors.py        # M4 후보 모델 래퍼
│   ├── m5_pipe_detectors.py   # M5 후보 래퍼
│   ├── m6_ocr_engines.py      # M6 후보 래퍼
│   ├── m7_topology.py         # M7 후보 래퍼
│   └── m10_vlm.py             # M10 후보 래퍼
│
├── runner/                     # 실험 실행 엔진
│   ├── grid_search.py         # 그리드 탐색 조합 생성 + 실행
│   ├── single_run.py          # 단일 실험 실행
│   └── evaluator.py           # 평가 메트릭 계산
│
├── results/                    # 실험 결과 자동 저장
│   ├── exp_001/
│   │   ├── config.yaml        # 이 실험에 사용된 config 스냅샷
│   │   ├── metrics.json       # 정량 지표
│   │   ├── predictions/       # 추론 결과 샘플
│   │   └── logs/              # 실행 로그
│   └── summary/
│       ├── leaderboard.csv    # 전체 실험 순위표
│       └── reports/           # 자동 생성 보고서
│           ├── m4_grid_report.md
│           └── m4_grid_report.html
│
├── data/                       # 평가 데이터셋
│   ├── eval_set/              # Ground Truth 포함 평가용
│   │   ├── images/
│   │   ├── labels/            # YOLO 포맷 or COCO 포맷
│   │   └── metadata.json
│   └── samples/               # 빠른 스모크 테스트용 (5~10장)
│
└── run.py                      # 진입점
```

---

## 2. 모델 레지스트리 — 갈아끼우기의 핵심

모든 모듈의 모델 후보를 **동일한 인터페이스**로 감싸서, config에서 이름만 바꾸면 교체되도록 한다.

### 추상 인터페이스

```python
# registry/base.py
from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass
class DetectionResult:
    """M4 심볼 탐지 통일 출력"""
    boxes: list       # [{"id", "class", "bbox", "confidence"}, ...]
    inference_time: float  # 초

@dataclass
class OCRResult:
    """M6 OCR 통일 출력"""
    texts: list       # [{"text", "bbox", "confidence"}, ...]
    inference_time: float

@dataclass
class VLMResult:
    """M10 VLM 통일 출력"""
    classification: str
    confidence: float
    inference_time: float


class BaseDetector(ABC):
    """M4 심볼 탐지 모델 인터페이스"""
    
    @abstractmethod
    def load(self, weights: str, device: str, **kwargs):
        """모델 로드"""
        pass
    
    @abstractmethod
    def predict(self, image, conf_threshold: float, **kwargs) -> DetectionResult:
        """추론"""
        pass
    
    @property
    @abstractmethod
    def name(self) -> str:
        pass


class BaseOCR(ABC):
    """M6 OCR 엔진 인터페이스"""
    
    @abstractmethod
    def load(self, languages: list, **kwargs):
        pass
    
    @abstractmethod
    def predict(self, image, **kwargs) -> OCRResult:
        pass


class BaseVLM(ABC):
    """M10 VLM 모델 인터페이스"""
    
    @abstractmethod
    def load(self, model_name: str, device: str, **kwargs):
        pass
    
    @abstractmethod
    def classify(self, crop_image, prompt: str, **kwargs) -> VLMResult:
        pass
```

### 구체 구현 예시 — M4 탐지 후보들

```python
# registry/m4_detectors.py
from registry.base import BaseDetector, DetectionResult

class YOLOv8Detector(BaseDetector):
    name = "yolov8"
    
    def load(self, weights, device="cuda", **kwargs):
        from ultralytics import YOLO
        self.model = YOLO(weights)
        self.device = device
    
    def predict(self, image, conf_threshold=0.3, nms_iou=0.5, **kwargs):
        results = self.model.predict(image, conf=conf_threshold, iou=nms_iou, device=self.device)
        # → 통일 포맷으로 변환
        return DetectionResult(boxes=self._parse(results), inference_time=results[0].speed['inference']/1000)


class GroundingDINODetector(BaseDetector):
    name = "grounding_dino"
    
    def load(self, weights, device="cuda", **kwargs):
        from groundingdino.util.inference import load_model
        self.model = load_model(kwargs['config_path'], weights)
        self.device = device
    
    def predict(self, image, conf_threshold=0.3, text_prompt="valve.pump.instrument", **kwargs):
        # GroundingDINO는 텍스트 프롬프트로 탐지 대상 지정
        # → 동일한 DetectionResult로 변환
        ...


class Detectron2Detector(BaseDetector):
    name = "detectron2"
    
    def load(self, weights, device="cuda", **kwargs):
        from detectron2.engine import DefaultPredictor
        from detectron2.config import get_cfg
        cfg = get_cfg()
        cfg.merge_from_file(kwargs['config_path'])
        cfg.MODEL.WEIGHTS = weights
        self.predictor = DefaultPredictor(cfg)
    
    def predict(self, image, conf_threshold=0.3, **kwargs):
        outputs = self.predictor(image)
        # → 동일한 DetectionResult로 변환
        ...


class DETRDetector(BaseDetector):
    name = "detr"
    ...


# 레지스트리 자동 등록
DETECTOR_REGISTRY = {
    "yolov8": YOLOv8Detector,
    "yolov8n": YOLOv8Detector,       # weights만 다름
    "grounding_dino": GroundingDINODetector,
    "detectron2": Detectron2Detector,
    "detr": DETRDetector,
}

def get_detector(name: str) -> BaseDetector:
    return DETECTOR_REGISTRY[name]()
```

### M6 OCR 후보 등록

```python
# registry/m6_ocr_engines.py
OCR_REGISTRY = {
    "easyocr":    EasyOCREngine,
    "paddleocr":  PaddleOCREngine,
    "tesseract":  TesseractEngine,
}
```

### M10 VLM 후보 등록

```python
# registry/m10_vlm.py
VLM_REGISTRY = {
    "qwen2.5_vl_7b":  Qwen25VLModel,
    "qwen2.5_vl_3b":  Qwen25VLModel,    # model_name만 다름
    "paligemma2":      PaliGemmaModel,
}
```

---

## 3. 그리드 탐색 설정

### M4 심볼 탐지 그리드 예시

```yaml
# configs/grid/m4_symbol.yaml
experiment:
  name: "m4_symbol_grid_search"
  description: "M4 심볼 탐지 모델 후보별 성능 비교"
  eval_dataset: "data/eval_set"
  repeat: 3                      # 각 조합 3회 반복 (분산 측정)

grid:
  model:
    - name: "yolov8"
      weights: "weights/yolov8l_pid.pt"
    - name: "yolov8"
      weights: "weights/yolov8n_pid.pt"
    - name: "grounding_dino"
      weights: "weights/groundingdino_swinb.pth"
      config_path: "configs/gdino_swinb.py"
      text_prompt: "valve.pump.tank.heat exchanger.instrument"
    - name: "detectron2"
      weights: "weights/detectron2_r101.pth"
      config_path: "configs/detectron2_r101.yaml"

  conf_threshold: [0.1, 0.2, 0.3, 0.5]
  nms_iou: [0.3, 0.5, 0.7]
  input_size: [640, 1280]         # 타일 크기

# 총 조합 수: 4모델 × 4conf × 3nms × 2size = 96 조합
# × 3회 반복 = 288 실험
```

### M6 OCR 그리드 예시

```yaml
# configs/grid/m6_ocr.yaml
experiment:
  name: "m6_ocr_grid_search"
  eval_dataset: "data/eval_set"

grid:
  model:
    - name: "easyocr"
      languages: [["en"], ["en", "ko"]]
    - name: "paddleocr"
      languages: [["en"], ["en", "korean"]]
    - name: "tesseract"
      languages: [["eng"], ["eng", "kor"]]
  
  preprocessing:
    - none
    - binarize                    # Otsu 이진화
    - deskew                      # 기울기 보정
    - binarize+deskew
```

### M10 VLM 그리드 예시

```yaml
# configs/grid/m10_vlm.yaml
experiment:
  name: "m10_vlm_grid_search"
  eval_dataset: "data/eval_set"

grid:
  model:
    - name: "qwen2.5_vl_7b"
      model_path: "Qwen/Qwen2.5-VL-7B-Instruct"
    - name: "qwen2.5_vl_3b"
      model_path: "Qwen/Qwen2.5-VL-3B-Instruct"
    - name: "paligemma2"
      model_path: "google/paligemma2-3b-pt-224"

  prompt_template:
    - "이 P&ID 심볼의 종류를 분류하세요: {class_list}"
    - "What type of P&ID symbol is this? Choose from: {class_list}"
    - "Classify this engineering symbol. Options: {class_list}. Answer with the class name only."

  crop_padding: [0, 10, 20]       # px, crop 이미지 주변 여백
  
  ensemble_weight:                # YOLO:VLM 앙상블 비율
    - [0.6, 0.4]
    - [0.5, 0.5]
    - [0.7, 0.3]
```

---

## 4. 실험 실행 엔진

### 그리드 탐색 러너

```python
# runner/grid_search.py
import itertools
import yaml
from datetime import datetime
from pathlib import Path

class GridSearchRunner:
    
    def __init__(self, grid_config_path: str):
        self.config = yaml.safe_load(open(grid_config_path))
        self.experiment_name = self.config['experiment']['name']
        self.eval_dataset = self.config['experiment']['eval_dataset']
        self.repeat = self.config['experiment'].get('repeat', 1)
    
    def generate_combinations(self) -> list[dict]:
        """그리드에서 모든 조합 생성"""
        grid = self.config['grid']
        
        # model은 리스트 그대로, 나머지는 cartesian product
        models = grid.pop('model')
        param_keys = list(grid.keys())
        param_values = list(grid.values())
        
        # 각 파라미터가 리스트가 아니면 리스트로 감싸기
        param_values = [v if isinstance(v, list) else [v] for v in param_values]
        
        combinations = []
        for model in models:
            for params in itertools.product(*param_values):
                combo = {"model": model}
                for k, v in zip(param_keys, params):
                    combo[k] = v
                combinations.append(combo)
        
        return combinations
    
    def run(self):
        """전체 그리드 실행"""
        combos = self.generate_combinations()
        total = len(combos) * self.repeat
        
        print(f"[GridSearch] {self.experiment_name}")
        print(f"[GridSearch] 총 {len(combos)} 조합 × {self.repeat}회 = {total} 실험")
        print(f"[GridSearch] 시작: {datetime.now()}")
        
        results = []
        for i, combo in enumerate(combos):
            for r in range(self.repeat):
                exp_id = f"exp_{i:04d}_r{r}"
                print(f"\n--- [{exp_id}] {combo['model']['name']} | {self._param_str(combo)} ---")
                
                result = self._run_single(exp_id, combo)
                results.append(result)
                
                # 결과 즉시 저장 (중간에 죽어도 데이터 보존)
                self._save_result(exp_id, combo, result)
        
        # 리더보드 + 보고서 생성
        self._generate_leaderboard(results)
        self._generate_report(results)
    
    def _run_single(self, exp_id: str, combo: dict) -> dict:
        """단일 실험 실행"""
        from runner.single_run import SingleRun
        
        runner = SingleRun(
            model_config=combo['model'],
            params={k: v for k, v in combo.items() if k != 'model'},
            eval_dataset=self.eval_dataset,
        )
        return runner.execute()
```

### 단일 실험 실행

```python
# runner/single_run.py
import time
from registry.m4_detectors import get_detector
from runner.evaluator import Evaluator

class SingleRun:
    
    def __init__(self, model_config: dict, params: dict, eval_dataset: str):
        self.model_config = model_config
        self.params = params
        self.eval_dataset = eval_dataset
    
    def execute(self) -> dict:
        # 1. 모델 로드
        model = get_detector(self.model_config['name'])
        model.load(
            weights=self.model_config['weights'],
            device="cuda",
            **{k: v for k, v in self.model_config.items() if k not in ('name', 'weights')}
        )
        
        # 2. 평가 데이터셋 순회
        evaluator = Evaluator(self.eval_dataset)
        
        all_preds = []
        total_time = 0
        
        for image, gt_labels in evaluator.iter_samples():
            result = model.predict(
                image,
                conf_threshold=self.params.get('conf_threshold', 0.3),
                nms_iou=self.params.get('nms_iou', 0.5),
            )
            all_preds.append(result)
            total_time += result.inference_time
        
        # 3. 메트릭 계산
        metrics = evaluator.compute_metrics(all_preds)
        metrics['total_inference_time'] = total_time
        metrics['avg_inference_time'] = total_time / len(all_preds)
        
        return {
            "model": self.model_config['name'],
            "params": self.params,
            "metrics": metrics,
        }
```

### 평가기 (Evaluator)

```python
# runner/evaluator.py
import numpy as np
from pathlib import Path

class Evaluator:
    """COCO-style mAP + 커스텀 P&ID 메트릭"""
    
    def __init__(self, dataset_path: str):
        self.dataset_path = Path(dataset_path)
        self.images = sorted((self.dataset_path / "images").glob("*.png"))
        self.labels = self.dataset_path / "labels"
    
    def iter_samples(self):
        """(이미지, GT 라벨) 쌍 반환"""
        for img_path in self.images:
            import cv2
            image = cv2.imread(str(img_path))
            label_path = self.labels / f"{img_path.stem}.txt"
            gt = self._load_gt(label_path)
            yield image, gt
    
    def compute_metrics(self, predictions: list) -> dict:
        """전체 예측에 대한 메트릭 계산"""
        return {
            # 표준 메트릭
            "mAP_50": self._compute_map(predictions, iou=0.5),
            "mAP_50_95": self._compute_map(predictions, iou_range=(0.5, 0.95)),
            "precision": self._compute_precision(predictions),
            "recall": self._compute_recall(predictions),
            "f1": self._compute_f1(predictions),
            
            # P&ID 특화 메트릭
            "class_accuracy": self._per_class_accuracy(predictions),   # 클래스별 정확도
            "small_symbol_recall": self._small_obj_recall(predictions), # 소형 심볼 재현율
            "confusion_matrix": self._confusion_matrix(predictions),   # 클래스 간 혼동 행렬
            
            # 실용 메트릭
            "gpu_memory_mb": self._measure_gpu_memory(),
            "model_size_mb": self._measure_model_size(),
        }
```

---

## 5. 자동 보고서 생성

### 리더보드 (CSV)

```
# results/summary/leaderboard.csv
rank,exp_id,model,conf,nms,input_size,mAP_50,mAP_50_95,precision,recall,f1,avg_time_ms,gpu_mb
1,exp_0012,yolov8l,0.3,0.5,1280,0.934,0.712,0.921,0.948,0.934,45.2,2048
2,exp_0008,yolov8l,0.2,0.5,1280,0.928,0.705,0.903,0.955,0.928,44.8,2048
3,exp_0031,grounding_dino,0.3,0.5,1280,0.891,0.681,0.912,0.871,0.891,312.5,3584
4,exp_0024,detectron2,0.3,0.5,1280,0.887,0.698,0.935,0.845,0.887,128.3,2816
5,exp_0044,yolov8n,0.3,0.5,640,0.823,0.614,0.856,0.793,0.823,12.1,512
...
```

### 마크다운 보고서 자동 생성

```python
# runner/report_generator.py

class ReportGenerator:
    
    def generate(self, experiment_name: str, results: list) -> str:
        """마크다운 보고서 자동 생성"""
        
        report = f"# {experiment_name} — 그리드 탐색 결과 보고서\n\n"
        report += f"> 생성일: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        report += f"> 총 실험 수: {len(results)}\n\n"
        
        # 1. 요약 (최고 성능 조합)
        best = max(results, key=lambda r: r['metrics']['mAP_50'])
        report += "## 최고 성능 조합\n\n"
        report += f"| 항목 | 값 |\n|------|----|\n"
        report += f"| 모델 | {best['model']} |\n"
        report += f"| mAP@50 | {best['metrics']['mAP_50']:.3f} |\n"
        report += f"| 추론 속도 | {best['metrics']['avg_inference_time']*1000:.1f} ms |\n\n"
        
        # 2. 모델별 비교 차트 데이터
        report += "## 모델별 성능 비교\n\n"
        report += self._model_comparison_table(results)
        
        # 3. 파라미터 민감도 분석
        report += "## 파라미터 민감도\n\n"
        report += self._parameter_sensitivity(results)
        
        # 4. 클래스별 성능
        report += "## 클래스별 성능 (Best 모델 기준)\n\n"
        report += self._per_class_table(best)
        
        # 5. 속도-정확도 트레이드오프
        report += "## 속도-정확도 트레이드오프\n\n"
        report += self._speed_accuracy_table(results)
        
        # 6. 실패 사례 분석
        report += "## 주요 실패 사례\n\n"
        report += self._failure_analysis(best)
        
        # 7. 권장 사항
        report += "## 권장 사항\n\n"
        report += self._recommendations(results)
        
        return report
```

### 보고서 출력 예시

```markdown
# m4_symbol_grid_search — 그리드 탐색 결과 보고서

> 생성일: 2026-04-10 15:32
> 총 실험 수: 288

## 최고 성능 조합

| 항목 | 값 |
|------|------|
| 모델 | YOLOv8-L |
| weights | yolov8l_pid.pt |
| conf_threshold | 0.3 |
| nms_iou | 0.5 |
| input_size | 1280 |
| mAP@50 | 0.934 |
| mAP@50-95 | 0.712 |
| 추론 속도 | 45.2 ms/image |
| GPU 메모리 | 2,048 MB |

## 모델별 성능 비교

| 모델 | Best mAP@50 | Avg mAP@50 | Best F1 | Avg Speed (ms) | GPU (MB) |
|------|-------------|------------|---------|----------------|----------|
| YOLOv8-L | 0.934 | 0.891 | 0.934 | 45.2 | 2,048 |
| YOLOv8-N | 0.823 | 0.789 | 0.823 | 12.1 | 512 |
| GroundingDINO | 0.891 | 0.854 | 0.891 | 312.5 | 3,584 |
| Detectron2 | 0.887 | 0.862 | 0.887 | 128.3 | 2,816 |
| DETR | 0.845 | 0.801 | 0.842 | 95.7 | 2,304 |

## 파라미터 민감도

### conf_threshold 영향 (YOLOv8-L 기준)

| conf | precision | recall | mAP@50 | 판정 |
|------|-----------|--------|--------|------|
| 0.1 | 0.812 | **0.971** | 0.928 | recall 최대, FP 다수 |
| 0.2 | 0.903 | 0.955 | 0.928 | 균형 양호 |
| **0.3** | **0.921** | 0.948 | **0.934** | **최적** |
| 0.5 | 0.967 | 0.878 | 0.901 | precision 높지만 miss 증가 |

## 클래스별 성능 (YOLOv8-L, conf=0.3)

| 클래스 | AP@50 | 탐지 수 | GT 수 | 비고 |
|--------|-------|---------|-------|------|
| gate_valve | 0.97 | 45 | 44 | 안정 |
| globe_valve | 0.95 | 28 | 29 | 안정 |
| check_valve | 0.91 | 15 | 16 | 소형 심볼 1개 miss |
| pump | 0.96 | 12 | 12 | 완벽 |
| heat_exchanger | 0.88 | 8 | 9 | 대형 심볼 bbox 부정확 |
| flow_indicator | 0.82 | 22 | 27 | **취약** — 소형, OCR과 혼동 |
| pressure_indicator | 0.79 | 18 | 24 | **취약** — FI와 혼동 빈번 |
| reducer | 0.85 | 10 | 11 | 배관 겹침 영역에서 miss |

## 권장 사항

1. **주력 모델**: YOLOv8-L (conf=0.3, nms=0.5, size=1280)
2. **계기류(FI/PI) 약점 보완**: M10 VLM 검증을 계기류 클래스에 집중 투입
3. **GPU 제약 시**: YOLOv8-N (mAP 0.82) — 속도 3.7배, 메모리 1/4
4. **제로샷 필요 시**: GroundingDINO — 학습 없이 mAP 0.89 달성
```

---

## 6. CLI 사용법

```bash
# 단일 모델 평가
python run.py eval --model yolov8 --weights weights/yolov8l_pid.pt --data data/eval_set

# 그리드 탐색 실행
python run.py grid --config configs/grid/m4_symbol.yaml

# 그리드 탐색 (GPU 2개 병렬)
python run.py grid --config configs/grid/m4_symbol.yaml --gpus 0,1

# 보고서만 재생성 (이미 실험 완료된 결과로)
python run.py report --experiment m4_symbol_grid_search

# 두 실험 결과 비교
python run.py compare --exp1 exp_0012 --exp2 exp_0031

# 스모크 테스트 (샘플 데이터로 빠르게 확인)
python run.py eval --model yolov8 --weights weights/yolov8l_pid.pt --data data/samples --quick
```

---

## 7. 모듈별 탐색 대상 정리

| 모듈 | 탐색 대상 | 후보 수 | 주요 하이퍼파라미터 | 예상 조합 수 |
|------|-----------|---------|---------------------|-------------|
| M4 심볼 탐지 | 모델 아키텍처 | 5 (YOLOv8-L/N, GDINO, Detectron2, DETR) | conf, nms, input_size | ~96 |
| M5 배관 검출 | 알고리즘 | 3 (Hough, Deep Hough, Skeleton) | minLineLength, maxLineGap, edge_threshold | ~54 |
| M6 OCR | 엔진 | 3 (EasyOCR, PaddleOCR, Tesseract) | language, preprocessing | ~24 |
| M7 Topology | 방식 | 3 (Rule, Relationformer, Hybrid) | buffer_px, iou_merge | ~18 |
| M10 VLM | 모델 | 3 (Qwen-7B/3B, PaliGemma) | prompt, crop_padding, ensemble_weight | ~81 |

---

## 8. 실험 추적 통합 (선택)

로컬 CSV/JSON 기반이 기본이지만, 규모가 커지면 MLOps 도구 연동 가능:

| 도구 | 용도 | 연동 코드 |
|------|------|-----------|
| **MLflow** (추천) | 실험 추적, 모델 레지스트리, 비교 UI | `mlflow.log_metrics(metrics)` |
| Weights & Biases | 실험 추적 + 시각화 | `wandb.log(metrics)` |
| TensorBoard | 학습 곡선 시각화 | `SummaryWriter` |

```python
# runner/tracker.py — MLflow 연동 예시
import mlflow

class ExperimentTracker:
    def __init__(self, experiment_name: str, backend: str = "local"):
        if backend == "mlflow":
            mlflow.set_experiment(experiment_name)
        self.backend = backend
    
    def log_run(self, exp_id: str, config: dict, metrics: dict):
        if self.backend == "mlflow":
            with mlflow.start_run(run_name=exp_id):
                mlflow.log_params(self._flatten(config))
                mlflow.log_metrics(metrics)
        
        # 항상 로컬에도 저장 (백업)
        self._save_local(exp_id, config, metrics)
```

---

## 9. 구현 우선순위

```
Phase 1 (1~2일) — 뼈대
├── registry/base.py        인터페이스 정의
├── registry/m4_detectors.py  YOLOv8 래퍼 1개만
├── runner/single_run.py    단일 실행
├── runner/evaluator.py     mAP 계산
└── run.py                  CLI 진입점

Phase 2 (2~3일) — 그리드 탐색
├── runner/grid_search.py   조합 생성 + 순차 실행
├── configs/grid/m4_symbol.yaml
└── results/summary/leaderboard.csv 자동 생성

Phase 3 (1~2일) — 보고서
├── runner/report_generator.py
└── 마크다운 + HTML 보고서 템플릿

Phase 4 (필요 시) — 확장
├── 나머지 모듈 래퍼 (M5, M6, M7, M10)
├── GPU 병렬 실행
└── MLflow 연동
```

---

*모델 하나 바꿀 때 코드 수정 0줄 — config.yaml만 고치면 실험이 돌아간다.*
