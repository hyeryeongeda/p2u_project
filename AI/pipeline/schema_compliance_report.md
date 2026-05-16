# AI Graph Schema 준수 현황 보고서

**기준 스키마:** `ai_graph_schema.md` (FE `AiGraphSceneMapper.cs` 계약)  
**작성일:** 2026-05-16  
**검토 대상:** baseline / robust / precision / strict / omni (5개 파이프라인)

---

## 요약 테이블

| 파이프라인 | 구 명칭 | export 모듈 | 스키마 준수 | 치명적 결함 | 구조적 한계 |
|---|---|---|:---:|:---:|:---:|
| **baseline** | v22 | `m11_export/__init__.py` | ⚠️ | 2건 | — |
| **robust** | v23 | `m6_export/__init__.py` | ✅ | 0건 | 2건 |
| **precision** | v24 | `stages/g_export.py` | ✅ | 0건 | — |
| **strict** | yh | `run.py` → `_to_graph_schema()` | ✅ | 0건 | 2건 |
| **omni** | — | (미구현) | ❌ | — | — |

> **치명적 결함**: FE 렌더링·그룹 기능 오동작 유발 가능  
> **구조적 한계**: 파이프라인 아키텍처상 생성 불가 (FE fallback으로 처리됨)

---

## 1. baseline (구 v22)

**export 위치:** [baseline/m11_export/__init__.py](baseline/m11_export/__init__.py:240)

### 준수 항목

| 필드 | 상태 | 비고 |
|---|:---:|---|
| `image_size_px` | ✅ | `[ctx.W, ctx.H]` |
| `image_path` | ✅ | `ctx.png_path.name` |
| `scene` | ✅ | `{width, height}` |
| `dxf_bbox` | ✅ | `list(ctx.info.bbox_dxf)` |
| `nodes[].node_id` | ✅ | `S_XXXX` 포맷, edge 참조와 일치 |
| `nodes[].type` | ✅ | `"symbol"` |
| `nodes[].bbox_px` | ✅ | `[xmin, ymin, xmax, ymax]` |
| `nodes[].class_final` | ✅ | YOLO class 이름 |
| `nodes[].tag` | ✅ | text 매칭 결과 |
| `edges[].edge_id` | ✅ | `E_XXXX` 포맷 |
| `edges[].polyline_px` | ✅ | DXF 폴리라인 실제 좌표 |
| `edges[].status` | ✅ | `connected` / `one_dangling` / `both_dangling` |
| `edges[].group_status` | ✅ | `group_full` / `group_partial` / `group_orphan` |
| `groups[].group_id` | ✅ | union-find 그룹 id |
| `groups[].status` | ✅ | `group_full` / `group_partial` / `group_orphan` |
| `groups[].n_pipes` / `n_symbols` | ✅ | |
| `groups[].symbol_ids` | ✅ | `S_XXXX` 포맷, node_id와 일치 |

### 결함 (2건)

#### ❌ 결함 1: `nodes[].category` 전부 `"OTHER"` 고정
- **위치:** [m11_export/__init__.py:248](baseline/m11_export/__init__.py#L248)
- **코드:** `"category": "OTHER",`
- **영향:** FE alias mapper는 `class_final` 우선이라 렌더링 정상. 단, `class_final` miss 시 category fallback이 전부 unknown 처리됨.

#### ❌ 결함 2: `groups[].pipe_ids` ↔ `edges[].edge_id` ID 불일치
- **위치:** [m11_export/__init__.py:274](baseline/m11_export/__init__.py#L274)
- **내용:** `pipe_ids`는 `P_XXXX` 포맷, `edge_id`는 `E_XXXX` 포맷
- **영향:** FE 그룹 단위 selection/highlight 기능 추가 시 group → edge 매핑 실패

---

## 2. robust (구 v23)

**export 위치:** [robust/m6_export/__init__.py](robust/m6_export/__init__.py)

### 준수 항목

| 필드 | 상태 | 비고 |
|---|:---:|---|
| `image_size_px` | ✅ | `[W, H]` |
| `image_path` | ✅ | `ctx.png_path.name` |
| `scene` | ✅ | |
| `dxf_bbox` | ✅ | `list(ctx.world_bbox)` or `null` |
| `nodes[].node_id` | ✅ | `sym_{id}` 포맷 |
| `nodes[].type` | ✅ | `"symbol"` |
| `nodes[].bbox_px` | ✅ | `s["bbox"]` |
| `nodes[].class_final` | ✅ | `s["cls"]` |
| `nodes[].category` | ✅ | `_cls_to_category()` 로 계산 (VALVE/PUMP/TANK/INSTRUMENT/EQUIPMENT/OTHER) |
| `nodes[].essential` | ✅ | `False` (v23 PALETTE10 분류 없음 — 의도된 값) |
| `edges[].edge_id` | ✅ | `pipe_{i}` 포맷 |
| `edges[].status` | ✅ | `connected` / `both_dangling` |
| `edges[].group_status` | ✅ | `group_full` / `group_orphan` |
| `groups` | ✅ | `[]` (v23 union-find 없음 — 의도된 빈 배열) |

### 구조적 한계 (2건, 결함 아님)

| 항목 | 내용 | FE 대응 |
|---|---|---|
| `edges[].polyline_px` 항상 `[]` | v23는 폴리라인 추적 없음 | FE가 from/to node 중심점 fallback으로 직선 처리 |
| `edges[].status` = `"one_dangling"` 미생성 | 연결 정보가 from/to pair만 존재 | 기능 영향 없음 |

---

## 3. precision (구 v24)

**export 위치:** [precision/stages/g_export.py](precision/stages/g_export.py)

### 준수 항목 — 전 항목 통과

| 필드 | 상태 | 비고 |
|---|:---:|---|
| `image_size_px` | ✅ | `render_out["image_size_px"]` |
| `image_path` | ✅ | `full_classify_png` 파일명 |
| `scene` | ✅ | |
| `dxf_bbox` | ✅ | `render_out.get("dxf_bbox")` |
| `nodes[].node_id` | ✅ | `sym_{i}` / `text_{ti}` / `dangling_{ti}` |
| `nodes[].type` | ✅ | `symbol` / `text_symbol` / `dangling_text_symbol` (3종 모두 지원) |
| `nodes[].bbox_px` | ✅ | |
| `nodes[].class_final` | ✅ | `fine_class` |
| `nodes[].category` | ✅ | `fe_category` (FINE_TO_FE_CATEGORY 매핑, FITTING 포함) |
| `nodes[].essential` | ✅ | PALETTE10 10종 기준 (하드코딩된 집합) |
| `nodes[].tag` | ✅ | `matched_tag_text` |
| `edges[].edge_id` | ✅ | `pipe_{i}` |
| `edges[].polyline_px` | ✅ | 실제 폴리라인 좌표 |
| `edges[].status` | ✅ | `connected` / `one_dangling` / `both_dangling` / `self_loop` (4종 모두) |
| `edges[].group_status` | ✅ | `group_full` / `group_full_labeled` / `group_partial` / `group_orphan` (4종 모두) |
| `edges[].pipe_group_id` | ✅ | |
| `edges[].logical_group_id` | ✅ | `pipe_text` 그룹 id |
| `groups[].group_id` | ✅ | |
| `groups[].status` | ✅ | |
| `groups[].n_pipes` / `n_symbols` | ✅ | |
| `groups[].pipe_ids` | ✅ | `pipe_{i}` 포맷 — `edge_id`와 완전 일치 |
| `groups[].symbol_ids` | ✅ | `sym_{box_id}` 포맷 — `node_id`와 완전 일치 |

### 특이사항 (결함 아님)

- **graph_raw.json 추가 출력:** 추상화 전 전체 노드·엣지 보존 (디버깅용). FE는 `graph.json`(essential-only 추상화본) 사용.
- **노드 여분 필드:** `fine_conf`, `fe_category`, `v3_is_valve` 등 FE가 미사용하는 필드 포함 — 무해.
- **`_abstract_essentials()`:** non-essential 노드를 제거하고 폴리라인을 이어붙이는 위상 추상화. 스키마 계약과 별개 로직.

---

## 4. strict (구 yh)

**export 위치:** [strict/run.py:112](strict/run.py#L112) → `_to_graph_schema()`

> ⚠️ `m9_export/__init__.py`, `m8_struct/__init__.py`, `m11_orchestrator/__init__.py` 는 현재 빈 파일.  
> graph.json 생성은 `run.py` 내 `_to_graph_schema()` 에서 직접 처리.

### 준수 항목

| 필드 | 상태 | 비고 |
|---|:---:|---|
| `image_size_px` | ✅ | `[W, H]` |
| `image_path` | ✅ | `{dxf_path.stem}.png` |
| `scene` | ✅ | |
| `dxf_bbox` | ✅ | `null` (yh는 DXF bbox 미추출) |
| `nodes[].node_id` | ✅ | `sym_{id}` |
| `nodes[].type` | ✅ | `"symbol"` |
| `nodes[].bbox_px` | ✅ | `bounding_box` 딕셔너리에서 topX/topY/bottomX/bottomY 추출 |
| `nodes[].class_final` | ✅ | `o["Model"]` |
| `nodes[].category` | ✅ | `_cls_to_category()` 로 계산 |
| `nodes[].essential` | ✅ | `confidence_grade == "verified"` → bool 변환 |
| `nodes[].tag` | ✅ | `text_associated` |
| `edges[].edge_id` | ✅ | `pipe_{i}` |
| `edges[].polyline_px` | ✅ | `[]` (yh 폴리라인 없음) |
| `edges[].status` | ✅ | `connected` / `both_dangling` |
| `edges[].group_status` | ✅ | `group_full` / `group_orphan` |
| `edges[].pipe_group_id` | ✅ | `null` |
| `edges[].logical_group_id` | ✅ | `null` |
| `groups` | ✅ | `[]` |

### 구조적 한계 (2건, 결함 아님)

| 항목 | 내용 | FE 대응 |
|---|---|---|
| `edges[].polyline_px` 항상 `[]` | yh는 라인 벡터 미추출 | FE가 from/to node 중심점 fallback으로 직선 처리 |
| `edges[].group_status` = `"group_partial"` / `"group_full_labeled"` 미생성 | union-find 그룹 없음 | 색상은 `group_full`(녹색) / `group_orphan`(적색)만 표시 |

---

## 5. omni

**현황:** 미구현. `__init__.py` 빈 파일. export 로직 없음.

---

## 종합 평가

### 스키마 필수 필드 준수율

| 필드 | baseline | robust | precision | strict |
|---|:---:|:---:|:---:|:---:|
| `image_size_px` | ✅ | ✅ | ✅ | ✅ |
| `image_path` | ✅ | ✅ | ✅ | ✅ |
| `scene` | ✅ | ✅ | ✅ | ✅ |
| `nodes[].node_id` | ✅ | ✅ | ✅ | ✅ |
| `nodes[].type` | ✅ | ✅ | ✅ | ✅ |
| `nodes[].bbox_px` | ✅ | ✅ | ✅ | ✅ |
| `nodes[].class_final` | ✅ | ✅ | ✅ | ✅ |
| `nodes[].category` | ❌ 항상 OTHER | ✅ | ✅ | ✅ |
| `nodes[].essential` | ⚠️ 항상 False | ⚠️ 항상 False | ✅ | ✅ |
| `edges[].edge_id` | ✅ | ✅ | ✅ | ✅ |
| `edges[].polyline_px` | ✅ | ⚠️ 빈 배열 | ✅ | ⚠️ 빈 배열 |
| `edges[].status` | ✅ | ⚠️ 2종만 | ✅ | ⚠️ 2종만 |
| `edges[].group_status` | ✅ | ⚠️ 2종만 | ✅ | ⚠️ 2종만 |
| `groups[].pipe_ids` ↔ `edge_id` 일치 | ❌ 불일치 | — (빈 배열) | ✅ | — (빈 배열) |

> ⚠️ = 스키마 위반은 아니나 기능 제한 / ❌ = 스키마 위반 또는 참조 불일치

### 잔류 수정 필요 항목

| 우선순위 | 파이프라인 | 항목 | 위치 |
|:---:|---|---|---|
| 🔴 High | baseline | `groups[].pipe_ids` 포맷 → `E_XXXX`로 통일 | [m11_export/__init__.py:274](baseline/m11_export/__init__.py#L274) |
| 🟡 Mid | baseline | `category` 실제 분류 반영 | [m11_export/__init__.py:248](baseline/m11_export/__init__.py#L248) |
| 🟢 Low | robust/strict | `essential` 항상 `False` — PALETTE10 분류 미적용 | 각 export 모듈 |
| — | omni | export 스테이지 미구현 | — |
