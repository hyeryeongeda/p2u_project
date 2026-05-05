# P&ID 추출 모델 — 포팅 매뉴얼 (uv 기반)

학습된 YOLO 모델(`weights/v21_best.pt`)로 **PDF 도면 한 장을 입력 → 심볼 검출 JSON + 오버레이 JPG**를 만드는 추론 키트.

학습은 끝나 있어서 다른 머신에서는 **추론만** 돌립니다. 학습 데이터, GT 라벨, 합성 파이프라인은 포함하지 않음.

---

## 0. 한 줄 요약

```bash
uv sync                                          # 1회 환경 설치
uv run python src/pipeline_extract.py \
    --pdf examples/your_drawing.pdf \
    --weights weights/v21_best.pt \
    --out outputs/run_001
# → outputs/run_001/ai.json, backend.json, lines.json
uv run python src/draw_overlay.py \
    outputs/run_001/ai.json examples/your_drawing.pdf \
    outputs/run_001/overlay.jpg
# → outputs/run_001/overlay.jpg
```

---

## 1. 받을 파일 (이 폴더 = `pp/`)

```
pp/
├── PORTING.md              # 이 매뉴얼
├── pyproject.toml          # uv 의존성 명세
├── weights/
│   └── v21_best.pt         # 모델 가중치 40 MB (YOLOv11m, 13 클래스)
├── src/
│   ├── pipeline_extract.py # PDF → ai.json (검출 + OCR + 라인)
│   ├── enrich.py           # ai.json → 연결관계 강화 + enrich_overlay.jpg
│   ├── draw_overlay.py     # ai.json → 깔끔한 박스 overlay JPG
│   └── dxf_to_pdf.py       # DXF → PDF 변환 (DXF 입력 처리)
└── examples/
    └── (사용자가 자기 PDF/DXF 넣는 자리)
```

> 받는 쪽에 옮길 때는 **이 `pp/` 폴더 통째로** 압축해서 전달. 가중치 외에는 모두 텍스트 파일이라 zip이면 충분.

---

## 2. 환경 요구사항

| 항목 | 권장 | 최소 |
|---|---|---|
| OS | Linux / Windows 10+ / macOS 12+ | 동일 |
| Python | 3.11 | 3.10 ~ 3.12 |
| GPU | NVIDIA 8 GB+ (CUDA 12.1) | CPU 가능 (10× 느림) |
| RAM | 16 GB | 8 GB |
| 디스크 | 5 GB (의존성 포함) | 3 GB |
| uv | 최신 | 0.4.0+ |

uv 설치 (한 번만):
```bash
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

---

## 3. 환경 설치 (uv)

`pp/` 폴더로 들어가서:

```bash
cd pp
uv sync
```

`uv sync`가 `pyproject.toml` 읽고 `.venv/`에 모든 의존성 설치. 처음 1회 5~10분.

### GPU(NVIDIA CUDA)로 돌리려면

`pyproject.toml` 열어서 `[tool.uv]` 섹션의 한 줄을 주석 해제:

```toml
[tool.uv]
extra-index-url = ["https://download.pytorch.org/whl/cu121"]
```

그리고 `paddlepaddle` → `paddlepaddle-gpu`로 변경:

```toml
"paddlepaddle-gpu>=2.6.0",   # CPU 버전 대신
```

다시 `uv sync` 실행.

GPU 인식 확인:
```bash
uv run python -c "import torch; print('cuda:', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"
```

---

## 4. 추론 실행

### 4-1. PDF → JSON (필수)

```bash
uv run python src/pipeline_extract.py \
    --pdf examples/your_drawing.pdf \
    --weights weights/v21_best.pt \
    --out outputs/run_001 \
    --device cuda:0
```

CPU만 있으면 `--device cpu`.

이 단계가 하는 일 (콘솔에 [1/7]~[7/7] 진행 표시):
1. **render**: PDF 1페이지를 300 DPI PNG로 래스터
2. **detect_drawing_boundary**: 도면 외곽 ROI 검출 (legend/title block 제외)
3. **2-stage detection**: large equipment(전체 이미지) + small symbols(SAHI 1024 타일, 30% overlap)
4. **PaddleOCR (tiled)**: 한·영 텍스트 추출
5. **symbol-text association**: 각 심볼에 가장 가까운 태그 매칭 (k=4 NN)
6. **line + graph build**: PDF vector lines (200개 이상이면) 또는 Hough fallback → 심볼 간 edge 그래프
7. **write outputs**

**산출물** (`outputs/run_001/`):
| 파일 | 내용 |
|---|---|
| `ai.json` | 메인 출력. 심볼·텍스트·엣지·연결·파이프 모두 포함 (스키마는 §6) |
| `backend.json` | backend(웹/DB) 친화 포맷으로 같은 데이터 재구성 |
| `lines.json` | 추출된 line segments raw (debug용) |

소요 시간 (도면 1장):
- GPU (RTX 4090 / H200): **30초~1분**
- CPU (M2 Pro 12-core): 10~15분

### 4-2. (선택) 연결관계 강화 + debug overlay

`pipeline_extract.py`도 기본 라인/엣지를 만들지만, 더 정밀한 파이프 추출과 디버그 시각화를 원하면:

```bash
uv run python src/enrich.py \
    --ai outputs/run_001/ai.json \
    --pdf examples/your_drawing.pdf \
    --out outputs/run_001
# → outputs/run_001/enrich_overlay.jpg + ai.json 갱신
```

`enrich_overlay.jpg`는 **개발자용 디버그 이미지** (raw pipes, junction clusters, edges, symbols 색깔로 구분). 클라이언트 보고용으로는 §4-3의 깔끔한 overlay 권장.

### 4-3. JSON → 깔끔한 overlay JPG (사람이 보기 좋은 버전)

```bash
uv run python src/draw_overlay.py \
    outputs/run_001/ai.json \
    examples/your_drawing.pdf \
    outputs/run_001/overlay.jpg
```

옵션:
- `--no-text`: 박스만 그리고 라벨 텍스트 생략 (도면이 너무 빽빽할 때)
- `--line-width 5`: 박스 굵기 (기본 3)
- `--font-size 18`: 라벨 글씨 (기본 14)
- `--dpi 200`: PDF 래스터 DPI (기본 300, JSON 좌표계와 동일하게 맞춤)

색상 팔레트는 `src/draw_overlay.py` 상단 `PALETTE` dict 수정.

### 4-4. DXF 입력 처리 (PDF 대신 .dxf로 들어왔을 때)

추론 파이프라인은 PDF 기반이라 **DXF는 먼저 PDF로 변환**해서 동일 흐름을 탑니다. 학습 데이터 D1/D2/D3가 정확히 이 방식(`ezdxf` + matplotlib backend, PDF-style 단색)으로 렌더링됐기 때문에 추론 정확도가 보존됨.

```bash
# 1) DXF → PDF
uv run python src/dxf_to_pdf.py examples/your_drawing.dxf examples/your_drawing.pdf

# 2) 그 다음은 §4-1 / §4-3과 완전히 동일
uv run python src/pipeline_extract.py --pdf examples/your_drawing.pdf \
    --weights weights/v21_best.pt --out outputs/run_dxf --device cuda:0
uv run python src/draw_overlay.py outputs/run_dxf/ai.json examples/your_drawing.pdf \
    outputs/run_dxf/overlay.jpg
```

옵션:
- `--width 2048 --height 2896`: 출력 캔버스 크기 (기본). 도면 비율이 다르면 letterbox로 fit.
- `--dpi 220`: matplotlib 렌더 DPI (기본). 더 작은 심볼이 많으면 300으로 올리고 `--width 2800` 같이 조정.

주의:
- **DWG (binary)는 직접 못 읽음**. AutoCAD/LibreCAD/ODA File Converter로 DXF (ASCII)로 export 먼저.
- 학습 때 EXCLUDE한 블록(`Template_A1`, `WM_A1` 등 title block/template) 외에 다른 이름의 보일러플레이트가 있으면 `src/dxf_to_pdf.py` 상단 `EXCLUDE_BLOCKS` set에 추가. 안 그러면 추론기가 그 영역에서 FP 만들 수 있음.
- DXF의 `INSERT.dxf.name` (블록 이름)을 직접 클래스로 매핑하면 100% 정확한 별도 파이프라인을 만들 수 있음 — 본 키트에는 미포함 (학습된 YOLO 일관 사용 노선).

DXF 한 장당 변환 시간: 1~3초. 그 후 PDF 추론은 §4-1과 동일 (GPU 30~60초).

---

## 5. 한 번에 처리하는 단축 스크립트 (권장)

매번 3줄 치기 귀찮으면 `pp/run.sh` (Mac/Linux) 또는 `pp/run.ps1` (Windows) 만들어서:

```bash
#!/usr/bin/env bash
# pp/run.sh   (PDF든 DXF든 자동 처리)
IN="$1"
OUT="outputs/$(basename "${IN%.*}")"
EXT="${IN##*.}"
if [ "$EXT" = "dxf" ] || [ "$EXT" = "DXF" ]; then
    PDF="$OUT/converted.pdf"
    mkdir -p "$OUT"
    uv run python src/dxf_to_pdf.py "$IN" "$PDF"
else
    PDF="$IN"
fi
uv run python src/pipeline_extract.py --pdf "$PDF" --weights weights/v21_best.pt --out "$OUT" --device cuda:0
uv run python src/draw_overlay.py "$OUT/ai.json" "$PDF" "$OUT/overlay.jpg"
echo "done -> $OUT"
```

```bash
chmod +x run.sh
./run.sh examples/your_drawing.pdf
```

---

## 6. 출력 파일 (`ai.json`) 스키마

```jsonc
{
  "schemaVersion": "1.0",
  "metadata": {
    "sourceFile": "your_drawing.pdf",
    "parseDate": "2026-05-04T11:30:00+09:00",
    "coordinateSystem": "image_pixel",
    "drawingExtents": { "x": 0, "y": 0, "width": 2480, "height": 3509 },
    "drawingROI":     { "x0": 130, "y0": 130, "x1": 2350, "y1": 3385 },
    "totals": { "symbols": 73, "pipes": 231, "texts": 43,
                "edges": 39, "connections": 39, "junctions": 28,
                "open_ends": 48, "orphanPipes": 17 },
    "model": "v21"
  },
  "symbols": [
    {
      "id": "S_0000",
      "bbox": { "xmin": 653, "ymin": 1379, "xmax": 671, "ymax": 1399,
                "width": 18, "height": 20 },
      "center": { "x": 662, "y": 1389 },
      "class_image": "gate_valve",       // YOLO 1차 예측
      "class_text":  "control_valve",    // 옆 OCR 태그로 보정 (있으면)
      "class_final": "control_valve",    // 최종 채택 (text_override 적용)
      "tag": "TOV21",
      "tag_parsed": { "prefix": "TOV", "num": "21", "suffix": null },
      "category": "valve",
      "ports": [ {"id":"p1","side":"top","pos":[662,1379]}, ... ],
      "conf": { "detect": 0.94 },
      "source": "yolo_v10_two_stage"
    }
  ],
  "texts":       [ /* OCR 결과 */ ],
  "edges":       [ /* 심볼-심볼 연결 */ ],
  "connections": [ /* edges와 동일, 다른 키로 노출 */ ],
  "pipes":       [ /* line segment cluster */ ],
  "endpoints":   [ /* pipe 끝점 */ ],
  "warnings":    [ /* 추출 중 경고 */ ]
}
```

`backend.json`은 같은 데이터를 frontend/DB가 즉시 쓰기 좋게 재구성한 버전 (key 이름이 camelCase, 좌표가 분리된 dict 등).

---

## 7. 클래스 정보 (13개)

| id | name | category | 비고 |
|---:|---|---|---|
| 0 | gate_valve | valve | |
| 1 | globe_valve | valve | |
| 2 | ball_valve | valve | v9까지 mAP 낮았음, v10에서 0.67로 회복 |
| 3 | check_valve | valve | |
| 4 | control_valve | valve | |
| 5 | pump | rotating | large pass |
| 6 | compressor | rotating | large pass |
| 7 | instrument | instrument | FP 많아서 conf 0.45 |
| 8 | vessel | equipment | large pass |
| 9 | heat_exchanger | equipment | large pass |
| 10 | triangle_marker | annotation | conf 0.45 |
| 11 | text_label | annotation | conf 0.50 |
| 12 | flange | fitting | conf 0.50 |

per-class confidence 기본값은 `pipeline_extract.py` 상단 `CONF_PER_CLASS` 수정.

---

## 8. 성능 기준 (포팅 후 검증용)

학습 도면 D1+D2(SEMES 스타일) 기준:
- **D1 F1 ≈ 0.91**, D2 F1 ≈ 0.80 (cls-acc 0.96~0.98)
- 한 도면당 GPU 1장 30~60초

다른 스타일 도면(D3 같은 held-out)에서는:
- **F1 ≈ 0.59** (도메인 갭). 즉 **새 클라이언트/벤더 도면이 들어오면 그 스타일 라벨 N장으로 fine-tune 권장**.

검증 절차:
1. 학습할 때 쓴 D1 PDF가 있다면 동일한 도면으로 추론 → ai.json의 symbols 70개 ± 5 정도 나오면 정상
2. 없으면 임의의 P&ID PDF로 돌려 overlay.jpg 시각 확인

---

## 9. 자주 보는 문제

### `paddleocr` 설치 실패
- Windows: `Microsoft Visual C++ 14.0 or greater is required` → Visual Studio Build Tools 설치
- Mac M1/M2: `paddlepaddle` arm64 wheel 없으면 `pip install paddlepaddle==2.5.2 --platform=manylinux2014_x86_64`로 강제. 또는 OCR 끄고(태그 매칭 비활성) 검출만 쓰는 방법도 있음 (코드 수정 필요).

### `cv2` ImportError on Linux
```bash
sudo apt install libgl1 libglib2.0-0
```

### CUDA Out Of Memory
`pipeline_extract.py` 인자에서 `--small-slice 768` (기본 1024) 또는 `--device cpu`로 폴백.

### `fitz` 경고: "MuPDF error: format error: cannot find object in xref"
PDF 일부 객체 손상. 무시해도 됨. 정 거슬리면 PDF를 `qpdf --linearize input.pdf fixed.pdf`로 전처리.

### 라인이 거의 안 잡힘 (`edges: 0`)
- PDF가 raster-only(스캔)일 가능성 → vector lines 0 → Hough fallback. Hough threshold 조정:
  ```bash
  uv run python src/enrich.py --ai ai.json --pdf x.pdf --out . \
      --res-hough-thresh 8 --res-min-len 10 --res-max-gap 12
  ```

### 박스가 도면 밖에 그려짐 / 좌표 안 맞음
`draw_overlay.py`와 `pipeline_extract.py`의 `--dpi`가 일치해야 함 (둘 다 기본 300, 건드렸으면 둘 다 같이).

### 한국어 텍스트 인식이 깨짐
`pipeline_extract.py`의 `PaddleOCR(lang=...)` 인자를 `lang="korean"`으로 (현재 자동). 영문 P&ID면 `lang="en"`이 더 빠름.

---

## 10. 모델 교체 (앞으로 더 좋은 weight 받았을 때)

`weights/` 안에 새 `.pt` 파일 넣고 `--weights weights/새파일.pt`로 호출. 같은 13 클래스라면 추가 작업 없음.

새 클래스가 추가됐다면:
1. `pipeline_extract.py` 상단 `CLASS_NAMES` 리스트 확장
2. `LARGE_CLASSES` / `SMALL_CLASSES` / `CONF_PER_CLASS` / `CATEGORY_FOR_CLASS` 갱신
3. `draw_overlay.py`의 `PALETTE`에 색 추가

---

## 11. 라이선스 / 배포 주의

- 모델 가중치(`v21_best.pt`)는 **고객사 도면으로 학습한 자산**이라 외부 배포 금지. 사내 다른 팀 전달은 OK.
- PaddleOCR / Ultralytics는 각각 Apache 2.0 / AGPL-3.0 (상업 사용 시 라이선스 확인).
- 이 매뉴얼·스크립트는 자유 수정/복사 가능.

---

## 부록 A. 빠른 동작 확인 (smoke test)

```bash
cd pp
uv sync
# 임의의 P&ID PDF 한 장을 examples/sample.pdf 로 두고
uv run python src/pipeline_extract.py --pdf examples/sample.pdf \
    --weights weights/v21_best.pt --out outputs/smoke --device cpu
# 콘솔에 [1/7]...[7/7] done. 가 나오면 성공
ls outputs/smoke/
# ai.json  backend.json  lines.json
uv run python src/draw_overlay.py outputs/smoke/ai.json examples/sample.pdf outputs/smoke/overlay.jpg
# overlay.jpg 열어서 박스가 심볼 위에 그려졌는지 확인
```

체크리스트:
- [ ] `ai.json`의 `symbols` 배열이 비어있지 않음
- [ ] `overlay.jpg`에 박스가 그려져 있고, 색깔이 클래스별로 다름
- [ ] `metadata.totals.symbols`와 `len(symbols)`가 같음
