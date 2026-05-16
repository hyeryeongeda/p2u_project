# omni — multi-input 통합 엔진

## 입력 지원
DXF / DWG / PDF (벡터·이미지) / PNG / JPG / TIFF — 8 포맷.

## 구현 위치
운영 코드는 backend 측 in-process 엔진으로 구현됨:

```
backend/api/ml/engines/omni.py
```

이 디렉토리는 placeholder. 다른 엔진(precision/baseline/robust/strict)과 달리
`AI/pipeline/omni/run.py` 가 없고 파이프라인 로직이 omni.py 안에 통합되어 있음.

## 파이프라인 흐름

```
입력 → normalize (PNG 한 장)
      → v23 TTA detect (robust 와 동일 weight 재사용)
      → PaddleOCR
      → 텍스트-심볼 nearest match
      → skeleton 연결 추출
      → graph (ai_graph_schema)
```

## 가중치
- 필수: `v23_kfold_f1.pt` (= robust 의 fold1)
- 선택: `v23_kfold_f{2,3}.pt` (TTA 강화), `vec_clf_phase3.pt`, `v25_kfold_fold2_best.pt` (PDF 업그레이드 후보)

---

## 왜 in-process 방식인가

다른 엔진들은 `ezdxf`, `ultralytics` 등 AI 의존성이 BE venv와 충돌하기 때문에
subprocess로 AI venv를 격리해서 호출한다.

omni는 설계 시점에 다른 전략을 택했다:

- 입력을 **PNG 한 장으로 먼저 normalize** 하면 DXF-native 파싱(ezdxf)이 불필요
- 이후 단계(YOLO detect / PaddleOCR / cv2 / fitz)를 **worker 컨테이너에 직접 설치**
- 결과적으로 venv 충돌이 없어서 subprocess 격리 없이 in-process 호출 가능

즉, "의존성 구조가 단순하기 때문에" in-process가 가능했던 것이고,
나쁜 선택이 아니라 trade-off를 인식한 의도적 설계다.

---

## subprocess 방식으로 전환할 때의 트레이드오프

### 얻는 것
- 다른 4개 엔진과 동일한 패턴 → `AI/pipeline/omni/run.py` 생기고 구조적 일관성 확보
- worker 컨테이너에서 omni 의존성(paddleocr, fitz, skimage 등)을 분리 가능
- omni 로직 변경 시 BE 재배포 없이 AI 파이프라인만 배포

### 잃는 것
- subprocess 오버헤드: 프로세스 spawn + IPC 비용 추가
  (normalize 단계가 이미 무거워서 실질 차이는 작지만 latency 민감 환경에서 체감 가능)
- worker 컨테이너를 omni용으로 따로 관리해야 함 (Dockerfile.worker.omni 신규)
- in-process 덕분에 공유되던 PaddleOCR 인스턴스 캐시(`_OCR_INSTANCE`)가
  subprocess 격리 시 프로세스마다 초기화 → 첫 요청 latency 증가

### 전환 시 작업 목록
1. `AI/pipeline/omni/run.py` 작성 (현재 omni.py 로직 이식)
2. `backend/api/ml/engines/omni.py` → subprocess 호출 패턴으로 교체 (v23_ood.py 참고)
3. `Dockerfile.worker.omni` 에 paddleocr / fitz / skimage / scipy 추가
4. Celery 큐 라우팅 변경 불필요 (engine_omni 큐는 이미 존재)
