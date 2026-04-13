# P&ID AI Mockup

> **목적**: 파인튜닝 전 **순수 프리트레인 상태**에서 엔드-투-엔드 파이프라인이 돌아가는지 확인 + **베이스라인 수치 확보**
> **의도**: 이 수치가 우리 프로젝트의 **출발점**이고, 이후 파인튜닝·실험 인프라 적용 후의 수치와 비교할 **기준선** 역할

---

## 파이프라인 구성

```
[M1 파일 입력]
    ↓
[M4 심볼 탐지]     ← YOLOv8n (프리트레인, COCO 80클래스)
    ↓
[M5 배관 검출]     ← OpenCV Canny + Hough Transform
    ↓
[M6 OCR]           ← EasyOCR (영문)
    ↓
[M7 Topology]      ← NetworkX 규칙 기반
    ↓
[M9 XML 출력]      ← xml.etree.ElementTree
```

**목업 제외 항목**: M2(DWG/DXF), M3(PDF), M4-b(필터링), M5-b(화살표), M10(VLM), M11(LangGraph)

---

## 설치

### 1. 가상환경 (권장)

```bash
cd mockup
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
# source .venv/bin/activate
```

### 2. 의존성 설치

```bash
pip install -r requirements.txt
```

**주의**:
- PyTorch가 자동 설치됩니다. GPU 가속을 위해서는 CUDA 버전에 맞는 PyTorch를 별도 설치해야 할 수 있습니다.
- RTX 4070 Laptop (CUDA 12.x 가정): `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121`
- 첫 실행 시 YOLOv8n weights(~6MB)와 EasyOCR 모델(~100MB)이 자동 다운로드됩니다.

---

## 사용법

### 1. 샘플 이미지 다운로드

```bash
python download_sample.py
```

Wikimedia Commons의 공개 P&ID 이미지를 `input/sample_pid.png`로 저장합니다.

**수동 준비 옵션**: 원하는 P&ID 이미지를 `input/sample_pid.png`로 직접 배치해도 됩니다.

### 2. 파이프라인 실행

```bash
python run.py
```

또는 특정 이미지로:

```bash
python run.py path/to/your_pid.png
```

### 옵션

```bash
python run.py --conf 0.1          # YOLO confidence 낮춰서 더 많이 탐지 시도
python run.py --no-gpu            # GPU 비활성화 (CPU 강제)
```

---

## 출력 결과

`output/` 디렉토리에 다음 파일이 생성됩니다:

| 파일 | 내용 |
|------|------|
| `result.xml` | 인식 결과 XML (심볼, 배관, 텍스트, Topology) |
| `result_visualized.png` | 탐지 결과 오버레이 이미지 (녹색=심볼, 파랑=배관, 빨강=텍스트) |

### XML 스키마 (초안)

```xml
<PIDDocument version="0.1-mockup">
  <Metadata>
    <SourceFile>sample_pid.png</SourceFile>
    <ParseDate>2026-04-07T15:30:00</ParseDate>
    <ImageSize width="1024" height="768"/>
    <TotalSymbols>0</TotalSymbols>
    <TotalPipes>42</TotalPipes>
    <TotalTexts>15</TotalTexts>
    <SymbolDetectionModel name="yolov8n.pt" num_classes="80" conf_threshold="0.25"/>
  </Metadata>
  <Symbols>...</Symbols>
  <Pipes>...</Pipes>
  <Texts>...</Texts>
  <Topology>
    <Connection from="SYM_001" to="SYM_002" via="PIPE_003"/>
  </Topology>
</PIDDocument>
```

**주의**: 세메스가 XML 스키마를 지정하지 않아서 우리가 정의했습니다. 프로젝트 진행하며 변경 가능.

---

## 예상 결과 (베이스라인)

### 심볼 탐지 (M4)
- **예상**: **0개 또는 거의 0개**
- **이유**: YOLOv8n은 COCO 80 클래스(사람, 자동차, 동물 등)로 학습된 모델이라 P&ID 심볼을 인식할 수 없음
- **이게 정상**: 목업의 목적은 "엔드-투-엔드 파이프라인이 동작한다"를 증명하는 것

### 배관 검출 (M5)
- **예상**: 수십~수백 개
- **이유**: Hough Transform은 도메인 무관, 직선이 있으면 검출됨
- 실제 배관 + 도면 테두리 + 기타 직선 요소 모두 잡힐 것

### OCR (M6)
- **예상**: 텍스트 수 개~수십 개
- **이유**: EasyOCR은 일반 텍스트 인식기라 P&ID 태그(V-101 등)도 인식 가능
- 태그 패턴 매칭으로 일부는 자동 분류됨

### Topology (M7)
- **예상**: **0개 연결 (심볼이 없으므로)**
- **이유**: 연결 = 심볼과 배관이 만나야 성립. 심볼이 0개라 연결도 0개
- 이게 바로 "심볼 탐지 개선의 필요성"을 보여주는 근거

---

## 우리 프로젝트의 개선 여정

| 단계 | 심볼 탐지 | 배관 | OCR | 연결 |
|------|----------|------|-----|------|
| **Mockup (현재)** | 0개 | 수십~수백 | 수 개 | 0개 |
| Phase 2: Roboflow 데이터 파인튜닝 | ? | ? | ? | ? |
| Phase 3: 세메스 데이터 추가 파인튜닝 | ? | ? | ? | ? |
| Phase 4: 전체 실험 인프라 + VLM 검증 | ? | ? | ? | ? |

보고서 작성 시 이 테이블을 **"Before → After"** 형태로 채워 넣으면 프로젝트 기여도를 명확하게 보여줄 수 있습니다.

---

## 디렉토리 구조

```
mockup/
├── README.md                    # 이 파일
├── requirements.txt             # 의존성
├── download_sample.py           # 샘플 이미지 다운로드
├── run.py                       # 파이프라인 오케스트레이터
├── modules/
│   ├── __init__.py
│   ├── m4_symbol_detect.py     # YOLOv8n 심볼 탐지
│   ├── m5_line_detect.py       # Hough 배관 검출
│   ├── m6_ocr.py               # EasyOCR
│   ├── m7_topology.py          # NetworkX Topology
│   └── m9_xml_export.py        # XML 출력
├── input/
│   └── sample_pid.png          # 입력 이미지 (다운로드)
└── output/
    ├── result.xml              # 인식 결과
    └── result_visualized.png   # 시각화
```

---

## 문제 해결

### `ModuleNotFoundError: ultralytics`
```bash
pip install ultralytics
```

### `CUDA out of memory`
```bash
python run.py --no-gpu
```

### `FileNotFoundError: input/sample_pid.png`
```bash
python download_sample.py
```
또는 `input/sample_pid.png`에 직접 이미지를 배치.

### EasyOCR 첫 실행이 매우 느림
- 처음 실행 시 모델 다운로드(~100MB)로 시간 소요. 이후는 빨라짐.

### 시각화 이미지에 한글이 깨짐
- `cv2.putText`는 한글 지원 안 됨. 목업에서는 영문 텍스트만 표시.
- 필요 시 PIL로 교체 가능 (이 버전에서는 생략).

---

## 다음 단계

1. **이 목업으로 베이스라인 수치 기록**
2. **Roboflow P&ID 데이터셋 다운로드 → 파인튜닝**
3. **파인튜닝된 weights로 이 파이프라인 재실행 → 개선 수치 확인**
4. **실험 인프라 구축 시 이 모듈들을 래퍼로 감싸 등록**
