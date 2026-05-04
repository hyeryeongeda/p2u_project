# exec_v1 설치 / 포팅 매뉴얼

다른 머신에 옮겨 동작시키는 절차. 모든 단계는 한 번만.

## 0. 시스템 요구

| 항목 | 최소 | 권장 |
|---|---|---|
| OS | Linux (Ubuntu 20.04+) / macOS / WSL2 | Linux |
| Python | 3.10+ | 3.11 |
| GPU | (CPU 만으로도 동작은 함, 매우 느림) | NVIDIA GPU (8GB+ VRAM) |
| CUDA | 11.8+ | 12.4 |
| 디스크 | 1GB (모델 동봉 포함) | 60GB+ (VLM 사용 시 +50GB) |
| 메모리 | 16GB | 32GB |

## 1. 폴더 옮기기

`exec_v1/` 폴더 통째로 대상 머신에 복사. `_pkg/` (라이브러리) 와 `models/` (YOLO .pt) 가 안에 동봉되어 있어 다른 의존 없음.

```bash
# 예시: rsync
rsync -av exec_v1/ user@target:/path/to/exec_v1/
# 또는 tar
tar czf exec_v1.tar.gz exec_v1/
scp exec_v1.tar.gz user@target:/path/to/
ssh user@target 'tar xzf /path/to/exec_v1.tar.gz -C /path/to/'
```

## 2. Python 환경

```bash
cd exec_v1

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
#   SEMES_GPU_DEVICE=0  (다중 GPU 머신은 사용할 device index)
```

설정 확인:
```bash
python config.py
```
출력에 `detect_weights / cls_weights / ess_weights` 가 모두 `exists=True` 면 OK.

## 6. (옵션) Qwen2.5-VL 다운로드

`--enable-vlm` 사용 시에만 필요. 70-80GB 디스크 필요.

### 방법 A — Hugging Face 자동 캐시 (간단)

`.env` 의 `SEMES_QWEN_PATH=Qwen/Qwen2.5-VL-72B-Instruct` 그대로 두면 첫 실행 시 자동 다운로드 (~/.cache/huggingface).

### 방법 B — 로컬 경로 명시 (권장, 캐시 위치 제어)

```bash
mkdir -p models/qwen
pip install -U huggingface_hub
huggingface-cli download Qwen/Qwen2.5-VL-72B-Instruct \
    --local-dir models/qwen/Qwen2.5-VL-72B-Instruct \
    --local-dir-use-symlinks False
```

`.env`:
```
SEMES_QWEN_PATH=./models/qwen/Qwen2.5-VL-72B-Instruct
```

### 방법 C — 더 작은 모델 (정확도 trade-off)

72B 가 무거우면 7B 로 대체:
```
SEMES_QWEN_PATH=Qwen/Qwen2.5-VL-7B-Instruct
```

## 7. Sanity check

샘플 DXF 로 m01 만 (모델 추론 없음):
```bash
python run.py --dxf path/to/sample.dxf --only m01
```
`runs/<name>/01_render/full.png` 가 생기면 OK.

전체 (VLM 제외):
```bash
python run.py --dxf path/to/sample.dxf
```

## 8. 자주 묻는 트러블슈팅

| 증상 | 원인 / 해결 |
|---|---|
| `RuntimeError: CUDA out of memory` (m02 detect) | `--detect-tile 768` 또는 `--detect-tile 0` 후 `--detect-imgsz 1280` |
| YOLO `.pt` 못 찾음 | `python config.py` 로 경로 확인. `SEMES_MODELS_DIR` env 점검 |
| `dxf_render` import error | `_pkg/sd` 가 path 에 없음. `python config.py` 단독 실행 시 import 가능한지 확인 |
| Qwen 로딩 시 OOM | `SEMES_QWEN_PATH=Qwen/Qwen2.5-VL-7B-Instruct` 로 다운그레이드, 또는 GPU 가 다른 device 면 `--enable-vlm` 빼고 사용 |
| `ezdxf` 가 DXF 파싱 실패 | DXF 버전 너무 옛 / 너무 신. AutoCAD 에서 R2018 포맷으로 다시 저장 |
| 한글 폰트 깨짐 | `apt install fonts-dejavu` (Linux). overlay 함수가 DejaVu 없으면 default 폰트로 fallback |
| `CUDA_VISIBLE_DEVICES` 무시됨 | 일부 환경에서 child shell 전파 안 됨 — `.env` 의 `SEMES_GPU_DEVICE` 가 우선 적용되도록 run.py 가 import 전에 `os.environ` 강제 설정 |

## 9. 파일 인벤토리 (배포 시 포함되어야 할 것)

```
exec_v1/
├── README.md / INSTALL.md / .env.example / requirements.txt
├── config.py / run.py
├── stages/        (.py 파일들)
├── overlays/      (.py 파일들)
├── _pkg/          (사이즈 ~수백KB)
│   ├── sd/  sc/  tm/  pc/
└── models/        (★~350MB)
    ├── symbol_detect_v7.pt          (~131MB)
    ├── symbol_cls_v1.pt             (~108MB)
    └── symbol_essential_v2.pt       (~108MB)
```

VLM 가중치 (~50GB) 는 위에 8.6 절차로 별도 다운로드.

## 10. 업그레이드

추후 버전 (exec_v2) 가 나오면 모델 .pt 만 교체하거나 폴더 통째로 교체.
구 graph.json 과 신 graph.json 은 `_doc.pipeline_modules` 비교로 호환성 판단.
