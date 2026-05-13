# AI pipeline 설치 / 포팅 매뉴얼

다른 머신에 옮겨 동작시키는 절차. 모든 단계는 한 번만.

## 0. 시스템 요구

| 항목 | 최소 | 권장 |
|---|---|---|
| OS | Linux (Ubuntu 20.04+) / macOS / WSL2 | Linux |
| Python | 3.10+ | 3.11 |
| GPU | (CPU 만으로도 동작은 함, 매우 느림) | NVIDIA GPU (8GB+ VRAM) |
| CUDA | 11.8+ | 12.4 |
| 디스크 | 1GB (모델 동봉 포함) | 5GB (산출물 캐시 여유) |
| 메모리 | 16GB | 32GB |

## 1. 폴더 옮기기

`AI/` 폴더 통째로 대상 머신에 복사. `lib/` (라이브러리) 와 `models/` (YOLO .pt) 가 안에 동봉되어 다른 외부 의존 없음.

```bash
# 예시: rsync
rsync -av AI/ user@target:/path/to/AI/
# 또는 tar
tar czf AI.tar.gz AI/
scp AI.tar.gz user@target:/path/to/
ssh user@target 'tar xzf /path/to/AI.tar.gz -C /path/to/'
```

## 2. Python 환경

```bash
cd AI

# 가상환경
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
```

## 3. PyTorch (CUDA 빌드)

머신의 CUDA 버전에 맞춰 PyTorch 설치. requirements.txt 에는 미포함.

```bash
# CUDA 12.4
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124

# CUDA 11.8
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu118

# CPU only (디버깅 용)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

확인:
```bash
python -c "import torch; print('cuda', torch.cuda.is_available(), 'count', torch.cuda.device_count())"
```

## 4. 나머지 의존성

```bash
pip install -r requirements.txt
```

## 5. .env 설정

```bash
cp .env.example .env
# 편집:
#   AI_GPU_DEVICE=0  (다중 GPU 머신은 사용할 device index)
```

설정 확인:
```bash
python pipeline/config.py
```
출력에 `detect_weights / cls_weights / ess_weights` 가 모두 `exists=True` 면 OK.

## 6. Sanity check

샘플 DXF 로 m01 만 (모델 추론 없음):
```bash
python pipeline/run.py --dxf path/to/sample.dxf --only m01
```
`runs/<name>/01_render/full.png` 가 생기면 OK.

전체:
```bash
python pipeline/run.py --dxf path/to/sample.dxf
```

## 7. 자주 묻는 트러블슈팅

| 증상 | 원인 / 해결 |
|---|---|
| `RuntimeError: CUDA out of memory` (m02 detect) | `--detect-tile 768` 또는 `--detect-tile 0` 후 `--detect-imgsz 1280` |
| YOLO `.pt` 못 찾음 | `python pipeline/config.py` 로 경로 확인. `AI_MODELS_DIR` env 점검 |
| `dxf_render` import error | `lib/sd` 가 path 에 없음. `python pipeline/config.py` 단독 실행 시 import 가능한지 확인 |
| `ezdxf` 가 DXF 파싱 실패 | DXF 버전 너무 옛 / 너무 신. AutoCAD 에서 R2018 포맷으로 다시 저장 |
| 한글 폰트 깨짐 | `apt install fonts-dejavu` (Linux). overlay 함수가 DejaVu 없으면 default 폰트로 fallback |
| `CUDA_VISIBLE_DEVICES` 무시됨 | 일부 환경에서 child shell 전파 안 됨 — `.env` 의 `AI_GPU_DEVICE` 가 우선 적용되도록 run.py 가 import 전에 `os.environ` 강제 설정 |

## 8. 파일 인벤토리 (배포 시 포함되어야 할 것)

```
AI/
├── README.md / INSTALL.md / .env.example / requirements.txt
├── pipeline/
│   ├── config.py / run.py
│   ├── stages/        (m01..m07 .py 파일들)
│   └── overlays/      (.py 파일들)
├── lib/
│   └── sd/  sc/  tm/  pc/   (사이즈 ~수백KB)
└── models/        (★~500MB)
    ├── v21_best.pt
    ├── symbol_detect_v9.pt
    ├── symbol_essential_v2_yolov8x.pt
    ├── cls_v3_valve_binary.pt
    └── cls_v5_fine.pt
```

## 9. 업그레이드

추후 버전이 나오면 모델 `.pt` 만 교체하거나 폴더 통째로 교체.
구 `graph.json` 과 신 `graph.json` 은 `_doc.pipeline_modules` 비교로 호환성 판단.
