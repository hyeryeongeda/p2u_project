# strict (yh) pipeline

YH-Ai DXF deterministic structure extractor + (옵션) AI fallback.

## 입력 / 출력
- 입력: `.dxf` 만 (DWG 는 backend 가 변환 후)
- 출력: `{out-root}/{name}/graph.json` (YH 스키마: objects/connections/counts/validation)

## 사용 weight
- (기본) **가중치 없음** — deterministic 만으로 P/R/F1 = 1.0/1.0/1.0 (검증된 회귀선)
- (옵션) `AI/models/v2_best.pt` (84MB) — `--enable-ai-fallback` 켤 때만

## CLI
```bash
# deterministic 모드 (디폴트, AI off)
python run.py --dxf input.dxf --name run01 --out-root ./out

# AI fallback 활성
python run.py --dxf input.dxf --name run01 --out-root ./out --enable-ai-fallback
```

## 폴더 구조 (depth 2 ─ 다른 엔진과 일관)

```
strict/
├── README.md
├── run.py                     ← entry point (backend engines/yh.py 가 호출)
├── core/                      ← 공통 utils (BoundingBox, image_utils, ...)
├── m1_input/                  ← 입력 파싱
├── m2_cad/                    ← DXF/CAD 처리 (DxfRender, INSERT bbox)
├── m3_render/                 ← 렌더링
├── m4_symbol/                 ← 심볼 검출 (YOLO)
├── m4b_filter/                ← 후처리 필터 (geometry, pruning)
├── m5_lines/                  ← 선/파이프 검출
├── m6_ocr/                    ← OCR (easyocr/paddleocr)
├── m7_topology/               ← 연결관계 토폴로지
├── m8_struct/                 ← 구조 추출
├── m9_export/                 ← 출력
├── m10_vlm/                   ← VLM (옵션)
├── m11_orchestrator/          ← 전체 흐름
└── services/                  ← hybrid_extract / dxf_structure / image_analyze / structure
                                  team_schema_adapter / dexpi_export / evaluation
                                  (옛 web/services/ 평탄화 — 2026-05-17)
```

> **변경 이력 (2026-05-17):** 옛 `web/services/*.py` (FastAPI 시절 잔재) → `strict/services/*.py` 평탄화.
> import 경로 변경: `from web.services.X` → `from strict.services.X`.
> 옛 `web/frontend/` (React UI assets) 는 SSH 원본에 없어 미포함.
>
> **변경 이력 (2026-05-16):** depth 3 (`strict/pid_pipeline/m_X/`) → depth 2 (`strict/m_X/`) 평탄화.
> import 경로 일괄 변경: `from pid_pipeline.X` → `from strict.X`.

## 코드 import 규약
- 절대 import 사용: `from strict.core.bounding_box import BoundingBox`
- run.py 가 `sys.path` 에 `pipeline/` (strict 의 부모) 추가 → `strict` 가 top-level package 로 인식
- services 모듈도 동일: `from strict.services.hybrid_extract import build_hybrid_structure_from_dxf`

## 비교 — 다른 엔진과 일관

| **트랙** | **구조** |
| --- | --- |
| `precision/` (pid) | 평탄: stages/, lib/, config.py, run.py |
| `baseline/` (v22) | sub-package: core/, m1~m12/, run.py |
| `robust/` (v23) | sub-package: core/, m1~m7/, run.py |
| `strict/` (yh) | sub-package: core/, m1~m11/, services/, run.py |
| `omni/` | placeholder (in-process) |
