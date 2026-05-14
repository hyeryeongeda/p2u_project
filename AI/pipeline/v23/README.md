# v23 pipeline (yh-style 정식 패키지)

v23-kfold ensemble TTA + Phase 3 vector classifier + DXF/skeleton 연결관계 추출.

## 패키지 구조

```
v23/
├── __init__.py
├── run.py                       # CLI entry (m7_orchestrator 호출)
├── single_extract.py            # 함수 정의 컨테이너 (legacy 형태, m_X 가 wrap)
├── primitives.py                # build_vector_dataset 함수들
├── vec_clf.py                   # VectorClassifier 모델 정의
├── utils_v24_real.py            # iou, greedy_match, draw_overlay
├── utils_v24_combined.py        # pixel↔world, render_info, prims_in_bbox
├── extract.py                   # batch eval (D1/D2/D3 평가용, 운영 안 씀)
├── core/
│   ├── __init__.py
│   └── context.py               # PipelineContext
├── m1_render/                   # 입력 → 표준 PNG + world_bbox
├── m2_detect/                   # TTA 4-scale × 3-fold + WBF + vec_clf
├── m3_connection/               # DXF BFS 또는 skeleton
├── m4_text/                     # DXF TEXT/MTEXT 태그 매칭
├── m5_viz/                      # overlay PNG
├── m6_export/                   # graph.json
└── m7_orchestrator/             # entry point
```

## 데이터 흐름 (PipelineContext)

```
m1_render    ── ctx.img, ctx.world_bbox, ctx.img_hw, ctx.png_path
   ↓
m2_detect    ── ctx.preds (symbol bboxes + class + conf)
   ↓
m3_connection ── ctx.edges, ctx.connection_mode ("dxf_bfs" | "skeleton")
   ↓
m4_text      ── ctx.tags (DXF 있을 때만)
   ↓
m5_viz       ── ctx.overlay_path
   ↓
m6_export    ── ctx.graph + graph.json
```

## CLI

```bash
# DXF 입력 (최고 품질)
python run.py --dxf input.dxf --name run01 --out-root ./out --device cuda:0

# PDF 입력 (raster only)
python run.py --input input.pdf --name run01 --out-root ./out

# PDF + 동반 DXF (vec_clf 업그레이드)
python run.py --input input.pdf --dxf companion.dxf --name run01 --out-root ./out

# stage skip
python run.py --dxf input.dxf --name dbg --out-root ./out --skip m5_viz
```

## Progress bar

각 stage 시작 시 `── [m_X] 시작 ──` print. backend `engines/v23_ood.py` 의 `_STAGE_START_RE` 가 line 별 파싱.

6 step (m1~m6) progress.

## 의존성
- `AI/lib/{sd, pc, tm}` (간접 — primitives/utils 가 의존할 수 있음)
- 외부: `ezdxf`, `torch`, `ultralytics`, `cv2` (opencv-python), `numpy`, `PIL`
- weight (`AI/models/`):
  - `v23_kfold_f1.pt`, `v23_kfold_f2.pt`, `v23_kfold_f3.pt`
  - `vec_clf_phase3.pt`

## 패키지 패턴 차이 (v22 vs v23)
- **v22**: 깊은 이주. extract.py 의 main() 코드를 m_X 안으로 cut-paste. extract.py 는 deprecated 보존.
- **v23**: 얕은 wrap. m_X 가 single_extract.py 의 함수 import + 호출. single_extract.py 의 함수 정의는 그대로 보존.
- 이유: single_extract.py 가 700+ 라인 함수 13개. 깊은 이주 시 위험 + 시간 부담. wrap 으로 안전 + 동일 인터페이스 달성.
