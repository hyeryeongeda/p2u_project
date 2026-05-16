# v22 pipeline (yh-style 정식 패키지)

v22-overfit-v2 detector + DXF-native 연결관계 추출. 11 stage 모듈식 패키지 (yh-ai 패턴 동일).

## 패키지 구조

```
v22/
├── __init__.py
├── run.py                  # CLI entry (m12_orchestrator 호출)
├── data.yaml               # YOLO class names
├── extract.py              # DEPRECATED — legacy 단일 스크립트, 참고용 보존
├── core/                   # 공통 (PipelineContext + sys.path bootstrap)
│   ├── __init__.py
│   └── context.py
├── m1_render/              # DXF → PNG
├── m2_yolo/                # symbol detect (helper: coarse_port_class)
├── m3_collect/             # DXF entity 수집 (LINE/LWPOLYLINE/...)
├── m4_filter/              # layer / in_block / closed / min_length 필터
├── m5_mask/                # Liang-Barsky clip + extension recovery
├── m6_cross_split/         # T-junction intersection split
├── m7_snap/                # endpoint snap to sym bbox edges
├── m8_chain/               # endpoint chaining → polylines
├── m9_union/               # polyline-pipe union-find
├── m10_assoc/              # symbol-pipe NN matching (class-aware ports)
├── m11_export/             # graph 정리 + ai.json + backend.json
└── m12_orchestrator/       # entry point (STAGES 순차 실행)
```

## 데이터 흐름 (PipelineContext)

```
m1_render   ── ctx.doc, ctx.png_path, ctx.info, ctx.W/H
   ↓
m2_yolo     ── ctx.syms, sym_bboxes, sym_classes, sym_class_conf
   ↓
m3_collect  ── ctx.raw_records
   ↓
m4_filter   ── ctx.kept, ctx.fstat
   ↓
m5_mask     ── ctx.segments
   ↓
m6_cross_split ── ctx.segments(갱신), ctx.ci_stats
   ↓
m7_snap     ── ctx.segments(갱신), ctx.snap_stats
   ↓
m8_chain    ── ctx.chain_out, ctx.polylines
   ↓
m9_union    ── ctx.pu, ctx.poly_group
   ↓
m10_assoc   ── ctx.assoc, ctx.raw_edges
   ↓
m11_export  ── ai.json + backend.json + ctx.result/backend_result
```

## CLI

```bash
# 기본 실행
python run.py --dxf input.dxf --name run01 --out-root ./out --device cuda:0

# stage skip (debugging)
python run.py --dxf input.dxf --name dbg --out-root ./out --skip m6_cross_split
```

## Progress bar (backend 통합)

각 stage 시작 시 `── [m1_render] 시작 ──` 형식의 marker 를 stdout 으로 출력. backend `engines/v22_overfit.py` 의 `_STAGE_START_RE` 가 line 별 파싱해 진행률 갱신.

11 step 진행률 자연 갱신.

## 의존성
- `AI/lib/sd/dxf_render.py` (m1_render)
- `AI/lib/pc/{dxf_lines, line_filter, symbol_mask, cross_intersect, snap, endpoint_graph, pipe_union, symbol_assoc}.py` (m3~m10)
- `ezdxf`, `ultralytics`, `pyyaml` (외부)
- weight: `AI/models/v22_overfit_v2.pt` (EXEC_V3_MODELS_DIR env 로 override 가능)
- class names: `data.yaml` (이 디렉토리)
