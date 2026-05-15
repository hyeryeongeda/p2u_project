# AI Graph JSON 스키마 합의 문서

> **진실의 근거(Source of Truth):** 프론트엔드 DTO 및 매퍼
> - `frontend/Services/Analysis/Dtos/AiGraphResultDto.cs`
> - `frontend/Services/Analysis/AiGraphSceneMapper.cs`
>
> **생산자:** `AI/pipeline/stages/g_export.py`

---

## 1. 최상위 구조

```json
{
  "image_size_px": [3840, 2160],
  "image_path": "full_color.png",
  "scene": { "width": 3840, "height": 2160 },
  "dxf_bbox": [0.0, 0.0, 1000.0, 700.0],
  "nodes": [...],
  "edges": [...],
  "groups": [...],
  "stats": { ... }
}
```

| 필드 | 타입 | 필수 | FE 사용 여부 | 설명 |
|---|---|---|---|---|
| `image_size_px` | `number[2]` | ✅ 필수 | ✅ 씬 크기 결정 | `LooksLikeAiGraphResult` 판별 조건 |
| `image_path` | `string` | ✅ 필수 | ✅ 씬 정규화 ID | 파일명만 (경로 제외). e.g. `"full_color.png"` |
| `scene` | `{ width, height }` | ✅ 필수 | ✅ 씬 크기 보조 | `image_size_px`와 동일한 값 |
| `dxf_bbox` | `number[4] \| null` | — | — | `[xmin, ymin, xmax, ymax]` DXF 좌표계 |
| `nodes` | `Node[]` | ✅ 필수 | ✅ | `LooksLikeAiGraphResult` 판별 조건 |
| `edges` | `Edge[]` | ✅ 필수 | ✅ | `LooksLikeAiGraphResult` 판별 조건 |
| `groups` | `Group[]` | — | — | 파이프 그룹 메타 (현재 매퍼 직접 미사용) |
| `stats` | `object` | — | ❌ 미사용 | 디버깅용 통계 |

> **판별 조건 (`LooksLikeAiGraphResult`):**
> `image_size_px`(Array) + `nodes`(Array) + `edges`(Array) 모두 존재하고,
> `nodes[*].bbox_px` 또는 `edges[*].polyline_px` 중 하나 이상 존재해야 AI graph 경로로 파싱됨.

---

## 2. Node 객체

```json
{
  "node_id": "sym_0",
  "type": "symbol",
  "bbox_px": [100.0, 200.0, 180.0, 280.0],
  "category": "VALVE",
  "essential": true,
  "tag": "AV-101",
  "fine_class": "Normal_Open_Air_Valve",
  "pipe_groups": [0, 2],
  "reachable_symbols": [3, 7]
}
```

| 필드 | 타입 | 필수 | FE 사용 여부 | 설명 |
|---|---|---|---|---|
| `node_id` | `string` | ✅ 필수 | ✅ DiagramNode.Id | `"sym_{i}"` / `"text_{i}"` / `"dangling_{i}"` |
| `type` | `string` | ✅ 필수 | ✅ 노드 타입 판별 | `"symbol"` \| `"text_symbol"` \| `"dangling_text_symbol"` |
| `bbox_px` | `number[4]` | ✅ 필수 | ✅ 위치/크기 결정 | `[x1, y1, x2, y2]`. 없으면 노드 skip |
| `category` | `string` | ✅ 필수 | ✅ 노드 종류 결정 | `VALVE` \| `INSTRUMENT` \| `FITTING` \| `EQUIPMENT` \| `TANK` \| `PUMP` \| `OTHER` |
| `essential` | `boolean` | ✅ 필수 | ✅ 상태/색상 결정 | `true` → state=`"essential"`, 강조 색상 |
| `tag` | `string \| null` | — | ✅ 라벨/ID fallback | e.g. `"AV-101"`. 없으면 `null` |
| `fine_class` | `string \| null` | — | ✅ 심볼 alias 매핑 | `[JsonExtensionData]` 경로로 전달. alias mapper 최우선 사용 |
| `pipe_groups` | `number[]` | — | ❌ 미사용 | 이 심볼이 닿은 pipe-group id 목록 |
| `reachable_symbols` | `number[]` | — | ❌ 미사용 | 같은 group 공유 심볼 목록 |

> **노드 렌더링 우선순위:**
> `fine_class` (alias mapper) → `category` 키워드 매칭 → `tag` prefix 매칭 → `"unknown"`

---

## 3. Edge 객체

```json
{
  "edge_id": "pipe_0",
  "type": "pipe",
  "polyline_px": [[100.0, 200.0], [300.0, 200.0], [300.0, 400.0]],
  "length_px": 400.0,
  "from_node": "sym_0",
  "to_node": "sym_3",
  "status": "connected",
  "pipe_group_id": 1,
  "group_status": "group_full",
  "logical_group_id": 0
}
```

| 필드 | 타입 | 필수 | FE 사용 여부 | 설명 |
|---|---|---|---|---|
| `edge_id` | `string` | ✅ 필수 | ✅ DiagramEdge.Id | `"pipe_{i}"`. fallback 우선순위: `edge_id` → `logical_group_id` → `pipe_group_id` → `"edge-{i}"` |
| `type` | `string` | — | ✅ RouteType 구성 | `"pipe"` |
| `polyline_px` | `[x,y][]` | ✅ 필수 | ✅ 세그먼트 좌표 | 2점 이상 필요. 없으면 from/to node 중심점으로 fallback |
| `from_node` | `string \| null` | — | ✅ DiagramEdge.From | `"sym_{i}"` 형식 |
| `to_node` | `string \| null` | — | ✅ DiagramEdge.To | `"sym_{i}"` 형식 |
| `status` | `string` | — | ✅ 색상/RouteType | `"connected"` \| `"one_dangling"` \| `"both_dangling"` \| `"self_loop"` |
| `group_status` | `string` | ✅ 필수 | ✅ ★ 색상 결정 (우선) | `"group_full"` → 녹 / `"group_partial"` → 황 / `"group_orphan"` → 적 |
| `pipe_group_id` | `number \| null` | — | ✅ edge ID fallback | union-find 그룹 id |
| `logical_group_id` | `number \| null` | — | ✅ edge ID fallback | 동일 line_number 공유 파이프 그룹 id |
| `length_px` | `number \| null` | — | ❌ 미사용 | 파이프 총 길이 (px) |

> **edge 색상 결정 로직 (`ResolveEdgeColor`):**
> `group_status` 우선, 없으면 `status` 사용.
> `group_full` / `connected` → `#22C55E` (녹)
> `group_partial` / `partial` → `#F59E0B` (황)
> `group_orphan` / `orphan` → `#EF4444` (적)
> 그 외 → `#9CA3AF` (회)

---

## 4. Group 객체

```json
{
  "group_id": 1,
  "status": "group_full",
  "n_pipes": 5,
  "n_symbols": 3,
  "pipe_ids": ["pipe_0", "pipe_1", "pipe_4"],
  "symbol_ids": ["sym_0", "sym_2", "sym_7"]
}
```

| 필드 | 타입 | 필수 | FE 사용 여부 | 설명 |
|---|---|---|---|---|
| `group_id` | `number` | ✅ 필수 | — | union-find 그룹 id |
| `status` | `string` | ✅ 필수 | — | `"group_full"` \| `"group_partial"` \| `"group_orphan"` |
| `n_pipes` | `number` | ✅ 필수 | — | 그룹 소속 파이프 수 |
| `n_symbols` | `number` | ✅ 필수 | — | 그룹에 연결된 심볼 수 |
| `pipe_ids` | `string[]` | ✅ 필수 | — | `"pipe_{i}"` 형식 |
| `symbol_ids` | `string[]` | ✅ 필수 | — | `"sym_{i}"` 형식 |

> **group_status 판별 기준:**
> `n_symbols >= 2` → `group_full` / `n_symbols == 1` → `group_partial` / `n_symbols == 0` → `group_orphan`

---

## 5. 스키마 변경 이력

| 날짜 | 변경 내용 | 커밋 |
|---|---|---|
| 2026-05-04 | FE DTO 최초 정의 (`m07_export` 스키마 기반) | `2fffe98` |
| 2026-05-13 | `g_export.py` 신규 작성 (exec_v3) — groups 일부 필드 누락 | `e36df44` |
| 2026-05-13 | `scene`, `dxf_bbox` 추가 | `17cb8eb` |
| 2026-05-15 | groups `status`/`n_pipes`/`pipe_ids` 추가, `image_path` 추가, `logical_group_id` 추가 | `9aa48d2`, `d24ae1d` |
