# exec_v1 — P&ID DXF → graph 파이프라인

DXF 한 장 입력하면 풀 PNG 렌더 → YOLO 심볼 검출/분류 → 텍스트 매칭 →
배관 추출/연결 그래프까지 한 번에 산출. v1 stamp.

```
python run.py --dxf path/to/foo.dxf
```

## 산출물

```
runs/<name>/
├── 01_render/        full.png, full_classify.png, meta.json, overlay.png
├── 02_detect/        pred.json, pred_clean.json, overlay.png
├── 03_classify/      classified.json (7-class), essential.json, overlay.png
├── 04_text_match/    texts.json, match_nn.json [, match_vlm.json], overlay.png
├── 05_pipe/          raw.json, filtered.json, chained.json, overlay.png
├── 06_assoc/         assoc_nn.json, pipe_text.json, pipe_groups.json, overlay.png
├── 07_graph/         graph.json (★최종 통합), overlay.png
└── run_meta.json     실행 인자 + stage 별 timing
```

`07_graph/graph.json` 가 frontend 에 바로 먹일 수 있는 통합 스키마. nodes(symbols) + edges(pipes) + groups(union-find). 자세한 schema 는 graph.json 의 `_doc` 필드 참조.

## 빠른 시작

1. 의존성 설치 — [INSTALL.md](INSTALL.md) 참조
2. (옵션) `.env` 생성 — `cp .env.example .env` 후 GPU/경로 조정
3. 실행

```bash
# 기본 (VLM 미사용 — 빠름, 텍스트 매칭 정확도 ~60-80%)
python run.py --dxf input/sample.dxf

# 이름 지정
python run.py --dxf input/sample.dxf --name myrun

# VLM 보강 (Qwen 50GB 다운로드 필요 — INSTALL.md 참조)
python run.py --dxf input/sample.dxf --enable-vlm

# 특정 stage 부터 (이전 stage 캐시 재사용)
python run.py --dxf input/sample.dxf --name myrun --from m05

# 특정 stage 만
python run.py --dxf input/sample.dxf --name myrun --only m07
```

## 주요 옵션

| 옵션 | 기본 | 설명 |
|---|---|---|
| `--dxf` | (필수) | 입력 DXF 경로 |
| `--name` | `<basename>_<ts>` | 출력 폴더 이름 |
| `--enable-vlm` | OFF | Qwen2.5-VL 보강 (m04). 설치 후만 사용 가능 |
| `--from STAGE` | — | m01..m07 중 하나, 그 부터 실행 |
| `--only STAGE` | — | 그 stage 만 실행 |
| `--detect-conf` | 0.25 | YOLO confidence 임계 |
| `--detect-tile` | 1024 | tile inference size (0=전체 한 번에) |
| `--text-max-dist` | 200 | 텍스트-심볼 매칭 거리 (px) |
| `--assoc-tol-px` | 50 | pipe endpoint-symbol 매칭 거리 (px) |
| `--pipe-eps-px` | 10 | endpoint chaining 거리 (px) |

전체 옵션은 `python run.py --help`.

## 환경변수

`.env` 또는 export 로 설정. 기본값은 `.env.example` 참조.

```
SEMES_GPU_DEVICE=0          # CUDA device index
SEMES_OUTPUT_DIR=./runs     # 산출물 루트
SEMES_MODELS_DIR=./models   # YOLO .pt 디렉터리
SEMES_QWEN_PATH=Qwen/Qwen2.5-VL-72B-Instruct
```

## 폴더 구조

```
exec_v1/
├── README.md / INSTALL.md
├── .env.example
├── requirements.txt
├── config.py            # 환경변수 로딩 + sys.path 부트스트랩
├── run.py               # 단일 entry point
├── stages/              # m01..m07 단계별 모듈
├── overlays/            # (예약, 현재 비어있음)
├── _pkg/                # bundled lib (semes/<module>/lib 사본)
│   ├── sd/              # symbol_detect 의 lib
│   ├── sc/              # symbol_classify 의 lib
│   ├── tm/              # text_match 의 lib
│   └── pc/              # pipe_connection 의 lib
├── models/              # YOLO 학습된 .pt (3개 동봉)
└── runs/                # 산출물
```

`_pkg/` 와 `models/` 가 동봉되어 있어 외부 머신으로 통째 복사 후 설치만 하면 동작.

## 알려진 한계

- 방향성 (in/out) 추정 미구현 — pump 화살표 / Hi·Lo 라벨 활용 필요
- cls_v1 7-class 정확도 ~0.61 — `category` 는 hint, ground-truth 아님
- off-page reference (다른 도면 참조) 미해석
- `--assoc-tol-px=50` 모든 심볼 동일 — 큰 TANK / 작은 valve 구분 X
- VLM 미사용 시 텍스트-심볼 매칭률 60-80%, VLM 사용 시 80-95% (모델 다운로드 + GPU 메모리 부담)
