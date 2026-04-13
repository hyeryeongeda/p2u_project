# 파인튜닝 핸드오프 가이드 (동료용)

> **목적**: 본 작업자(4050 GPU)가 GPU 더 좋은 동료(4070+)에게 학습만 위임.
> **동료가 할 일**: 코드 받기 → 환경 셋업 → 데이터셋 다운로드 → 학습 실행 → **`best.pt` 파일 5개 정도만 보내기**.
> **소요 시간**: 환경 셋업 10분 + 학습 15~25분 = **약 30분~1시간**.
> **결과물 크기**: ~10 MB (압축하면 더 적음)

---

## 1. 동료가 받아야 할 것

**옵션 A — git clone (권장)**:
```bash
git clone <레포 주소> 자율
cd 자율/mockup
```

**옵션 B — 폴더 압축 전달**:
- `mockup/` 폴더 전체를 zip으로 압축해서 전달
- 단, `mockup/.venv/`, `mockup/runs/`, `mockup/datasets/`, `mockup/yolov8n.pt`, `mockup/output/` 는 **제외하고** 압축 (불필요한 파일)

핵심 파일:
```
mockup/
├── requirements.txt              ← 의존성
├── download_dataset.py           ← 데이터셋 받기
├── finetune.py                   ← 학습 스크립트
├── HANDOFF_FINETUNE.md           ← 이 문서
└── modules/                      ← (옵션) 추론 검증용
```

---

## 2. 동료 PC 사양 확인

- **GPU**: NVIDIA RTX (4070 권장, 3060 이상이면 OK)
- **VRAM**: 최소 4GB (8GB 권장)
- **OS**: Windows 10/11 또는 Linux
- **Python**: 3.10 또는 3.11 권장 (3.12도 OK)
- **디스크**: 약 5GB 여유 (모델 + 데이터셋 + 결과)
- **인터넷**: 데이터셋 다운로드용 (~수백 MB)

---

## 3. 환경 셋업 (10분)

### 3-1. 가상환경 생성
```bash
cd mockup
python -m venv .venv

# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate
```

### 3-2. PyTorch CUDA 버전 설치 (⚠️ 가장 중요)

**일반 `pip install torch`는 CPU 버전을 깔아서 학습이 매우 느립니다.** 반드시 CUDA 버전을 명시해서 설치:

```bash
# CUDA 12.x (대부분의 신규 PC)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121

# CUDA 11.x (오래된 드라이버)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu118
```

CUDA 버전 모르면: NVIDIA 제어판 → 시스템 정보 → 구성 요소 → NVCUDA64.dll 의 제품 버전 확인.

### 3-3. 나머지 의존성

```bash
pip install -r requirements.txt
```

### 3-4. 환경 점검 (한 방에 모든 항목 확인)

```bash
python check_env.py
```

이 스크립트가 다음을 자동 점검합니다:
- Python 버전
- 디스크 여유 공간
- PyTorch + CUDA 동작 + GPU 정보 + VRAM
- Ultralytics, huggingface_hub, OpenCV, NumPy, Pillow 설치
- 데이터셋 존재 여부

**기대 출력 (예시)**:
```
✅ Python 3.11.x
✅ 디스크 여유 120.5 GB
✅ torch 2.x
✅ CUDA 사용 가능
✅ CUDA 버전     : 12.1
✅ GPU           : NVIDIA GeForce RTX 4070 Laptop GPU
✅ VRAM          : 8.0 GB (충분)
✅ ultralytics 8.x
✅ huggingface_hub 0.x
🎉 환경 완벽. 'python download_dataset.py' → 'python finetune.py' 진행 가능
```

❌ 가 나오면 안내 메시지에 따라 조치 후 재실행.

---

## 4. 데이터셋 다운로드 (5~10분)

```bash
python download_dataset.py
```

**자동으로 일어나는 일**:
1. HuggingFace에서 `hamzas/digitize-pid-yolo` 다운로드 (~수백 MB)
2. `datasets/digitize_pid_raw/` 에 raw 저장
3. `datasets/digitize_pid/` 에 YOLO 표준 구조로 재정리
4. `data.yaml` 자동 생성

**완료 후 확인**:
```bash
ls datasets/digitize_pid/
# 출력: data.yaml  images/  labels/

ls datasets/digitize_pid/images/train/ | head
# 학습 이미지 수십~수백 개 표시
```

---

## 5. 파인튜닝 실행 (15~25분, 4070 기준)

### 기본 실행
```bash
python finetune.py
```

### 옵션 (필요 시)
```bash
# Epoch 수 조정 (기본 50)
python finetune.py --epochs 100

# VRAM 부족하면 배치 줄이기 (기본 16)
python finetune.py --batch 8

# 더 큰 모델로 (4070 8GB+ 가능)
python finetune.py --model yolov8s.pt --batch 8

# GPU 안 잡히면 CPU로 (느리지만 동작 확인용)
python finetune.py --device cpu --epochs 5
```

### 학습 진행 표시
```
Epoch  1/50  loss=4.32  mAP50=0.12  mAP50-95=0.04  ...
Epoch  2/50  loss=3.89  mAP50=0.18  mAP50-95=0.07  ...
...
Epoch 50/50  loss=0.43  mAP50=0.78  mAP50-95=0.51  ...
```

**중요한 지표**:
- `mAP50` — 우리가 보고서에 박을 핵심 수치 (높을수록 좋음, 0~1)
- `loss` — 낮아져야 정상

---

## 6. 결과물 확인

학습이 끝나면 `runs/finetune_digitize_pid/` 폴더가 생성됩니다:

```
runs/finetune_digitize_pid/
├── weights/
│   ├── best.pt              ← 🎯 가장 중요. 이거만 있으면 추론 가능
│   └── last.pt              ← 마지막 epoch 시점 weights
├── results.csv              ← 학습 곡선 raw 데이터
├── results.png              ← 학습 곡선 시각화 (loss, mAP 추이)
├── confusion_matrix.png     ← 클래스별 혼동 행렬
├── val_batch0_labels.jpg    ← 검증 이미지 정답
├── val_batch0_pred.jpg      ← 검증 이미지 예측 (시각화)
├── args.yaml                ← 학습 설정 박제
└── train_batch0.jpg         ← 학습 batch 샘플
```

**확인 명령**:
```bash
ls runs/finetune_digitize_pid/weights/
# best.pt last.pt

ls runs/finetune_digitize_pid/
# 위의 모든 파일들
```

---

## 7. 본 작업자에게 보내야 할 파일 (중요!)

### 필수 (최소 전송)
- ✅ **`runs/finetune_digitize_pid/weights/best.pt`** (~6 MB)
- ✅ **`datasets/digitize_pid/data.yaml`** (1 KB, 클래스 매핑 정보)

### 권장 (보고서용)
- ✅ `runs/finetune_digitize_pid/results.csv` (학습 곡선 데이터)
- ✅ `runs/finetune_digitize_pid/results.png` (학습 곡선 그림)
- ✅ `runs/finetune_digitize_pid/confusion_matrix.png` (클래스 정확도)
- ✅ `runs/finetune_digitize_pid/val_batch0_pred.jpg` (예측 샘플)
- ✅ `runs/finetune_digitize_pid/args.yaml` (재현용 학습 설정)

### 가장 쉬운 방법
**`runs/finetune_digitize_pid/` 폴더 전체를 zip으로 압축**해서 보내면 끝.
폴더 전체 크기는 보통 50~100 MB 정도입니다.

```bash
# Linux/Mac
zip -r finetune_result.zip runs/finetune_digitize_pid/

# Windows (PowerShell)
Compress-Archive -Path runs/finetune_digitize_pid -DestinationPath finetune_result.zip
```

---

## 8. 트러블슈팅

### 8-1. `CUDA out of memory`
배치 사이즈 줄이기:
```bash
python finetune.py --batch 8
# 그래도 안 되면
python finetune.py --batch 4
```

### 8-2. `data.yaml not found`
데이터셋 다운로드를 안 했거나 경로가 다름:
```bash
python download_dataset.py
# 그 후 다시
python finetune.py
```

### 8-3. `ModuleNotFoundError: ultralytics`
의존성 미설치:
```bash
pip install -r requirements.txt
```

### 8-4. HuggingFace 다운로드 실패
방화벽/프록시 문제일 수 있음. 또는 hamzas/digitize-pid-yolo 가 일시 다운된 경우.
대안: 본 작업자에게 데이터셋이 이미 있으면 zip으로 받아서 `datasets/` 에 풀기.

### 8-5. 학습이 너무 느림 (1 epoch에 5분 이상)
GPU가 안 잡혔을 가능성:
```bash
python -c "import torch; print(torch.cuda.is_available())"
```
False 면 PyTorch CUDA 버전 재설치 (3-2 단계).

### 8-6. 학습 중간에 끊기면
체크포인트가 자동 저장됨. 마지막 best.pt 부터 이어서 학습:
```bash
python finetune.py --model runs/finetune_digitize_pid/weights/last.pt --epochs 30
```

---

## 9. 본 작업자가 받은 후 할 일 (참고)

본 작업자는 받은 `best.pt`를 `mockup/weights/` 폴더에 두고:
```bash
python run.py --mode yolo --weights weights/best.pt --tag phase1_yolo_ft
```
이렇게 실행해서 같은 샘플 이미지로 추론을 돌립니다. 결과를 베이스라인과 비교해서 개선 효과를 측정합니다.

---

## 10. 한 줄 요약

> **"`pip install` 두 번 → `python download_dataset.py` → `python finetune.py` → `runs/finetune_digitize_pid/` 폴더 통째로 압축해서 보내기"**

질문 있으면 본 작업자에게 문의 주세요. 감사합니다!
