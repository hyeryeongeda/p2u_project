# Azure P&ID vs 우리 파이프라인 — 비교 분석

> **대상**: [Azure-Samples/digitization-of-piping-and-instrument-diagrams](https://github.com/Azure-Samples/digitization-of-piping-and-instrument-diagrams)  
> **작성일**: 2026.04.07

---

## 1. 파이프라인 구조 비교

```
[Azure]                              [우리]
Symbol Detection (YOLOv2)      →     M4 심볼 탐지 (YOLOv8-L)
                                      M4-b 객체 필터링 ← ★ Azure에 없음
Text Detection (Azure AI OCR)  →     M6 OCR (EasyOCR)
Line Detection (Hough)         →     M5 배관 검출 (Hough)
Graph Construction (NetworkX)  →     M7 Topology (NetworkX + Relationformer)
Graph Persistence (SQL Graph)  →     M8~M9 구조화 + JSON 출력
                                      M10 VLM 검증 ← ★ Azure에 없음
                                      M11 LangGraph 오케스트레이션 ← ★ Azure에 없음
```

**동일한 뼈대, 우리가 3개 모듈 더 많음.**

---

## 2. 모듈별 상세 비교

### 심볼 탐지

| 항목 | Azure | 우리 |
|------|-------|------|
| 모델 | **YOLOv2** (2017) | **YOLOv8-L** (2023) |
| 학습 방식 | Azure ML AutoML | 자체 파인튜닝 인프라 |
| 데이터 | 합성 500장, 32 클래스 | Roboflow 1,065 + 합성 500 + 세메스 실도면 |
| 후처리 | 기본 NMS | NMS + **M4-b 객체 필터링** (기하/공간/맥락/DXF 교차) |
| 보조 탐지 | 없음 | GroundingDINO (제로샷), Detectron2 (후보) |

**차이**: Azure는 3세대 전 모델(YOLOv2). 우리는 YOLOv8 + 다중 후보 비교 인프라 + 도메인 필터링.

### 텍스트 인식

| 항목 | Azure | 우리 |
|------|-------|------|
| 엔진 | **Azure AI Document Intelligence** (상용 API) | **EasyOCR** (오픈소스) |
| 비용 | 건당 과금 | 무료 |
| 텍스트-심볼 매핑 | 있음 | 있음 (거리 기반 + 정규식 태그 분류) |
| 한국어 | 지원 | 지원 (EasyOCR 80+ 언어) |
| 대안 | 없음 (API 종속) | PaddleOCR, Tesseract (교체 가능) |

**차이**: Azure는 상용 API에 종속. 우리는 오픈소스 + 교체 가능 구조.

### 배관(라인) 검출

| 항목 | Azure | 우리 |
|------|-------|------|
| 전처리 | 심볼/텍스트 제거 → 이진화 → **Zhang-Suen Thinning** → Hough | 심볼 마스킹 → **Canny Edge** → Hough |
| Hough 파라미터 | rho=0.2, theta=π/1080, threshold=5 | 설정 가능 (config.yaml) |
| 점선 처리 | 언급 없음 | **DBSCAN 클러스터링**으로 점선 복원 |
| 선 종류 분류 | 실선/점선 구분 | 실선/점선/**이중선** 판별 |
| 병합 | 방향성 기반 병합 | 각도·거리 기반 병합 |

**차이**: 핵심 알고리즘(Hough)은 동일. Azure가 Thinning 사용, 우리가 Canny 사용 — **둘 다 시도해볼 가치 있음**. 점선 처리는 우리만 있음.

### Topology / 그래프 구성

| 항목 | Azure | 우리 |
|------|-------|------|
| 라이브러리 | NetworkX + Shapely | NetworkX + Shapely (동일) |
| 연결 판정 | 선 끝점 → 심볼 근접 거리 매칭 | 선 끝점 → 심볼 bbox buffer 5px |
| T자 분기 | **교차점 감지** 별도 처리 | 별도 처리 필요 (설계서에 체크포인트로 명시) |
| 그래프 탐색 | **BFS**로 연결 경로 추출 | NetworkX shortest_path |
| AI 보조 | 없음 | **Relationformer** (하이브리드) |
| 검증 | 없음 | 규칙 A + AI B 비교, 불일치 시 플래그 |

**차이**: Azure는 순수 규칙 기반. 우리는 규칙 + Relationformer 하이브리드로 **edge 검출 +25%** 기대.

### 저장 / 출력

| 항목 | Azure | 우리 |
|------|-------|------|
| 저장소 | **SQL Graph DB** | **JSON 파일 + gRPC** |
| 중간 결과 | Azure Blob Storage에 단계별 저장 | runs/ 디렉토리에 단계별 저장 |
| UI 연동 | REST API (AKS) | gRPC → WPF (C#) |
| 스키마 | 인접 리스트 | 통합 JSON (symbols + pipes + topology + warnings) |

---

## 3. Azure에 있고 우리에게 없는 것

| 항목 | Azure 구현 | 우리 대응 방안 |
|------|-----------|---------------|
| **Zhang-Suen Thinning** | Line Detection 전 스켈레톤 추출 | M5에 옵션으로 추가 검토 (Canny vs Thinning 비교 실험) |
| **화살표 방향 감지** | arrow-direction-detection 별도 모듈 | 미설계 — 배관 흐름 방향 필요 시 추가 필요 |
| **Active Learning** | 승인된 추론 결과를 학습 데이터로 피드백 | 파인튜닝 인프라에 피드백 루프 추가 가능 |
| **SQL Graph DB** | 그래프 영속화 + 쿼리 | JSON으로 충분하지만, 대규모 시 DB 검토 |
| **선 확장 공식** | y = mx + b로 선분을 양방향 연장 후 매칭 | M7 buffer 판정과 유사하지만, 선 연장은 미구현 |

---

## 4. 우리에게 있고 Azure에 없는 것

| 항목 | 우리 구현 | 가치 |
|------|-----------|------|
| **M4-b 객체 필터링** | 기하/공간/맥락/DXF 교차 4단계 필터 | 오탐 대폭 감소 |
| **M10 VLM 검증** | Qwen2.5-VL로 저confidence 심볼 재분류 | 정확도 보완 (Azure에는 이 개념 자체가 없음) |
| **M11 LangGraph** | DAG 기반 조건 분기 오케스트레이션 | 유연한 파이프라인 제어 |
| **DXF 파싱 경로 (M2)** | CAD 파일 직접 파싱 → 이미지 경로와 이중 검증 | Azure는 이미지 경로만 지원 |
| **그리드 탐색 인프라** | 모델 후보 자동 비교 | Azure는 AutoML에 의존 |
| **파인튜닝 인프라** | 데이터 버전 관리 + 자동 학습 + 보고서 | 체계적 모델 개선 사이클 |
| **Relationformer** | AI 기반 그래프 추출 | 규칙 기반 한계 보완 |
| **점선 배관 처리** | DBSCAN 클러스터링 | 실제 P&ID에서 점선 = 신호선, 중요 |

---

## 5. Azure에서 가져올 것 (액션 아이템)

### 즉시 반영

| 우선순위 | 항목 | 적용 위치 | 이유 |
|---------|------|-----------|------|
| 1 | **Zhang-Suen Thinning** 옵션 추가 | M5 배관 검출 | Canny vs Thinning 비교 실험 필요. Azure가 "고해상도에서 효과적"이라 명시 |
| 2 | **화살표 방향 감지** 모듈 | M5-b (신규) | 배관 흐름 방향 = P&ID의 핵심 정보. 현재 설계에 빠져있음 |
| 3 | **선 연장(extend) 로직** | M7 Topology | Azure는 y=mx+b로 선분을 연장해서 매칭 → 끊긴 배관 연결 보완 |
| 4 | **Active Learning 루프** | 파인튜닝 인프라 | 운영 중 수정된 결과를 다음 학습에 자동 반영 |

### 참고만

| 항목 | 판단 |
|------|------|
| SQL Graph DB | JSON으로 충분. 세메스가 DB 요구하면 그때 검토 |
| Azure ML AutoML | 우리 그리드 탐색 인프라가 더 유연 |
| Azure AI Document Intelligence | 상용 API 종속 — EasyOCR/PaddleOCR이 더 적합 |

---

## 6. 핵심 요약

```
Azure P&ID = 2020년대 초반 기술로 만든 견고한 레퍼런스 구현
우리 파이프라인 = 같은 뼈대 + 2025~2026 최신 모델 + 3개 추가 모듈

공통점: Symbol → Text → Line → Graph 순차 파이프라인
차이점: 우리가 VLM 검증, 객체 필터링, AI 하이브리드 Topology로 정확도 강화
```

**Azure 레포는 "정답지"가 아니라 "출발점"**. 핵심 흐름은 검증되었으니 가져다 쓰되, 우리의 추가 모듈(M4-b, M10, Relationformer)이 차별화 포인트.

특히 **화살표 방향 감지**는 Azure에 있고 우리에게 빠진 유일한 실질 기능 — 이건 추가해야 합니다.
