# P&ID AI 파이프라인 — 모듈 설계서

> **프로젝트**: AI 기반 P&ID 도면 자동 인식 및 UI 자동 생성 솔루션  
> **작성일**: 2026.04.06  
> **목적**: 모듈 간 경계를 철저히 분리하여, 버그 발생 시 원인 모듈을 즉시 특정할 수 있도록 설계

---

## 모듈 전체 맵

```
[M1 파일 입력] → [M2 CAD 파싱] → [M3 이미지 렌더링] → [M4 심볼 탐지]
                                                            ↓
                                                    [M4-b 객체 필터링]
                                                            ↓
[M9 JSON 출력] ← [M8 구조화] ← [M7 Topology] ← [M5-b 화살표 방향] ← [M6 OCR] ← [M5 배관 검출]
                                                            ↓
                                               [M10 VLM 검증] (조건부)
```

| 모듈 | 이름 | AI 여부 | 담당 |
|------|------|---------|------|
| M1 | 파일 입력 및 형식 분기 | ❌ | Infra |
| M2 | CAD 파싱 (DWG/DXF) | ❌ | BE |
| M3 | PDF 이미지 렌더링 | ❌ | BE / FE |
| M4 | 심볼 탐지 | ✅ | AI |
| M4-b | 객체 필터링 | ❌ (규칙 기반) | BE / AI |
| M5 | 배관(선) 검출 | ❌ (고전 CV) | BE |
| M5-b | 화살표 방향 감지 | ❌+✅ 혼합 | BE / AI |
| M6 | OCR 텍스트 인식 | ✅ | AI |
| M7 | Topology 분석 | ✅ + ❌ 혼합 | AI + BE |
| M8 | 데이터 구조화 | ❌ | BE |
| M9 | JSON 출력 및 전송 | ❌ | Infra |
| M10 | VLM 검증 (조건부) | ✅ | AI |
| M11 | LangGraph 오케스트레이션 | ❌ | Infra |

---

## M1. 파일 입력 및 형식 분기

### 역할
사용자가 업로드한 파일의 확장자를 판별하고, 적절한 전처리 모듈(M2 또는 M3)로 라우팅한다.

### AI 여부
❌ 아님. 단순 조건 분기 로직.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 사용자 업로드 파일 (.dwg, .dxf, .pdf) | 파일 경로 + 형식 플래그 |

### 기술 스택

| 기술 | 용도 | 라이선스 |
|------|------|----------|
| Python pathlib / os | 확장자 판별 | 표준 라이브러리 |
| gRPC / REST API | WPF에서 파일 수신 | Apache 2.0 |

### 분기 규칙

```
if 확장자 == .dwg:
    M1-a: ODA File Converter로 DXF 변환 → M2로 전달
elif 확장자 == .dxf:
    바로 M2로 전달
elif 확장자 == .pdf:
    M3로 전달
else:
    에러 반환 ("지원하지 않는 형식")
```

### 버그 발생 시 체크포인트
- 파일이 정상적으로 수신되었는가? (파일 크기, 해시 검증)
- 확장자 판별이 정확한가? (.DWG 대문자 등 예외 처리)
- ODA 변환 시 에러 코드 반환 여부

---

## M2. CAD 파싱 (DWG/DXF)

### 역할
DXF 파일을 파싱하여 도면 내 모든 객체(Line, Block, Text, Layer)를 구조화된 데이터로 추출한다.

### AI 여부
❌ 아님. 파일 포맷 규격에 따른 규칙 기반 파싱.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| .dxf 파일 경로 | 파싱 결과 딕셔너리 (entities, layers, blocks) |

### 기술 스택

| 기술 | 용도 | 라이선스 | 비고 |
|------|------|----------|------|
| ezdxf | DXF 파일 파싱 (Line, Arc, Circle, Block, Text, MText, Layer 추출) | MIT | AutoCAD 2018+ (AC1032) 이상 완전 지원 |
| ODA File Converter | DWG → DXF 변환 | 무료/독점 | 상용 배포 시 라이선스 확인 필요 (Q6-2) |
| LibreDWG | ODA 대안 (DWG 직접 파싱) | GPLv3 | ODA 라이선스 불가 시 백업 옵션 |

### 추출 대상

| 엔티티 타입 | 추출 정보 | 용도 |
|-------------|-----------|------|
| LINE | 시작점(x1,y1), 끝점(x2,y2), 레이어 | 배관 후보 |
| ARC / CIRCLE | 중심, 반지름, 레이어 | 심볼 일부 (펌프 등) |
| INSERT (Block) | 블록 이름, 삽입 위치, 스케일, 회전 | 심볼 후보 (밸브 등) |
| TEXT / MTEXT | 텍스트 내용, 위치, 높이 | 태그, 라벨, 주석 |
| LAYER | 레이어 이름, 색상, 선 종류 | 객체 분류 힌트 |

### 버그 발생 시 체크포인트
- ezdxf 버전과 DXF 파일 버전 호환성
- Block 참조가 재귀적으로 중첩된 경우 (nested block) 처리 여부
- 좌표계: WCS(World Coordinate System) vs OCS 변환 정확성
- 레이어가 OFF/FROZEN 상태인 객체 포함 여부

---

## M3. PDF 이미지 렌더링

### 역할
PDF 형식의 P&ID 도면을 고해상도 이미지(PNG)로 변환하여 AI 모듈(M4, M5, M6)의 입력으로 제공한다.

### AI 여부
❌ 아님. PDF 렌더링 엔진.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| .pdf 파일 경로 | PNG 이미지 (DPI 300+), 페이지별 |

### 기술 스택

| 기술 | 용도 | 라이선스 | 비고 |
|------|------|----------|------|
| PyMuPDF (fitz) | PDF → 고해상도 이미지 렌더링 | AGPL-3.0 | DPI 300 권장, A1 도면은 400 이상 |
| pdf2image + Poppler | PyMuPDF 대안 | GPL | Poppler 별도 설치 필요 |
| Pillow | 이미지 후처리 (리사이즈, 타일링) | MIT-like | 대형 도면 타일 분할 시 사용 |

### 타일링 전략 (대형 도면용)
A1 이상 도면은 한 번에 YOLO에 넣으면 해상도가 부족하므로, 겹침(overlap) 포함 타일로 분할한다.

```
타일 크기: 1280 × 1280 px
겹침 영역: 각 방향 128px (10%)
→ 타일 경계에 걸린 심볼 누락 방지
→ 후처리에서 NMS(Non-Maximum Suppression)로 중복 제거
```

### 버그 발생 시 체크포인트
- DPI가 너무 낮으면 작은 심볼이 뭉개짐 (최소 300 DPI)
- 벡터 PDF vs 래스터 PDF 구분 (벡터는 ezdxf 경로가 더 나을 수 있음)
- 다중 페이지 PDF 처리 여부
- 색상 모드: CMYK → RGB 변환 필요 여부

---

## M4. 심볼 탐지

### 역할
도면 이미지에서 P&ID 심볼(밸브, 펌프, 계기 등)의 위치(bbox)와 종류(class)를 탐지한다.

### AI 여부
✅ 딥러닝 객체 검출 모델.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 도면 이미지 (PNG, 타일 단위) | bbox 좌표 + class ID + confidence score 리스트 |

### 모델 후보 전수 목록

| 모델 | 방식 | 라이선스 | 장점 | 단점 | 채택 여부 |
|------|------|----------|------|------|-----------|
| **YOLOv8-L** | CNN 기반 1-stage 검출 | AGPL-3.0 | P&ID 분야 실적 최다, mAP 93% 달성 사례, 실시간 추론 | fine-tuning 데이터 300장+ 필요 | ⭐ **주력 모델** |
| YOLOv8-N | YOLOv8 경량 버전 | AGPL-3.0 | CPU 환경에서 사용 가능 | 정확도 하락 | CPU-only 배포 시 대안 |
| GroundingDINO | 텍스트 프롬프트 기반 오픈셋 탐지 | Apache 2.0 | 학습 없이 텍스트로 탐지 대상 지정 가능, 세메스 커스텀 심볼 대응 | 추론 속도 느림 | PoC / 보조 탐지용 |
| Detectron2 (R-CNN) | 2-stage 검출 | Apache 2.0 | 정밀도 높음, instance segmentation 가능 | YOLO 대비 느림 | 정밀도 극대화 필요 시 |
| DETR / Deformable DETR | Transformer end-to-end | Apache 2.0 | NMS 불필요, 전역 관계 학습 | 학습 데이터 많이 필요, 수렴 느림 | 실험적 비교 대상 |
| SSD MobileNet v2 | 경량 검출 | Apache 2.0 | 모바일/엣지 배포 | 정확도 낮음 | 미채택 |

### 학습 데이터

| 데이터셋 | 규모 | 특징 | 용도 |
|----------|------|------|------|
| Roboflow P&ID Symbols | 1,065장 + pretrained 모델 | 32개 심볼 클래스 | YOLOv8 fine-tuning 베이스 |
| Dataset-P&ID (Paliwal 2021) | 합성 500장 | 32 심볼 클래스, 합성 데이터 | 데이터 증강 보조 |
| PID2Graph (2025) | 실제 P&ID | 그래프 레벨 GT 포함, 유일한 공개 벤치마크 | M7 Topology 학습/평가 |
| OPEN100 | 실제 핵에너지 설비 | 복잡한 실제 도면 | 일반화 성능 테스트 |
| 세메스 제공 도면 | 미확인 (Q1-3) | 실제 타깃 도메인 | 도메인 적응 fine-tuning |

### 후처리
- NMS(Non-Maximum Suppression): IoU 0.5 기준 중복 bbox 제거
- 타일 경계 병합: 겹침 영역에서 동일 심볼 중복 탐지 제거
- Confidence 필터: 0.7 미만 → M10(VLM 검증)으로 전달

### 버그 발생 시 체크포인트
- 입력 이미지 해상도가 학습 시 해상도와 크게 다른 경우 (resize 문제)
- 클래스 ID 매핑 오류 (학습 시 labels.yaml과 추론 시 불일치)
- NMS threshold가 너무 높으면 겹친 심볼 하나가 제거됨
- 타일 경계에서 심볼이 잘려서 미탐지되는 경우

---

## M4-b. 객체 필터링

### 역할
M4가 탐지한 심볼 리스트에서 **오탐(False Positive)**을 걸러내고, **맥락상 의미 없는 탐지 결과를 제거**한다.  
YOLO는 범례, 도면 프레임, 배관 교차점 등 비심볼 요소도 심볼로 잡아내는 경우가 많으므로, 이 모듈에서 도메인 규칙 기반으로 정제한다.

### AI 여부
❌ 규칙 기반 (일부 통계적 이상 탐지 포함 가능).

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| M4 심볼 리스트 (bbox + class + confidence) + 도면 이미지 | 필터링된 심볼 리스트 + 제거 로그 |

### 필터링 규칙

#### 1. 기하학적 필터 (크기·비율 이상치 제거)

```python
for sym in detections:
    area = sym.w * sym.h
    aspect = max(sym.w, sym.h) / min(sym.w, sym.h)

    # 비정상적으로 작은 bbox → 노이즈
    if area < MIN_SYMBOL_AREA:          # 예: 100 px²
        remove(sym, reason="too_small")

    # 비정상적으로 큰 bbox → 도면 프레임·범례 블록 오탐
    if area > MAX_SYMBOL_AREA:          # 예: 이미지 면적의 5%
        remove(sym, reason="too_large")

    # 극단적 종횡비 → 배관 선분을 심볼로 오탐
    if aspect > MAX_ASPECT_RATIO:       # 예: 8:1 이상
        remove(sym, reason="extreme_aspect_ratio")
```

#### 2. 공간 영역 필터 (범례·타이틀 블록 영역 제외)

```
도면 하단/우하단에 범례(Title Block) 영역이 존재
→ 이 영역 내 탐지된 심볼은 실제 공정 심볼이 아닌 범례 아이콘
→ 범례 영역 좌표(고정 비율 또는 자동 탐지)로 마스킹하여 제외
```

| 방법 | 설명 |
|------|------|
| 고정 비율 제외 | 도면 하단 15%, 우측 20% 영역을 범례로 간주 → 해당 영역 심볼 제거 |
| 자동 탐지 | 직선 검출(Hough)로 큰 직사각형 프레임 찾기 → 내부를 범례로 분류 |
| 밀도 기반 | 심볼이 과도하게 밀집된 영역 → 범례 아이콘 목록일 가능성 |

#### 3. 맥락 기반 필터 (배관·심볼 간 의미 검증)

```
for sym in detections:
    # 배관 근처에 있지 않은 밸브 → 오탐 가능성 높음
    if sym.class in PIPE_MOUNTED_CLASSES:  # 밸브, 레듀서 등
        if not has_nearby_pipe(sym, pipe_segments, buffer=15px):
            flag(sym, reason="valve_without_pipe", action="downgrade_conf")

    # 동일 위치에 다른 클래스로 중복 탐지 → 높은 confidence 것만 유지
    overlaps = find_overlapping(sym, detections, iou_threshold=0.6)
    if overlaps:
        keep_highest_confidence(sym, overlaps)

    # 클래스별 기대 크기 범위 벗어남 → 의심
    expected = CLASS_SIZE_STATS[sym.class]  # 학습 데이터 통계
    if not expected.min_area <= sym.area <= expected.max_area:
        flag(sym, reason="size_mismatch", action="downgrade_conf")
```

**배관 맥락이 희미한 탐지 제거 기준**:
- 배관 선분 위에 있지 않은 inline 심볼(밸브, 트랩 등) → 제거 또는 confidence 대폭 하향
- 배관 끝점과 연결되지 않는 고립 심볼 → 경고 플래그
- 계기류(FI, PI 등)가 배관에서 50px 이상 떨어져 있으면 → 의심

#### 4. DXF 교차 검증 (M2 결과 활용, DXF 경로인 경우)

```
M2에서 추출한 Block INSERT 리스트와 M4 탐지 결과를 비교:
- DXF Block과 M4 심볼이 같은 위치에 있으면 → 신뢰도 상승
- M4에만 있고 DXF Block이 없으면 → 오탐 가능성 → confidence 하향
- DXF Block에만 있고 M4에 없으면 → 미탐(miss) → 강제 추가 후 M10 검증
```

### 출력 구조

```python
{
    "filtered_symbols": [...],       # 필터 통과한 심볼
    "removed": [                     # 제거된 심볼 + 사유 (디버깅용)
        {"id": "SYM_047", "class": "gate_valve", "reason": "extreme_aspect_ratio"},
        {"id": "SYM_051", "class": "pump", "reason": "in_legend_area"},
    ],
    "downgraded": [                  # confidence 하향 조정된 심볼
        {"id": "SYM_012", "original_conf": 0.82, "adjusted_conf": 0.55, "reason": "valve_without_pipe"},
    ]
}
```

### 파라미터 (config.yaml에 추가)

```yaml
filter:
  min_symbol_area: 100          # px², 이하 제거
  max_symbol_area_ratio: 0.05   # 이미지 면적 대비 비율, 초과 제거
  max_aspect_ratio: 8.0         # 초과 시 배관 오탐으로 판단
  legend_exclude:
    method: "fixed_ratio"       # "fixed_ratio" | "auto_detect"
    bottom_ratio: 0.15
    right_ratio: 0.20
  context:
    pipe_mounted_buffer: 15     # px, inline 심볼의 배관 근접 판정 거리
    overlap_iou: 0.6            # 중복 탐지 판정 IoU
    instrument_max_distance: 50 # px, 계기류-배관 최대 거리
  dxf_cross_validation: true    # DXF 경로일 때 교차 검증 활성화
```

### 버그 발생 시 체크포인트
- MIN/MAX 크기 threshold가 도면 스케일(DPI)에 맞지 않으면 정상 심볼을 제거함 → DPI별 자동 스케일링 필요
- 범례 영역 자동 탐지가 실패하면 실제 공정 영역 심볼을 제거할 수 있음
- 배관 근접 판정(has_nearby_pipe)은 M5보다 먼저 실행되므로, 간이 배관 검출(Canny + Hough 경량 버전)을 M4-b 내부에서 선행해야 함
- DXF 좌표 → 이미지 좌표 변환 오류 시 교차 검증이 전부 불일치로 나옴
- 제거 로그를 반드시 남겨서, 과필터링 시 원인 추적 가능하게 할 것

---

## M5. 배관(선) 검출

### 역할
도면에서 배관 라인을 검출하고, 각 라인의 시작점·끝점·경유 좌표를 추출한다.

### AI 여부
❌ 고전적 컴퓨터 비전 알고리즘. (단, Deep Hough Transform 사용 시 ✅)

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 도면 이미지 + M4 심볼 bbox (심볼 영역 마스킹용) | 라인 세그먼트 리스트 (시작점, 끝점, 선 종류) |

### 기술 스택

| 기술 | 방식 | 라이선스 | 장점 | 단점 | 채택 여부 |
|------|------|----------|------|------|-----------|
| **Progressive Probabilistic Hough Transform** | 고전 CV (OpenCV) | Apache 2.0 | 빠르고 안정적, 파라미터 튜닝으로 충분한 성능 | 곡선 파이프 미지원, 점선 구분 어려움 | ⭐ **주력** |
| Deep Hough Transform | DL 기반 선 검출 | CC BY-NC | 의미론적 선 검출, 복잡한 배경에서 우수 | 비상용 라이선스, 학습 필요 | 정확도 부족 시 대안 |
| Skeletonization (scikit-image) | 픽셀 단위 세선화 | BSD | 상세한 경로 추출 | 노이즈에 민감, 느림 | 보조 도구 |
| DBSCAN 클러스터링 | 점선 세그먼트 병합 | BSD (scikit-learn) | 끊긴 점선을 하나의 라인으로 복원 | 파라미터 민감 | 점선 배관 처리용 |
| Shapely | 공간 관계 분석 | BSD | 선-심볼 교차·근접 판정, 버퍼 연산 | 기하 연산 전용 | 연결점 판정 보조 |

### 처리 흐름

```
1. M4의 심볼 bbox 영역을 마스킹(제거) → 배관만 남긴 이미지 생성
2. Canny Edge Detection → 이진 에지 이미지
3. Hough Transform → 직선 세그먼트 추출
4. 세그먼트 병합: 일정 각도·거리 이내의 연속 세그먼트를 하나로 합침
5. 점선 처리: DBSCAN으로 짧은 세그먼트 클러스터를 점선 라인으로 복원
6. 선 종류 분류: 실선/점선/이중선 판별 (규칙 기반)
```

### 버그 발생 시 체크포인트
- 심볼 마스킹이 불완전하면 심볼 내부 선이 배관으로 오탐
- Hough 파라미터 (minLineLength, maxLineGap)가 도면 스케일에 안 맞으면 과검출/미검출
- 곡선 파이프 (엘보우, 곡관)는 Hough로 검출 불가 → 별도 처리 필요
- DXF 파싱 경로(M2)에서는 LINE 엔티티를 직접 가져올 수 있으므로, 이미지 경로와 결과 비교 가능

---

## M6. OCR 텍스트 인식

### 역할
도면 내 텍스트(태그, 라벨, 주석)를 인식하고, 해당 텍스트를 가장 가까운 심볼 또는 배관에 매핑한다.

### AI 여부
✅ 딥러닝 OCR 모델.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 도면 이미지 + M4 심볼 bbox + M5 배관 세그먼트 | 텍스트 리스트 (내용, 위치, 매핑된 심볼/배관 ID) |

### 모델 후보

| 모델 | 라이선스 | 장점 | 단점 | 채택 여부 |
|------|----------|------|------|-----------|
| **EasyOCR** | Apache 2.0 | 80+ 언어 지원, 설치 간편, P&ID 태그(V-101 등) 인식 양호 | 회전된 텍스트 약함 | ⭐ **주력** |
| PaddleOCR | Apache 2.0 | 산업 도면 적용 사례 존재, 회전 텍스트 지원 | Baidu 생태계 의존 | EasyOCR 성능 부족 시 대안 |
| Tesseract | Apache 2.0 | 전통 OCR, 가볍고 안정적 | 도면 폰트에서 정확도 낮음 | 미채택 |
| Qwen2.5-VL (M10) | Apache 2.0 | OCR 난이도 높은 텍스트를 VLM으로 재인식 가능 | 추론 비용 높음 | 보조 (M10과 통합) |

### 텍스트-심볼 매핑 로직 (규칙 기반, AI 아님)

```
for 각 인식된 텍스트 T:
    1. T의 bbox 중심점 계산
    2. 모든 심볼 bbox와의 거리 계산
    3. 가장 가까운 심볼 S를 찾음 (거리 < threshold)
    4. T를 S의 tag/label로 매핑
    5. 매핑 안 된 텍스트 → 배관 라벨 또는 일반 주석으로 분류
```

### 후처리
- P&ID 태그 정규식 매칭: `V-\d{3}`, `FI-\d{3}`, `PI-\d{3}` 등 패턴으로 태그 유형 자동 분류
- 중복 인식 제거: 동일 영역에서 여러 번 인식된 텍스트 병합
- 인코딩: 한글 포함 시 UTF-8 강제

### 버그 발생 시 체크포인트
- 도면 배경 패턴(격자 등)이 텍스트로 오인식되는 경우
- 회전된 텍스트 (45°, 90°) 미인식 → PaddleOCR로 전환 또는 이미지 회전 전처리
- 텍스트-심볼 매핑에서 거리 threshold가 너무 크면 엉뚱한 심볼에 태그가 붙음
- DXF 경로에서는 TEXT/MTEXT 엔티티를 직접 가져올 수 있으므로 OCR 결과와 교차 검증 가능

---

## M5-b. 화살표 방향 감지

### 역할
배관에 부착된 화살표(화살촉)를 검출하고, 각 배관 세그먼트에 **흐름 방향**을 부여한다.
이 모듈이 없으면 M7이 만든 그래프는 무방향 그래프(Graph)에 머무르지만, 이 모듈이 있으면 **방향 그래프(DiGraph)**가 된다. P&ID의 본질이 "어디서 어디로 유체가 흐르는가"이므로 방향 정보는 필수다.

### AI 여부
🟡 **하이브리드**. 주력은 고전 CV(템플릿 매칭 + 윤곽 분석), 미검출분은 YOLO 소형 객체 탐지(`arrow_head` 클래스)로 보완한다.

### 왜 M5 직후가 아니라 M6 뒤인가?
화살표는 보통 5~15px의 작은 삼각형이다. 심볼·텍스트 영역을 모두 마스킹한 상태에서 판정해야 오탐이 극적으로 줄어든다. 따라서 **M4 심볼 bbox + M6 텍스트 bbox 둘 다 마스킹 완료한 시점**에서 실행한다.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 도면 이미지 + M4 심볼 bbox + M5 라인 세그먼트 + M6 텍스트 bbox | 라인 세그먼트별 방향 벡터 (head_xy, tail_xy, confidence) |

출력 스키마 예시:
```json
{
  "segment_id": "L_0421",
  "direction": {
    "tail": [1240, 880],
    "head": [1560, 880],
    "confidence": 0.91,
    "source": "template_match"
  }
}
```
`source`는 `template_match` / `yolo_arrowhead` / `dxf_leader` / `inferred_by_rule` 중 하나.

### 기술 스택

| 기술 | 방식 | 역할 | 라이선스 | 채택 여부 |
|------|------|------|----------|-----------|
| **cv2.matchTemplate** | 다중 스케일·회전 템플릿 매칭 | 표준 화살촉 검출 | Apache 2.0 | ⭐ 주력 |
| **cv2.approxPolyDP** | 삼각형 윤곽 근사 | 템플릿 누락분 보완 | Apache 2.0 | ⭐ 주력 |
| **YOLOv8 (arrow_head 클래스)** | 소형 객체 탐지 | 템플릿·윤곽 모두 실패 시 fallback | AGPL | 보조 |
| **Shapely** | 선-점 근접성 판정 | 화살촉 → 라인 매칭 | BSD | 보조 |
| **ezdxf LEADER/DIMENSION** | DXF 방향 주석 파싱 | DXF 경로 교차 검증 | MIT | DXF 경로 전용 |

### 처리 흐름

```
1. 마스킹 이미지 준비
   - 원본 이미지에서 M4 심볼 bbox, M6 텍스트 bbox 모두 블랭크 처리
   - 남은 픽셀 = 순수 배관 + 화살촉 + 소량 노이즈

2. 화살촉 후보 추출
   2-a. 다중 스케일 템플릿 매칭
        - 기본 템플릿 8종 (0°, 45°, 90°, 135°, 180°, 225°, 270°, 315°)
        - 스케일: 0.7x, 1.0x, 1.3x
        - confidence ≥ 0.75인 좌표를 후보로
   2-b. 윤곽 기반 보완
        - findContours → approxPolyDP(epsilon=2%)
        - 꼭짓점 3개 + 면적 15~400px 범위를 삼각형 후보로
        - 한 변이 나머지 두 변보다 짧으면 "화살촉" (밑변 vs 꼭짓점 구조)
   2-c. YOLO fallback (옵션)
        - 2-a와 2-b 모두 신뢰도 낮은 영역에서만 실행
        - arrow_head 전용 경량 모델 (nano)

3. 화살촉 → 라인 매칭
   for 각 화살촉 A:
       - A의 꼭짓점 좌표 (apex)와 밑변 중점 (base) 계산
       - 모든 라인 세그먼트 중 base에서 가장 가까운 것을 선택 (dist < 8px)
       - 방향 벡터 = base → apex
       - 해당 라인의 direction 필드에 기록

4. 방향 미검출 라인 처리
   - source="inferred_by_rule"로 표시하고 M7에 넘김
   - M7이 도메인 규칙으로 추정 (예: 펌프 토출측 → 배관 시작점)

5. DXF 교차 검증 (DXF 경로일 때만)
   - ezdxf에서 LEADER, DIMENSION, MTEXT 중 화살표 속성을 가진 엔티티 추출
   - 이미지 기반 판정 결과와 불일치 시 DXF 우선 (단, 로그 남김)
```

### 엣지 케이스 & 대응

| 케이스 | 문제 | 대응 |
|--------|------|------|
| 양방향 화살표 | 한 라인에 양쪽 화살촉 | `direction.bidirectional=true` 플래그 + 양끝 좌표 모두 저장 |
| 심볼 내부 화살표 (펌프 아이콘 등) | 심볼 자체의 의미 도형을 오탐 | 마스킹 철저히, 심볼 bbox 내부 후보는 무조건 탈락 |
| 곡선 배관 화살표 | 직선 라인이 없어 매칭 실패 | 가장 가까운 polyline 세그먼트에 할당 |
| 점선(시그널) 화살표 | 실선 배관과 의미 다름 | M5의 선 종류 분류 결과 참조, 시그널은 별도 레이어로 |
| 화살표가 너무 작음 (<5px) | 템플릿·YOLO 모두 실패 | `undirected` 표시 후 M7 도메인 규칙에 위임 |
| 다중 해상도 도면 | 고정 템플릿 크기로 실패 | M3 렌더링 DPI 메타데이터를 받아 템플릿 스케일 동적 조정 |

### 버그 발생 시 체크포인트
- 심볼/텍스트 마스킹이 불완전 → 심볼·글자 내부 삼각형 도형이 화살표로 오탐
- 템플릿 confidence threshold 너무 낮음 → 배관 교차점의 T자 형태를 화살표로 오탐
- 화살촉 → 라인 매칭 거리가 과하면 엉뚱한 라인에 방향 부여
- 양방향 화살표를 놓치면 M7에서 사이클이 끊어짐
- DXF에 LEADER가 있는데 이미지에는 렌더링이 생략된 경우 → DXF 우선 처리 경로 확인

### M7과의 인터페이스
M5-b의 출력은 M7의 DiGraph 생성 단계에서 소비된다:
- `direction.confidence ≥ 0.7` → DiGraph 엣지로 직접 반영
- `direction.confidence < 0.7` 또는 `inferred_by_rule` → M7 도메인 규칙 단계로 이관
- `bidirectional=true` → DiGraph에 양방향 엣지 2개 추가

---

## M7. Topology 분석

### 역할
M4(심볼), M5(배관), M6(텍스트) 결과를 종합하여, 심볼 간 배관 연결 구조(그래프)를 추출한다.  
**이 모듈이 전체 파이프라인에서 가장 난이도가 높다.**

### AI 여부
✅ + ❌ 혼합. Relationformer는 AI, NetworkX 그래프 구성은 규칙 기반.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 심볼 리스트(M4) + 배관 세그먼트(M5) + 텍스트 매핑(M6) + **방향 벡터(M5-b)** | NetworkX **DiGraph** (노드=심볼, 방향 엣지=흐름 있는 배관) |

### 기술 스택 — 두 가지 경로

#### 경로 A: 규칙 기반 (Rule-based)

| 단계 | 기술 | 설명 |
|------|------|------|
| 1. 연결점 판정 | Shapely (BSD) | 배관 세그먼트의 끝점이 심볼 bbox 내부 또는 근접(buffer 5px)하면 연결 |
| 2. 그래프 구성 | NetworkX **DiGraph** (BSD) | 심볼을 노드로, M5-b의 방향 벡터에 따라 방향 엣지로 그래프 생성 |
| 3. 방향 보정 | 도메인 규칙 | M5-b에서 `inferred_by_rule`로 남은 엣지를 심볼 종류로 추정 (펌프 토출측, 밸브 상류 등) |
| 4. 경로 탐색 | NetworkX shortest_path / topological_sort | 두 심볼 간 배관 경로 추적, 흐름 순서 정렬 |
| 5. 연결성 검증 | NetworkX is_weakly_connected | 그래프가 끊어진 곳이 없는지 확인 (방향 무시) |
| 6. 사이클 탐지 | NetworkX simple_cycles | 재순환 루프 식별 (정상: 냉각 루프 / 비정상: 방향 오류) |

**방향 추론 도메인 규칙 (M5-b가 놓친 엣지 대상)**:
- 펌프(pump) → 토출측이 출구, 흡입측이 입구
- 제어 밸브(control_valve) → 상류/하류는 공정 흐름에 따름
- 탱크/베셀(tank, vessel) → 바닥 배출이 출구, 측면 유입이 입구
- 센서/계기(FI, PI, TI) → 무방향 (측정용이라 흐름 없음, 엣지 자체 제외)
- 추론 불가 시 → 무방향 엣지로 남기고 M10 VLM에 위임

#### 경로 B: AI 기반 (Relationformer)

| 기술 | 라이선스 | 설명 |
|------|----------|------|
| **Relationformer** | Apache 2.0 | 이미지에서 심볼(노드)과 배관(엣지)를 **동시에** 추출하는 트랜스포머 모델. 규칙 기반 대비 edge 검출 정확도 +25% |
| Azure P&ID Digitization | MIT | Microsoft가 공개한 End-to-end 레퍼런스. YOLO + Hough + NetworkX 조합. 전체 파이프라인 코드 참고용 |
| pyDEXPI | AGPL | DEXPI 표준 그래프를 NetworkX로 변환. TU Delft 2025 최신 |

### 권장 전략: A + B 하이브리드

```
1. 경로 A(규칙 기반)로 우선 그래프 구성
2. Relationformer(경로 B)로 독립적으로 그래프 추출
3. 두 그래프를 비교:
   - 일치하는 엣지 → 확정
   - A에만 있는 엣지 → confidence 낮게 표시
   - B에만 있는 엣지 → confidence 낮게 표시
   - 둘 다 없는 연결 → 누락 가능성 플래그
```

### 벤치마크 데이터

| 데이터셋 | 특징 | 용도 |
|----------|------|------|
| PID2Graph (2025) | 그래프 레벨 Ground Truth 포함, 유일한 공개 벤치마크 | Topology 정확도 평가 |

### 버그 발생 시 체크포인트
- 배관 세그먼트의 끝점이 심볼 bbox에서 살짝 벗어난 경우 (buffer 크기 조정)
- T자 분기점: 하나의 배관이 세 방향으로 갈라지는 경우 처리
- 배관이 다른 배관과 교차하지만 연결은 아닌 경우 (크로스오버) 구분
- Relationformer 학습 데이터와 세메스 도면 스타일 차이에 의한 성능 저하
- 그래프에 고립 노드(연결 없는 심볼)가 있으면 경고 출력
- **방향 일관성 검증**: 펌프 토출측 엣지가 역방향으로 잡혀 있거나, 탱크에서 역류가 감지되면 M5-b 재실행 또는 M10 VLM 검증 트리거

---

## M8. 데이터 구조화

### 역할
M4~M7의 결과를 통합하여 JSON 출력용 통합 데이터 모델로 정규화한다.

### AI 여부
❌ 아님. 데이터 변환 로직.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 심볼 리스트 + 배관 리스트 + 텍스트 매핑 + Topology 그래프 | 통합 데이터 모델 (Python dict / dataclass) |

### 데이터 모델 구조 (초안, 세메스 확인 후 확정)

```json
{
  "metadata": {
    "source_file": "semes_A3_rev4.dwg",
    "parse_date": "2026-04-06T14:32:00",
    "page_size": "A3",
    "total_symbols": 33,
    "total_pipes": 28
  },
  "symbols": [
    {
      "id": "SYM_001",
      "class": "gate_valve",
      "class_id": 3,
      "tag": "V-101",
      "bbox": { "x": 144, "y": 142, "w": 22, "h": 26 },
      "center": { "x": 155, "y": 155 },
      "confidence": 0.94,
      "layer": "VALVE-GATE",
      "connections": ["PIPE_001", "PIPE_002"]
    }
  ],
  "pipes": [
    {
      "id": "PIPE_001",
      "line_tag": "L-101-A3",
      "type": "solid",
      "points": [
        { "x": 48, "y": 155 },
        { "x": 144, "y": 155 }
      ],
      "connected_symbols": ["SYM_001", "SYM_002"]
    }
  ],
  "annotations": [
    {
      "id": "ANN_001",
      "text": "FI-301",
      "type": "instrument_tag",
      "position": { "x": 159, "y": 80 },
      "mapped_to": "SYM_005"
    }
  ],
  "topology": {
    "nodes": ["SYM_001", "SYM_002", "SYM_003"],
    "edges": [
      { "source": "SYM_001", "target": "SYM_002", "pipe": "PIPE_001" },
      { "source": "SYM_002", "target": "SYM_003", "pipe": "PIPE_002" }
    ]
  },
  "warnings": [
    {
      "type": "low_confidence",
      "symbol_id": "SYM_012",
      "confidence": 0.52,
      "message": "심볼 분류 확신도 낮음, 수동 검증 필요"
    }
  ]
}
```

### 버그 발생 시 체크포인트
- 심볼 ID 중복 발생 여부
- connections 배열과 topology.edges 간 정합성
- 좌표계 통일: DXF 좌표(mm 단위) vs 이미지 좌표(px 단위) 혼재 방지
- confidence 필드 누락 시 기본값 처리

---

## M9. JSON 출력 및 전송

### 역할
M8의 통합 데이터를 JSON 파일로 저장하고, gRPC/REST를 통해 WPF UI로 전송한다.

### AI 여부
❌ 아님. 직렬화 + 통신.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 통합 데이터 모델 (M8) | JSON 파일 + gRPC 응답 |

### 기술 스택

| 기술 | 용도 | 라이선스 |
|------|------|----------|
| json (Python 표준) | JSON 직렬화 | 표준 라이브러리 |
| gRPC + protobuf | WPF ↔ Python 통신 | Apache 2.0 |
| FastAPI (대안) | REST API 서버 | MIT |

### 전송 방식

```
옵션 A: gRPC (권장)
  - protobuf 스키마로 타입 안전성 확보
  - 스트리밍 지원 → 분석 진행률 실시간 전달 가능
  - C# gRPC 클라이언트가 .NET에서 잘 지원됨

옵션 B: REST (대안)
  - 구현 단순
  - JSON 직접 전달
  - WebSocket으로 진행률 전달
```

### 버그 발생 시 체크포인트
- JSON 직렬화 시 NaN, Infinity 값 처리 (Python float 특수값)
- gRPC protobuf 스키마와 실제 데이터 불일치
- 대용량 JSON (심볼 500개+) 전송 시 타임아웃
- 한글 텍스트 인코딩 (UTF-8 강제)

---

## M10. VLM 검증 (조건부)

### 역할
M4에서 confidence가 낮은(< 0.7) 심볼에 대해, VLM(Vision Language Model)로 crop 이미지를 재분류하여 정확도를 보완한다.

### AI 여부
✅ 비전 언어 모델.

### 입력 / 출력

| 입력 | 출력 |
|------|------|
| 저confidence 심볼의 crop 이미지 + "이 기호는 무엇인가요?" 프롬프트 | 재분류 결과 (class + VLM confidence) |

### 모델 후보

| 모델 | 라이선스 | 장점 | 단점 | 채택 여부 |
|------|----------|------|------|-----------|
| **Qwen2.5-VL** | Apache 2.0 | 제로샷 분류 가능, 한국어 프롬프트 지원 | 추론 느림 (GPU 필수), 모델 크기 큼 | ⭐ **주력** |
| PaliGemma 2 | Apache 2.0 | 경량, 탐지 품질 평가 연구 실적 (2025) | 한국어 제한적 | 대안 |
| GPT-4o | 상용 | 최고 성능, 복잡한 심볼도 이해 | 비용 높음, API 의존, 보안 이슈(Q7-2) | PoC 테스트용만 |
| Gemini 2.5 Pro | 상용 | P&ID Q&A 사례 존재 | GPT-4o와 동일한 제약 | PoC 테스트용만 |

### 앙상블 로직

```python
final_confidence = (yolo_conf * 0.6) + (vlm_conf * 0.4)

if final_confidence >= 0.7:
    분류 확정
elif final_confidence >= 0.5:
    warnings에 "low_confidence" 추가, UI에 노란색 플래그
else:
    warnings에 "unrecognized" 추가, UI에 빨간색 플래그
```

### 호출 조건 (비용 절감)
- M4 confidence < 0.7인 심볼에 대해서만 호출
- 일반적으로 전체 심볼의 10~20%만 해당
- 전체 심볼에 VLM을 돌리면 속도·비용이 비효율적

### 버그 발생 시 체크포인트
- VLM이 P&ID 심볼을 전혀 모르는 경우 (도메인 외 응답)
- crop 이미지가 너무 작아서 VLM이 인식 못하는 경우 (padding 추가 필요)
- VLM 응답 파싱 실패 (자유 텍스트 → 클래스 ID 매핑 실패)
- API 타임아웃 시 graceful fallback (YOLO 결과 그대로 사용)

---

## M11. LangGraph 오케스트레이션

### 역할
M1~M10의 실행 순서, 조건 분기, 에러 핸들링을 관리하는 워크플로 엔진.

### AI 여부
❌ 아님. 워크플로 오케스트레이션 프레임워크.

### 기술 스택

| 기술 | 용도 | 라이선스 |
|------|------|----------|
| **LangGraph** | DAG 기반 워크플로 실행, 조건 분기, 상태 관리 | MIT |
| Hydra (MLOps) | config.yaml로 모델/파라미터 관리 | MIT |

### 상태 머신 정의

```
START → M1(파일 입력)
  ├── .dwg → M1-a(ODA 변환) → M2
  ├── .dxf → M2
  └── .pdf → M3

M2 또는 M3 → M4(심볼 탐지) → M4-b(객체 필터링)
  → avg_conf >= 0.7?
      ├── Yes → M5 + M6 (병렬)
      └── No → M10(VLM 검증) → M5 + M6 (병렬)

M5 + M6 완료 → M5-b(화살표 방향 감지)
  → direction_coverage >= 0.6?  (방향이 부여된 엣지 비율)
      ├── Yes → M7(Topology 분석, DiGraph)
      └── No → M7(Topology 분석) → 도메인 규칙 추론 강화 모드

M7 → 검증 통과?
  ├── Yes → M8 → M9 → END
  └── 방향 일관성 실패(펌프 역류 등) → M10(VLM 맥락 검증) → M7 재실행 (1회 한정)
  └── 그 외 실패 → warnings 추가 → M8 → M9 → END
```

### config.yaml 예시

```yaml
pipeline:
  tile_size: 1280
  tile_overlap: 128
  dpi: 300

models:
  yolo:
    weights: "yolov8l_pid_finetuned.pt"
    conf_threshold: 0.3
    nms_iou: 0.5
  vlm:
    model: "Qwen/Qwen2.5-VL-7B"
    trigger_threshold: 0.7
  ocr:
    engine: "easyocr"
    languages: ["en"]  # Q1-4 답변 후 ["en", "ko"] 로 변경 가능

arrow_direction:
  template_dir: "assets/arrow_templates/"
  template_scales: [0.7, 1.0, 1.3]
  template_conf: 0.75
  contour_min_area: 15
  contour_max_area: 400
  match_dist_px: 8
  yolo_fallback: true
  yolo_weights: "weights/arrowhead_nano.pt"
  coverage_threshold: 0.6  # M11 분기 기준

topology:
  method: "hybrid"  # "rule_based" | "relationformer" | "hybrid"
  buffer_px: 5
  directed: true  # M5-b 결과를 DiGraph로 반영
  direction_rules: "configs/flow_rules.yaml"  # 도메인 규칙 파일

output:
  format: "json"  # Q4-1 답변 후 변경 가능
  coordinate_system: "image_px"  # Q4-3 답변 후 "dwg_mm" 로 변경 가능
```

### 버그 발생 시 체크포인트
- 각 모듈의 입출력 로그를 남겨서, 어디서 실패했는지 즉시 확인
- 모듈 간 데이터 포맷 불일치 (좌표계, ID 체계)
- 병렬 실행(M5 + M6) 시 race condition
- config.yaml 변경 후 재시작 없이 반영되는지 여부

---

## 모듈 간 인터페이스 규약

### ID 체계

| 대상 | 접두사 | 예시 |
|------|--------|------|
| 심볼 | SYM_ | SYM_001, SYM_002 |
| 배관 | PIPE_ | PIPE_001 |
| 주석 | ANN_ | ANN_001 |
| 타일 | TILE_ | TILE_0_0, TILE_0_1 |

### 좌표계

| 경로 | 좌표계 | 단위 |
|------|--------|------|
| DXF 파싱 경로 (M2) | DXF WCS | mm (도면 단위) |
| 이미지 경로 (M3→M4) | 이미지 좌표 | px (왼쪽 위 원점) |
| JSON 출력 (M9) | 세메스 확인 후 결정 (Q4-3) | 미정 |

두 경로의 좌표를 통합할 때는 DPI 기반 변환 공식을 적용한다:
```
image_px = dxf_mm × (DPI / 25.4)
```

### 로그 규약

모든 모듈은 다음 형식으로 로그를 남긴다:
```
[2026-04-06 14:32:05] [M4] [INFO] 심볼 33개 탐지 완료 (avg_conf: 0.87)
[2026-04-06 14:32:05] [M4] [WARN] SYM_012 confidence 0.52 → M10 VLM 검증 대상
[2026-04-06 14:32:08] [M5] [ERROR] Hough 파라미터 오류: minLineLength=0 → 기본값 50 적용
```

---

## 부록: 오픈소스 라이선스 요약

| 라이선스 | 상용 배포 | 소스 공개 의무 | 해당 기술 |
|----------|-----------|---------------|-----------|
| MIT | ✅ 자유 | ❌ 없음 | ezdxf, LangGraph, Hydra, NetworkX |
| Apache 2.0 | ✅ 자유 | ❌ 없음 | EasyOCR, PaddleOCR, Qwen2.5-VL, GroundingDINO, Detectron2, gRPC |
| BSD | ✅ 자유 | ❌ 없음 | Shapely, scikit-image, scikit-learn, Pillow |
| AGPL-3.0 | ⚠️ 조건부 | ✅ 수정 시 공개 | YOLOv8, PyMuPDF |
| GPLv3 | ⚠️ 조건부 | ✅ 전체 공개 | LibreDWG |
| CC BY-NC | ❌ 비상용 | - | Deep Hough Transform |
| 무료/독점 | ⚠️ 확인 필요 | - | ODA File Converter |

**AGPL 주의**: YOLOv8과 PyMuPDF는 AGPL이므로, 세메스에 소스 코드를 납품할 때 라이선스 고지가 필요합니다. 상용 배포 시 Ultralytics Enterprise 라이선스 또는 대안 모델 검토가 필요할 수 있습니다.

---

*이 문서는 세메스 요구사항 확인 질문(Q1-1~Q7-2) 답변 수신 후 업데이트 예정입니다.*
