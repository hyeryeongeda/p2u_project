# AI pipeline — P&ID DXF → Graph

DXF 한 장 입력 → 풀 PNG 렌더 → YOLO 심볼 검출 → 텍스트 추출/매칭 → 배관 연결 그래프 → 심볼 분류 →
프론트엔드/백엔드가 바로 소비하는 단일 `graph.json` 산출.

```bash
# 신규 엔진 (exec_v3, 기본)
python pipeline/run.py --dxf path/to/foo.dxf --name myrun
# → runs/myrun/07_final/graph.json

# 레거시 엔진 (v7, 호환 유지용)
python pipeline/run_legacy.py --dxf path/to/foo.dxf --name myrun_v7
# → runs/myrun_v7/07_graph/graph.json
```

본 AI/ 디렉토리는 **두 엔진**을 동시에 보유합니다.

| 엔진 | 진입점 | stages | weights | 백엔드 등록명 | 용도 |
|---|---|---|---|---|---|
| **exec_v3** (신규, default) | `pipeline/run.py` | `a_render` → `g_export` | `symbol_detect_v9` + `cls_v3` + `cls_v5` | `pid` | DXF/DWG 신규 default |
| **legacy v7** | `pipeline/run_legacy.py` | `m01_render` → `m07_export` | `symbol_detect_v7` + `symbol_cls_v1` + `essential_v2` | (직접 호출) | 기존 자산 호환 |

신규 작업/통합은 모두 **exec_v3** 기준. legacy 는 회귀 비교 / 백엔드 미마이그레이션 자산 호환용으로만 유지.

---

## 목차

1. [엔진 개요](#엔진-개요)
2. [exec_v3 (신규) — 전체 흐름](#exec_v3-신규--전체-흐름)
3. [Quick Start](#quick-start)
4. [exec_v3 스테이지 상세 (A → G)](#exec_v3-스테이지-상세-a--g)
5. [legacy v7 — m01~m07 요약](#legacy-v7--m01m07-요약)
6. [산출물 폴더 구조](#산출물-폴더-구조)
7. [`graph.json` 스키마 (exec_v3 기준)](#graphjson-스키마-exec_v3-기준)
8. [폴더/패키지 레이아웃](#폴더패키지-레이아웃)
9. [모델 가중치](#모델-가중치)
10. [설정 — 환경변수 & Hyperparameter](#설정--환경변수--hyperparameter)
11. [백엔드/프론트 연동](#백엔드프론트-연동)
12. [개발자 노트](#개발자-노트)
13. [알려진 한계](#알려진-한계)
14. [설치는 별도](#설치는-별도)

---

## 엔진 개요

`AI/pipeline/config.py` 가 두 엔진의 모든 경로/하이퍼파라미터를 한 곳에서 관리. import 시 자동으로:
1. `AI/.env` 가 있으면 dotenv 로드
2. `AI/lib/{sd,sc,tm,pc}` 경로를 `sys.path` 에 주입 (legacy m01~m07 의 외부 import 지원)
3. `AI_GPU_DEVICE` 환경변수 → `cuda:N` / `cpu` 결정

→ 두 엔진은 같은 config 를 공유하지만 서로 다른 lib / weights / 산출물 디렉토리를 가짐.

```
AI/
├── pipeline/                ⬅ 진입점 (run.py / run_legacy.py / config.py)
│   ├── run.py               ─── exec_v3 (a~g) 진입점 ★ default
│   ├── run_legacy.py        ─── legacy v7 (m01~m07) 진입점
│   ├── stages/              ─── a~g + m01~m07 모두 포함
│   └── lib/                 ─── exec_v3 가 쓰는 라이브러리 (common/render/pipe/text/classify)
├── lib/                     ⬅ legacy v7 가 쓰는 라이브러리 (sd/sc/tm/pc)
└── models/                  ─── 두 엔진의 weight 가 같은 디렉토리에 공존
```

---

## exec_v3 (신규) — 전체 흐름

```
DXF
 │
 ▼
[A_render]      ─── full.png (color) + full_classify.png (BLACK) + meta
 │                  ※ 같은 DXF 두 번 렌더: 검출용 컬러본 / 분류용 흑백 솔리드본
 ▼
[B_detect]      ─── YOLO v9 (tile + global NMS) → 박스 N 개
 │
 ├──────────────┐
 ▼              ▼
[C_text_extract]   DXF TEXT/MTEXT → bbox_px + 룰베이스 카테고리(TAG/SPEC/...)
 │                                  ※ OCR 아님 — DXF 내부 텍스트 엔터티 직접 추출
 ▼
[D_text_match]  ─── 심볼↔텍스트 매칭 (Hungarian + 방향 가중치). 선택: VLM 보강
 │
 ├──────────────┬────────────────────────────┐
 ▼              ▼                            ▼
[E_pipe]            [F_classify]                  (E·F 는 D 결과를 독립 소비)
 LINE 추출 → 마스킹  v3 binary(valve?) + v5 fine
 → snap → chain      + redistribute + absorb
 → assoc → union     + standalone/dangling 노드 추가
 │              │
 └──────┬───────┘
        ▼
   [G_export]   E + F 통합 → graph_raw.json
                + essential-only 추상화 → graph.json (FE 가 받는 최종)
                + overlay.png
```

핵심 설계 원칙
- **단일 entry / 단일 출력**: 한 번 호출, `runs/<name>/07_final/graph.json` 한 파일이 결과.
- **stage 간 코드 결합 없음**: 각 stage 는 `run(dict, out_dir) -> dict` 시그니처. 디스크에 모든 중간물 저장 → `--skip` 으로 부분 재실행 가능.
- **모든 좌표는 픽셀 단위**(`*_px`)로 통일. DXF world 좌표는 stage A 의 meta(`bbox_dxf`, `image_size_px`) 로만 역변환 가능.
- **self-contained**: DXF / 모델 가중치 / 출력 외 모든 코드·사전은 `AI/` 내부.

---

## Quick Start

### 기본 실행 (exec_v3)
```bash
python pipeline/run.py --dxf input/sample.dxf --name sample
```

### exec_v3 옵션
```bash
# 출력 루트 변경 (기본: AI/pipeline/runs/)
python pipeline/run.py --dxf foo.dxf --name foo --out-root /data/ai_runs

# VLM(Qwen) 보강 활성 — D_text_match hard-case 만
python pipeline/run.py --dxf foo.dxf --name foo --use-vlm

# 특정 stage skip — 이전 산출물 캐시 재사용 (디버깅용)
python pipeline/run.py --dxf foo.dxf --name foo --skip b_detect
python pipeline/run.py --dxf foo.dxf --name foo --skip b_detect,e_pipe
```

| 인자 | 필수 | 설명 |
|---|---|---|
| `--dxf` | ✅ | 입력 DXF 경로 |
| `--name` | ✅ | 출력 디렉터리 이름 (`{out_root}/{name}/...`) |
| `--out-root` | — | 기본 `AI/pipeline/runs` |
| `--use-vlm` | — | D 스테이지에서 Qwen 27B 보강 호출 (옵션) |
| `--skip` | — | 콤마 구분 stage 이름 — `b_detect`, `e_pipe` 만 캐시 재사용 지원 |

### legacy v7 실행
```bash
python pipeline/run_legacy.py --dxf input/sample.dxf --name sample_v7
# → AI_OUTPUT_DIR (기본 AI/runs) / sample_v7 / 07_graph/graph.json
```

legacy 옵션은 stage-별 hyperparameter 를 CLI 로 더 많이 받음(`--detect-conf`, `--pipe-eps-px`, `--assoc-tol-px`...). `python pipeline/run_legacy.py --help` 참조.

### 환경 확인
```bash
python pipeline/config.py
# → GPU device + 두 엔진의 weight 파일 경로 + exists 출력
```
모든 weight 가 `exists=True` 면 OK.

---

## exec_v3 스테이지 상세 (A → G)

### A — [`stages/a_render.py`](pipeline/stages/a_render.py) · DXF 렌더
- 입력: `dxf_path`
- 출력: `runs/<name>/01_render/{full.png, full_classify.png, meta_color.json, meta_classify.json}`
- 두 가지 정책으로 **두 번 렌더**:
  - `full.png` — `color_swap_bw` (검정↔흰만 swap, 컬러 보존). 검출(B) / 매칭(D) 의 시각적 단서 보존.
  - `full_classify.png` — `black` + `force_solid_hatch=True`. HATCH 솔리드 강제로 valve open/close 시각 구분 살림. 분류(F) 입력.
- DPI/높이는 `config.RENDER_DPI=200`, `RENDER_TARGET_HEIGHT_IN=40.0` → 가로 비율은 DXF aspect 유지 → 픽셀당 DXF unit 스케일 일정.
- Meta(`bbox_dxf`, `image_size_px`)는 이후 C/E 가 DXF world ↔ 픽셀 변환에 사용.

핵심 코드: [`pipeline/lib/render/dxf_render.py`](pipeline/lib/render/dxf_render.py)

### B — [`stages/b_detect.py`](pipeline/stages/b_detect.py) · 심볼 검출
- 입력: `render_out` (`full_png` 만 사용)
- 모델: `symbol_detect_v9.pt` (YOLO v8, ultralytics)
- 알고리즘: **tile inference + global NMS**
  - tile size `DETECT_IMGSZ=1024`, overlap `DETECT_OVERLAP=256`
  - 큰 도면을 1024 슬라이스, 각 tile 당 YOLO 한 번 → 글로벌 좌표로 복원 → IoU 기반 NMS
- 출력: `02_detect/pred_clean.json` — `{detections: [[x1,y1,x2,y2], ...]}` (단일 클래스, 박스만)
- skip 지원: `--skip b_detect` 가능 (가장 비싼 단계라 핫스팟)

### C — [`stages/c_text_extract.py`](pipeline/stages/c_text_extract.py) · 텍스트 추출 + 카테고리 분류
- 입력: `dxf_path`, render meta
- DXF 의 TEXT / MTEXT 엔터티 직접 추출 (OCR 아님 → 정확도 100%, 단 텍스트 엔터티로 작성된 것에 한해)
- 추출된 텍스트마다 픽셀 bbox 부여 (`dxf_render` 의 `dxf_bbox_to_px`)
- **룰베이스 카테고리 분류** ([`pipeline/lib/text/classify_rule.py`](pipeline/lib/text/classify_rule.py)):
  - `TAG` — 심볼 메인 태그(AV195, FT12) ← prefix 사전 매칭
  - `SPEC` — 보조 스펙 (LP), (F.C), (N.O)
  - `LINE_SIZE` — 3/4", DN50
  - `PIPE_ID` — DR11, P-1001-A
  - `FLOW_DIR` / `HEADER` / `UNIT` / `PURE_NUMBER` / `NOTE` / `UNKNOWN`
- D 단계 매칭 대상은 `{TAG, SPEC, UNKNOWN}` 만 (`MATCH_CATEGORY_FILTER`).
- 출력: `03_text/texts.json` — `[{text, bbox_px, anchor_px, category, ...}, ...]`

### D — [`stages/d_text_match.py`](pipeline/stages/d_text_match.py) · 텍스트 ↔ 심볼 매칭
- 입력: 심볼 박스 + 텍스트 리스트
- 알고리즘: **P3-directional**
  - TAG 카테고리만 Hungarian 1:1 (각 심볼당 메인 태그 1개)
  - cost = `distance × direction_factor` (텍스트가 심볼 위/옆/아래)
  - 방향 가중치(`MATCH_DIRECTION_WEIGHTS`): `{up: 1.0, side: 1.2, down: 1.8}` — P&ID 관행상 텍스트는 심볼 위에 두는 게 자연스러움
  - SPEC / UNKNOWN 은 NN(nearest-neighbor) 으로 다중 매칭 (cardinality 무제한)
  - `MATCH_MAX_DIST=200px` 이내만
- 옵션: `--use-vlm` 으로 Qwen 27B 보강 (현재는 인터페이스 스켈레톤, hard-case 게이팅 TODO — [`pipeline/lib/text/vlm_qwen.py`](pipeline/lib/text/vlm_qwen.py))
- 출력: `04_match/match.json` — `per_symbol`, `unmatched_text_idx`, `filtered_out_text_idx`

### E — [`stages/e_pipe.py`](pipeline/stages/e_pipe.py) · 배관 그래프 (8 sub-step)
가장 복잡한 단계. DXF 의 LINE/ARC/POLYLINE → 픽셀 좌표 polyline → 심볼·텍스트 단위로 마스킹 → snap → chain → 심볼 연결 → 텍스트 매칭 → union-find 그룹화.

| step | 모듈 | 역할 |
|---|---|---|
| 1 | [`lib/pipe/dxf_lines.py`](pipeline/lib/pipe/dxf_lines.py) | DXF line 엔터티 dump (ARC 는 jump/polyline/drop 선택) |
| 2 | [`lib/pipe/line_filter.py`](pipeline/lib/pipe/line_filter.py) | 레이어 / 길이 필터 (`min_length_px=3`) |
| 3 | [`lib/pipe/symbol_mask.py`](pipeline/lib/pipe/symbol_mask.py) | 심볼·텍스트 bbox 와 겹치는 line 구간 제거 (관 위에 박스가 얹혀있는 효과 차단) |
| 4 | [`lib/pipe/snap.py`](pipeline/lib/pipe/snap.py) | endpoint 를 인근 심볼 경계에 snap (range=40px) |
| 5 | [`lib/pipe/endpoint_graph.py`](pipeline/lib/pipe/endpoint_graph.py) | endpoint ε-bucket 으로 corner=degree-2 체이닝 → polyline. mask-aware reconnect 포함 |
| 6 | [`lib/pipe/symbol_assoc.py`](pipeline/lib/pipe/symbol_assoc.py) | polyline endpoint ↔ 심볼 매칭 (`PIPE_ASSOC_TOL=50px`) |
| 7 | [`lib/pipe/line_number.py`](pipeline/lib/pipe/line_number.py) | LINE_SIZE / PIPE_ID / outlet 텍스트를 polyline 에 매칭 |
| 8 | [`lib/pipe/pipe_union.py`](pipeline/lib/pipe/pipe_union.py) | **polyline 간 union-find**. 세 trigger: endpoint share / T-junction / open-end natural continuation |

마지막 8단계가 핵심:
- 단일 polyline 단위로는 끊겨 보이는 배관도, 가까운 endpoint + 자연 연속 각도면 **같은 그룹**으로 묶음
- 그룹별 `polyline_status` 부여:
  - `group_full` — 양 끝에 심볼 anchor 2개 이상
  - `group_full_labeled` — 심볼 1 + 라벨(line_number/outlet) anchor 1 이상
  - `group_partial` — anchor 1개 (한 쪽만 알려짐)
  - `group_orphan` — anchor 0개 (떠있는 배관)

출력: `05_pipe/{chained.json, assoc.json, pipe_text.json, pipe_groups.json}`

### F — [`stages/f_classify.py`](pipeline/stages/f_classify.py) · 심볼 분류 (v3 + v5 하이브리드)
- 입력: render(BLACK PNG) + boxes + texts + D 매칭 결과
- 모델 2개: `cls_v3_valve_binary.pt` (valve / non-valve binary), `cls_v5_fine.pt` (fine-grained 다중 클래스)
- **4 pass 흐름**:
  - **Pass 1**: 모든 box 에 v3 추론 → `is_valve` 플래그
  - **Pass 2a**: D 의 main_tag 수집 (standalone prefix 는 별도 처리)
  - **Pass 2b**: standalone 텍스트(EXHAUST, DRAIN_INLET, AIR_PIPE, CHEMICAL 등) 식별 → 별도 노드
  - **Pass 2c**: redistribute — 잘못 매칭된 valve tag 를 인근 valve box 로 이동 (`REDISTRIBUTE_MAX_DIST=250`)
  - **Pass 2d**: absorb — D 에서 unmatched 인 valve 계열 텍스트를 인근 valve box 가 흡수 (`ABSORB_MAX_DIST=350`)
  - **Pass 3**: box 별 `fine_class` 결정
    - is_valve 면 → text prefix + spec hint(N.O/N.C) 로 valve subtype 결정
    - 아니면 v5 fine → top1 이 valve 계열이면 conflict → top-N 중 non-valve 채택(fallback)
  - **Pass 4a**: standalone text → `type=text_symbol` 노드 추가
  - **Pass 4b**: dangling(D unmatched, absorb 도 안 된) → `type=dangling_text_symbol` 노드 추가
- 출력: `06_classify/v3v5.json` — node records 리스트

핵심 매핑: [`pipeline/lib/classify/class_map.py`](pipeline/lib/classify/class_map.py) (FE 카테고리 7종 + fine class 리스트 + standalone prefix)

### G — [`stages/g_export.py`](pipeline/stages/g_export.py) · 통합 + 추상화
- 입력: render meta + E pipe_out + F classify_out
- (1) `_build_graph()` — F 노드 + E pipe edge + group 정보 단일 dict 로 합치기 → `graph_raw`
- (2) `_abstract_essentials()` — **non-essential 노드를 통과하도록 edge stitch**
  - `essential` 정의: `PALETTE10_FINE` 의 10종 fine_class (Normal_Open/Close_Air_Valve, 3way/4way_Valve, Bellows_Pump, Tank, Heater, Chemical_Filter, Bubble_Cutter, Concentrator)
  - non-essential 노드 N 의 degree:
    - degree 2 → 양쪽 edge 를 N 중심점을 거치는 단일 polyline 으로 머지 (반복)
    - degree ≥ 3 → T-junction. 각 edge endpoint 를 N 중심으로 당기고 노드 참조 제거 → 공유점 분기
    - degree 1 → endpoint 만 center 로 당기고 dangling
  - 결과적으로 FE 가 화면에 그릴 노드는 **본질적 심볼만**, 배관은 그 사이를 자연스럽게 잇는 형태로 단순화
- 출력:
  - `07_final/graph.json` — **추상화된 최종**. FE/Backend 가 받는 것.
  - `07_final/graph_raw.json` — 추상화 전 원본 (디버깅)
  - `07_final/overlay.png` — 시각화 (원본 기준, 모든 심볼 그림)

---

## legacy v7 — m01~m07 요약

`pipeline/run_legacy.py` 가 진입점. 새 exec_v3 와는 별도 산출물 구조(`07_graph/`)를 가짐.

| stage | 모듈 | 비고 |
|---|---|---|
| m01_render | [`stages/m01_render.py`](pipeline/stages/m01_render.py) | A_render 의 원형 — DXF → PNG x2 |
| m02_detect | [`stages/m02_detect.py`](pipeline/stages/m02_detect.py) | `symbol_detect_v7.pt` 사용 |
| m03_classify | [`stages/m03_classify.py`](pipeline/stages/m03_classify.py) | `symbol_cls_v1.pt` (7-class) + `essential_v2` |
| m04_text_match | [`stages/m04_text_match.py`](pipeline/stages/m04_text_match.py) | P1 NN 매칭 (방향 가중치 없음) |
| m05_pipe_filter | [`stages/m05_pipe_filter.py`](pipeline/stages/m05_pipe_filter.py) | line dump → mask → snap → chain |
| m06_pipe_assoc | [`stages/m06_pipe_assoc.py`](pipeline/stages/m06_pipe_assoc.py) | symbol assoc + pipe_text + union |
| m07_export | [`stages/m07_export.py`](pipeline/stages/m07_export.py) | 통합 graph.json (추상화 없음) |

legacy 가 사용하는 라이브러리는 `AI/lib/{sd,sc,tm,pc}/`. `config.py` 가 `sys.path` 에 자동 주입 → m01~m07 은 `from dxf_render import ...` 같은 평면 import 사용.

언제 legacy 를 쓰나:
- 백엔드/FE 가 아직 exec_v3 schema 로 마이그레이션 안 된 자산 처리
- 회귀 비교 (신/구 모델 동일 입력에 대한 결과 차이 확인)
- `symbol_detect_v7` / `cls_v1` 학습 자산이 필요한 경우

새 작업은 exec_v3 기준으로만.

---

## 산출물 폴더 구조

### exec_v3 (`pipeline/run.py`)
```
runs/<name>/
├── 01_render/
│   ├── full.png                   # color (검출/매칭 입력)
│   ├── full_classify.png          # BLACK + solid HATCH (분류 입력)
│   ├── meta_color.json            # dxf_bbox / image_size_px / render params
│   └── meta_classify.json
├── 02_detect/
│   └── pred_clean.json            # detections: [[x1,y1,x2,y2], ...]
├── 03_text/
│   └── texts.json                 # [{text, bbox_px, anchor_px, category}, ...]
├── 04_match/
│   └── match.json                 # per_symbol / unmatched_text_idx / filtered_out_text_idx
├── 05_pipe/
│   ├── chained.json               # polyline 리스트 (chain 결과)
│   ├── assoc.json                 # polyline-symbol edge
│   ├── pipe_text.json             # line_number / line_size / outlet 매칭
│   └── pipe_groups.json           # union-find 그룹 + group_status
├── 06_classify/
│   └── v3v5.json                  # symbol/text_symbol/dangling_text_symbol 노드
└── 07_final/
    ├── graph.json                 # ⭐ 최종 (essential 추상화)
    ├── graph_raw.json              # 추상화 전 (디버깅)
    └── overlay.png                 # 시각화
```

### legacy v7 (`pipeline/run_legacy.py`)
```
runs/<name>/                       # AI_OUTPUT_DIR 기준 (기본 AI/runs)
├── 01_render/                     # m01_render
├── 02_detect/                     # m02_detect
├── 03_classify/                   # m03_classify (classified.json + essential.json)
├── 04_text_match/                 # m04_text_match (NN, 방향 가중치 없음)
├── 05_pipe/                       # m05_pipe_filter
├── 06_assoc/                      # m06_pipe_assoc
├── 07_graph/                      # ⭐ m07_export — graph.json (추상화 없음)
└── run_meta.json                  # 실행 인자 + stage timing + config 스냅샷
```

---

## `graph.json` 스키마 (exec_v3 기준)

```jsonc
{
  "image_size_px": [W, H],          // 픽셀 크기
  "scene": { "width": W, "height": H },
  "dxf_bbox": [xmin, ymin, xmax, ymax],

  "nodes": [
    {
      "node_id":  "sym_12",        // sym_<i> | text_<ti> | dangling_<ti>
      "type":     "symbol",        // symbol | text_symbol | dangling_text_symbol
      "box_id":   12,              // symbol 만 (B detect index)
      "bbox_px":  [x1, y1, x2, y2],

      "fine_class":  "Normal_Open_Air_Valve",
      "fine_conf":   0.873,
      "fe_category": "VALVE",      // FE 7 카테고리 (VALVE/INSTRUMENT/FITTING/EQUIPMENT/TANK/PUMP/OTHER)
      "category":    "VALVE",      // alias of fe_category (FE 호환)
      "category_conf": 0.873,

      "source": "v3_valve+text",   // v3_valve+text | v5_fine | v5_non_valve_fallback | standalone_text | dangling_text
      "v3_is_valve":   true,
      "v3_valve_conf": 0.91,
      "v5_top1_if_used": null,

      "tag": "AV195",              // = matched_tag_text (alias)
      "matched_tag_text": "AV195",
      "no_nc_hint": "N.O",         // spec 에서 hint 추출 (N.O / N.C / null)

      "remapped_in":  false,       // P2c redistribute 대상이었나
      "remapped_out": false,
      "absorbed_in":  false,       // P2d absorb 대상이었나
      "remap_src_bid": null,

      "essential":   true,         // PALETTE10 멤버인가 (FE ghost 렌더 끄기 기준)
      "pipe_groups": [3, 7]        // 이 심볼이 속한 pipe_group_id 들
    }
    // ...
  ],

  "edges": [
    {
      "edge_id":   "pipe_42",      // 또는 "merge_..." (G 에서 stitch 된 경우)
      "type":      "pipe",
      "polyline_px": [[x, y], ...],
      "length_px": 387.2,
      "from_node": "sym_12",       // 또는 null (dangling)
      "to_node":   "sym_34",       // 또는 null
      "status":    "connected",    // connected | self_loop | one_dangling | both_dangling
      "pipe_group_id": 7,          // union-find 그룹 id
      "group_status":  "group_full"  // group_full | group_full_labeled | group_partial | group_orphan
    }
    // ...
  ],

  "groups": [
    { "group_id": 7, "n_symbols": 2, "symbol_ids": ["sym_12", "sym_34"] }
    // ...
  ],

  "stats": {
    "node_types":       { "symbol": 120, "text_symbol": 4, "dangling_text_symbol": 7 },
    "symbol_category":  { "VALVE": 60, "INSTRUMENT": 20, ... },
    "edge_status":      { "group_full": 50, "group_partial": 12, ... },
    "abstraction": {
      "nodes_total":     131,
      "nodes_essential": 38,
      "edges_total":     180,
      "edges_stitched":  62
    }
  }
}
```

> FE 가 `LooksLikeAiGraphResult` 판별 시 `image_size_px` + `scene` 필드가 둘 다 있어야 legacy 경로로 안 빠짐.

legacy v7 의 `graph.json` 은 별도 스키마 (`category`/`essential`/`reachable_symbols` 등) — 자세한 건 [`stages/m07_export.py`](pipeline/stages/m07_export.py) 의 docstring 참조.

---

## 폴더/패키지 레이아웃

```
AI/
├── README.md / INSTALL.md
├── .env.example                   # 환경변수 템플릿
├── requirements.txt               # PyTorch 제외, 나머지 deps
├── .gitignore                     # runs/, models/*.pt, .env 등
│
├── pipeline/                      # ⭐ entry point + 두 엔진의 stages 가 같이 있음
│   ├── config.py                  # 모든 경로 + hyperparameter + dotenv + sys.path bootstrap
│   ├── run.py                     # exec_v3 진입점 (a~g)
│   ├── run_legacy.py              # legacy v7 진입점 (m01~m07)
│   │
│   ├── stages/                    # 두 엔진의 stage 가 모두 모여있음
│   │   ├── a_render.py            # exec_v3 — DXF → PNG x2 + meta
│   │   ├── b_detect.py            # exec_v3 — YOLO 심볼 검출 (tile NMS)
│   │   ├── c_text_extract.py      # exec_v3 — DXF 텍스트 → 카테고리
│   │   ├── d_text_match.py        # exec_v3 — 심볼↔텍스트 (Hungarian + dir)
│   │   ├── e_pipe.py              # exec_v3 — 배관 graph (8 sub-step)
│   │   ├── f_classify.py          # exec_v3 — v3+v5 하이브리드 분류
│   │   ├── g_export.py            # exec_v3 — 통합 + essential 추상화
│   │   ├── m01_render.py          # legacy v7
│   │   ├── m02_detect.py          # legacy v7
│   │   ├── m03_classify.py        # legacy v7
│   │   ├── m04_text_match.py      # legacy v7
│   │   ├── m05_pipe_filter.py     # legacy v7
│   │   ├── m06_pipe_assoc.py      # legacy v7
│   │   └── m07_export.py          # legacy v7
│   │
│   ├── lib/                       # exec_v3 가 쓰는 라이브러리 (도메인별)
│   │   ├── common/                #   crop / dxf wrapper / io(StageTimer)
│   │   ├── render/                #   dxf_render.py — DXF → PNG
│   │   ├── pipe/                  #   배관 추출 (8 sub-step 의 알고리즘 본체)
│   │   │   ├── dxf_lines.py / line_filter.py / symbol_mask.py / snap.py
│   │   │   ├── endpoint_graph.py / symbol_assoc.py / line_number.py / pipe_union.py
│   │   │   ├── cross_intersect.py / symbol_ports.py / viz_io.py
│   │   │   └── vlm_prompts.py     #   (옵션) VLM 프롬프트 템플릿
│   │   ├── text/                  #   텍스트 추출 / 분류 / 매칭
│   │   │   ├── extract.py / classify_rule.py / dictionaries.py
│   │   │   ├── match_nn.py        #   P1 NN
│   │   │   ├── match_hungarian.py #   P2 Hungarian
│   │   │   ├── match_directional.py # P3 (현재 default)
│   │   │   └── vlm_qwen.py        #   P5 VLM hard-case (옵션)
│   │   └── classify/              #   심볼 fine 분류 로직
│   │       ├── class_map.py       #   FINE_CLASSES / FE 카테고리 매핑 / standalone prefix
│   │       └── valve_logic.py     #   valve subtype 결정 / redistribute / absorb
│   │
│   └── overlays/                  # (현재 비어있음, FE-friendly 오버레이용 예약)
│
├── lib/                           # ⚠ legacy v7 전용 라이브러리 (sys.path 자동 주입)
│   ├── sd/                        #   symbol_detect (dxf_render, dxf_classify, paths, postprocess)
│   ├── sc/                        #   symbol_classify (dataset/class_map)
│   ├── tm/                        #   text_match (extract/classify/match[nn,hungarian,directional,rules])
│   └── pc/                        #   pipe_connection (dxf_lines, snap, endpoint_graph, ...)
│
├── models/                        # YOLO 가중치 (gitignored, 별도 배포)
│   ├── # exec_v3:
│   ├── symbol_detect_v9.pt
│   ├── cls_v3_valve_binary.pt
│   ├── cls_v5_fine.pt
│   ├── symbol_essential_v2_yolov8x.pt
│   ├── # legacy v7:
│   ├── symbol_detect_v7.pt
│   ├── symbol_cls_v1.pt
│   └── symbol_essential_v2.pt
│
└── tools/
    └── graph_to_backend.py        # graph.json → backend schema_version 0.4 변환
```

---

## 모델 가중치

`models/` 안의 `.pt` 파일은 `.gitignore` 로 git 추적 안 함. 실제 가중치는 별도로 전달받아 두기. 설치 후 `python pipeline/config.py` 출력의 모든 weights 가 `exists=True` 면 OK.

| 파일 | 사용 엔진 | 역할 | 사용처 |
|---|---|---|---|
| `symbol_detect_v9.pt` | exec_v3 | 심볼 검출 (YOLO v8 detect, 단일 클래스) | B_detect |
| `cls_v3_valve_binary.pt` | exec_v3 | valve vs non-valve 2-class | F_classify Pass 1 |
| `cls_v5_fine.pt` | exec_v3 | fine-grained 다중 클래스 | F_classify Pass 3 (non-valve 경로) |
| `symbol_essential_v2_yolov8x.pt` | exec_v3 (config 등록) | 본질 심볼 검출 (보조용) | (config 에만, F 흐름에선 직접 미사용) |
| `symbol_detect_v7.pt` | legacy v7 | 심볼 검출 (구) | m02_detect |
| `symbol_cls_v1.pt` | legacy v7 | 7-class 분류 (구) | m03_classify |
| `symbol_essential_v2.pt` | legacy v7 | essential 검출 | m03_classify |

모든 경로는 `EXEC_V3_*_WEIGHTS` / `AI_*_WEIGHTS` 환경변수로 override 가능.

---

## 설정 — 환경변수 & Hyperparameter

### 환경변수 (`.env` 또는 export)
| 변수 | 기본값 | 적용 엔진 | 설명 |
|---|---|---|---|
| `AI_GPU_DEVICE` | `0` | 양쪽 | CUDA device index. `""` 면 CPU, `"0"`/`"1"` 등이면 cuda:N |
| `AI_OUTPUT_DIR` | `AI/runs` | legacy | legacy 산출물 루트 |
| `AI_MODELS_DIR` | `AI/models` | 양쪽 | YOLO .pt 디렉터리 (env 직접 변수는 미사용 — `EXEC_V3_MODELS_DIR` 와 legacy `AI_*_WEIGHTS` 가 각각 참조) |
| `EXEC_V3_MODELS_DIR` | `AI/models` | exec_v3 | exec_v3 가 보는 모델 디렉터리 |
| `EXEC_V3_QWEN_DIR` | `AI/models/qwen3.6-27b` | exec_v3 | Qwen VLM 디렉터리 (옵션) |
| `EXEC_V3_DETECT_WEIGHTS` | `$MODELS_DIR/symbol_detect_v9.pt` | exec_v3 | 검출 모델 경로 |
| `EXEC_V3_VALVE_BIN_WEIGHTS` | `$MODELS_DIR/cls_v3_valve_binary.pt` | exec_v3 | valve binary 분류 |
| `EXEC_V3_FINE_WEIGHTS` | `$MODELS_DIR/cls_v5_fine.pt` | exec_v3 | fine 분류 |
| `AI_DETECT_WEIGHTS` | `$MODELS_DIR/symbol_detect_v7.pt` | legacy | 검출 모델(구) |
| `AI_CLS_WEIGHTS` | `$MODELS_DIR/symbol_cls_v1.pt` | legacy | 분류 모델(구) |
| `AI_ESS_WEIGHTS` | `$MODELS_DIR/symbol_essential_v2_yolov8x.pt` | legacy | essential 모델 |

### Hyperparameter ([`pipeline/config.py`](pipeline/config.py))
| 변수 | 기본 | 단계 | 의미 |
|---|---|---|---|
| `RENDER_TARGET_HEIGHT_IN` | 40.0 | A | matplotlib figure 높이 (inch) |
| `RENDER_DPI` | 200 | A | 픽셀 해상도 |
| `DETECT_CONF` | 0.25 | B | YOLO confidence threshold |
| `DETECT_IOU` | 0.45 | B | NMS IoU threshold |
| `DETECT_IMGSZ` | 1024 | B | tile size |
| `DETECT_OVERLAP` | 256 | B | tile overlap |
| `MATCH_MAX_DIST` | 200.0 | D | 텍스트↔심볼 매칭 최대 거리(px) |
| `MATCH_CATEGORY_FILTER` | `{TAG,SPEC,UNKNOWN}` | D | 매칭 후보 카테고리 |
| `MATCH_DIRECTION_WEIGHTS` | `{up:1.0, side:1.2, down:1.8}` | D | 방향 cost factor |
| `PIPE_ASSOC_TOL` | 50.0 | E6 | polyline-심볼 매칭 거리(px) |
| `PIPE_TEXT_MAX_DIST` | 60.0 | E7 | pipe-text 매칭 거리(px) |
| `PIPE_UNION_EPS_ENDPOINT` | 10.0 | E8 | endpoint-share union 임계 |
| `PIPE_UNION_T_THR` | 8.0 | E8 | T-junction 임계 |
| `PIPE_UNION_OPEN_END_EPS` | 25.0 | E8 | open-end natural continuation 임계 |
| `PIPE_UNION_OPEN_END_ANGLE` | 30.0 | E8 | 자연 연속 판정 각도 |
| `CLS_IMGSZ` | 224 | F | 분류 모델 입력 크기 |
| `CLS_PADDING` | 0.1 | F | crop padding 비율 |
| `REDISTRIBUTE_MAX_DIST` | 250.0 | F | redistribute 최대 거리(px) |
| `ABSORB_MAX_DIST` | 350.0 | F | absorb 최대 거리(px) |
| `VLM_MAX_CALLS_PER_DXF` | 100 | D | VLM 호출 상한 |

legacy v7 의 hyperparameter 는 `run_legacy.py` CLI 인자로 직접 전달 (default 는 `pipeline/run_legacy.py` 참조).

설정 확인:
```bash
python pipeline/config.py
```

---

## 백엔드/프론트 연동

### Backend (`backend/api/ml/engines/`)
- **엔진 레지스트리** ([`engines/__init__.py`](../backend/api/ml/engines/__init__.py)):
  - `pid` → exec_v3 (DXF/DWG 의 default)
  - `v21` → raster 기반 (PDF/이미지 default)
  - DXF/DWG 입력은 `pid` 로, raster 입력은 `v21` 로 자동 라우팅 (`get_engine_for_input`)
- [`engines/pid.py`](../backend/api/ml/engines/pid.py) 가 `python pipeline/run.py` 를 subprocess 호출. `AI_GPU_DEVICE=""` 면 CPU 실행 (worker 가 CPU 인 경우).
- 결과 파일(`07_final/graph.json`) 을 직접 읽어 응답 schema 에 매핑.

### Frontend (Unity)
- `AiGraphSceneMapper.cs` 가 `graph.json` 직접 소비.
- 판별 가드: `image_size_px` + `scene` 필드 둘 다 있어야 함 — 없으면 legacy 경로로 빠짐.
- `essential=true` 인 노드만 본 형태로 렌더 (G 의 추상화 산출이 곧 FE 화면).

### `tools/graph_to_backend.py`
구버전 backend schema(0.4) 호환용 변환기:
```bash
python tools/graph_to_backend.py runs/foo/07_final/graph.json runs/foo/backend.json
# 옵션: --keep-dangling (from/to null edge 도 유지)
```
신 파이프라인은 직접 `graph.json` 을 쓰므로, 이 변환기는 legacy backend 와의 호환용.

---

## 개발자 노트

### Stage 추가 / 수정 (exec_v3)
- 각 stage 는 단순 모듈. `run(prev_dict, out_dir) -> dict` 시그니처 유지하면 됨
- `run.py` 에 import + 호출 라인 추가
- 산출물 디스크 저장 → `--skip` 으로 캐시 재사용 가능하도록

### Stage skip 캐시 정책 (exec_v3)
현재 `--skip` 으로 캐시 재사용을 지원하는 stage 는 **B_detect, E_pipe** 만:
```python
if "b_detect" in skip:
    # 02_detect/pred_clean.json 을 다시 읽어 dict 재구성
```
다른 stage 도 비슷한 패턴으로 추가 가능 (현재는 매번 재실행).

### 좌표계 주의
모든 stage 산출에서 좌표는 **픽셀 (origin=top-left, y↓)**.
DXF world ↔ 픽셀 변환은 stage A 의 `meta.bbox_dxf` + `image_size_px` 로만 가능.
필요 시 [`pipeline/lib/render/dxf_render.py`](pipeline/lib/render/dxf_render.py) 의 `dxf_point_to_px` / `dxf_bbox_to_px` 사용.

### Mask-aware reconnect (E5 의 디테일)
같은 DXF entity 에서 나온 sub-segment 들은 mask 가 만든 gap 자리에서 **거리 무관 강제 union**. 텍스트/심볼 마스킹이 polyline 을 토막내는 회귀를 0 으로 만드는 핵심 트릭. ([`endpoint_graph.py`](pipeline/lib/pipe/endpoint_graph.py) 의 `forced_pairs` 인자)

### Essential 추상화 (G 의 디테일)
- non-essential 노드 N 의 degree 별 처리:
  - **2**: 두 edge 를 N 중심점을 거치는 단일 polyline 으로 머지. 반복 (chain 형태도 처리)
  - **≥3**: T-junction. 각 edge endpoint 를 N center 로 당기고 node 참조 제거 → 공유점에서 분기
  - **1**: dangling. endpoint 만 center 로 당기고 node 참조 제거
- 원본은 `graph_raw.json` 으로 보존됨 (디버깅 시 비교)

### legacy 마이그레이션 계획
- 현재 백엔드는 DXF/DWG 입력을 `pid`(exec_v3) 로 라우팅 → legacy 는 직접 `run_legacy.py` 호출 시에만 사용
- legacy `AI/lib/{sd,sc,tm,pc}` 는 `pipeline/lib/` 로 이미 복제·재구성 완료
- 회귀 비교가 끝나면 `AI/lib/`, `pipeline/run_legacy.py`, `stages/m0*.py`, `config.py` 의 legacy 섹션 일괄 제거 예정

---

## 알려진 한계

- **방향성 (in/out) 미구현**: pipe edge 는 무방향. pump 화살표 / Hi·Lo 라벨 활용 필요
- **off-page reference** 미해석: 다른 도면 참조 마커는 그냥 dangling 으로 처리됨
- **`PIPE_ASSOC_TOL=50px` 단일값**: 큰 TANK / 작은 valve 모두 같은 임계 → 큰 심볼은 가끔 over-match
- **OCR 미사용**: TEXT 엔터티가 아닌 그림 텍스트(블록 내 그래픽으로 그린 문자)는 못 잡음
- **D 매칭률** ≈ 60–80% (NN 기본 + 룰베이스). 어려운 케이스는 `--use-vlm` 로 보강 가능하나 인터페이스 미완
- **F 의 v5 fine** 정확도는 클래스별 편차 큼 — valve subtype 은 text-driven (tag prefix + spec) 으로 보완
- **legacy v7 회귀**: m01~m07 은 새 픽처 사전(class_map) 기준이 아닌 옛 사전 사용 — 같은 도면에 대해 다른 카테고리 분포가 나올 수 있음

---

## 설치는 별도

설치/포팅 절차: **[INSTALL.md](INSTALL.md)** 참조.
요점:
1. `AI/` 폴더 통째 복사
2. Python 3.10+ venv → `pip install -r requirements.txt`
3. PyTorch 는 CUDA 빌드를 별도 설치 (INSTALL 가이드)
4. `.env` 생성 (`AI_GPU_DEVICE` 등)
5. `python pipeline/config.py` 로 모델 경로 확인 → 모두 `exists=True` 면 OK
6. `python pipeline/run.py --dxf sample.dxf --name test` 로 sanity check
