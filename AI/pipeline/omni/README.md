# omni — multi-input 통합 엔진

## 입력 지원
DXF / DWG / PDF (벡터·이미지) / PNG / JPG / TIFF — 8 포맷.

## 위치 안내
운영 코드는 backend 측 in-process 엔진으로 구현됨:

```
backend/api/ml/engines/omni.py
```

이 디렉토리는 placeholder. omni 엔진은 subprocess 가 아닌 worker 프로세스 안에서
직접 실행 (v22/v23/strict 와 다른 패턴).

## 파이프라인 흐름 (omni.py 참조)

```
입력 → normalize (PNG 한 장)
      → v23 TTA detect (robust 와 동일 weight 재사용)
      → PaddleOCR
      → 텍스트-심볼 nearest match
      → skeleton 연결 추출
      → graph (schema 0.4)
```

## 가중치
- 필수: `v23_kfold_f1.pt` (= robust 의 fold1)
- 선택: `v23_kfold_f{2,3}.pt` (TTA 강화), `vec_clf_phase3.pt`, `v25_kfold_fold2_best.pt` (PDF 업그레이드 후보)

## 추가 entrypoint 가 필요해질 때
이 디렉토리에 `run.py` 와 `omni_pipeline/` 패키지를 추가하면
다른 엔진과 같은 subprocess 패턴으로 호출 가능.
