# AI Graph JSON 스키마

FE(`AiGraphSceneMapper.cs`)가 소비하는 `graph.json` 계약.
모든 파이프라인 버전(g_export / v22 / v23 / yh)이 이 스키마를 준수해야 한다.

---

## 최상위

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `image_size_px` | `[number, number]` | ✅ | 이미지 너비/높이 (px). FE 판별 조건. |
| `image_path` | `string` | ✅ | 파일명만 (경로 제외). e.g. `"full_color.png"` |
| `scene` | `{ width: int, height: int }` | ✅ | `image_size_px`와 동일한 값 |
| `dxf_bbox` | `[number, number, number, number] \| null` | — | DXF 좌표계 `[xmin, ymin, xmax, ymax]` |
| `nodes` | `Node[]` | ✅ | FE 판별 조건. |
| `edges` | `Edge[]` | ✅ | FE 판별 조건. |
| `groups` | `Group[]` | ✅ | |

> FE가 AI graph로 판별하는 조건: `image_size_px`(Array) + `nodes`(Array) + `edges`(Array) 존재,
> 그리고 `nodes[*].bbox_px` 또는 `edges[*].polyline_px` 중 하나 이상 존재.

---

## Node

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `node_id` | `string` | ✅ | 고유 식별자. e.g. `"sym_0"`, `"text_0"` |
| `type` | `string` | ✅ | `"symbol"` \| `"text_symbol"` \| `"dangling_text_symbol"` |
| `bbox_px` | `[x1, y1, x2, y2]` | ✅ | 없으면 FE가 노드 skip |
| `category` | `string` | ✅ | `VALVE` \| `INSTRUMENT` \| `FITTING` \| `EQUIPMENT` \| `TANK` \| `PUMP` \| `OTHER` |
| `essential` | `boolean` | ✅ | `true` → 강조 렌더링 |
| `tag` | `string \| null` | — | 심볼 라벨. e.g. `"AV-101"` |
| `class_final` | `string \| null` | ✅ 필수 | 세부 분류. FE alias mapper 최우선 탐색 키. FINE_CLASSES 31종 또는 standalone 카테고리. |
| `pipe_groups` | `number[]` | — | 이 심볼이 닿은 pipe-group id 목록 |
| `reachable_symbols` | `number[]` | — | 같은 group 공유 심볼 목록 |

---

## Edge

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `edge_id` | `string` | ✅ | 고유 식별자. e.g. `"pipe_0"` |
| `type` | `string` | ✅ | `"pipe"` |
| `polyline_px` | `[x, y][]` | ✅ | 2점 이상. 없으면 from/to node 중심점으로 fallback |
| `from_node` | `string \| null` | — | `node_id` 참조 |
| `to_node` | `string \| null` | — | `node_id` 참조 |
| `status` | `string` | ✅ | `"connected"` \| `"one_dangling"` \| `"both_dangling"` \| `"self_loop"` |
| `group_status` | `string` | ✅ | ★ 색상 결정 우선. `"group_full"` \| `"group_full_labeled"` \| `"group_partial"` \| `"group_orphan"` |
| `pipe_group_id` | `number \| null` | — | union-find 그룹 id |
| `logical_group_id` | `number \| null` | — | 동일 line_number 공유 파이프 그룹 id |

> edge 색상: `group_full` → `#22C55E` / `group_partial` → `#F59E0B` / `group_orphan` → `#EF4444`

---

## Group

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `group_id` | `number` | ✅ | union-find 그룹 id |
| `status` | `string` | ✅ | `"group_full"` \| `"group_partial"` \| `"group_orphan"` |
| `n_pipes` | `number` | ✅ | 그룹 소속 파이프 수 |
| `n_symbols` | `number` | ✅ | 그룹에 연결된 심볼 수 |
| `pipe_ids` | `string[]` | ✅ | e.g. `["pipe_0", "pipe_1"]` |
| `symbol_ids` | `string[]` | ✅ | e.g. `["sym_0", "sym_2"]` |

> group_status 기준: `n_symbols >= 2` → `group_full` / `== 1` → `group_partial` / `== 0` → `group_orphan`
