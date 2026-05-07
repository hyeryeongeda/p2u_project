# [TIL] AI Graph JSON을 기존 DiagramScene 렌더러에 연결할 때 필요한 Adapter 계층

## 1. 배경

AI/BE가 반환하는 P&ID 분석 결과는 기존 프론트 렌더러가 바로 이해하는 `DiagramScene` 형식이 아니었다.

AI Graph JSON은 대략 다음과 같은 구조를 가진다.

```text
image_size_px
nodes[].bbox_px
edges[].polyline_px
groups[]
```

프론트 렌더러는 `DiagramScene`, `DiagramNode`, `DiagramEdge`, `DiagramSegment`를 입력으로 사용하고 있었기 때문에 중간 변환 계층이 필요했다.

---

## 2. 문제 1: AI Graph JSON 전용 DTO가 없음

### 에러 상황

AI graph JSON이 그대로 내려오면 기존 `DrawingApiResultMapper`가 해당 payload를 안정적으로 처리하지 못할 수 있었다.

특히 top-level `edges`가 있다는 점 때문에 기존 analysis document 계열 payload로 오인될 가능성이 있었다.

### 원인

API 응답 경계에 AI graph 전용 DTO와 mapper가 없었다.

기존 mapper는 다음 순서로 payload를 처리하고 있었다.

```text
scene JSON
→ analysis document
→ legacy result
```

하지만 AI graph JSON은 기존 형식들과 일부 필드명이 겹치면서도 실제 구조는 달랐다.

### 해결

AI graph 전용 DTO와 mapper를 추가했다.

```text
AI Graph JSON
→ AiGraphResultDto
→ AiGraphSceneMapper
→ DiagramScene
→ DiagramCanvasView
```

전용 감지 함수도 추가해 analysis document보다 먼저 처리하도록 했다.

```csharp
if (LooksLikeAiGraphResult(payload))
{
    return AiGraphSceneMapper.ToDiagramScene(payload);
}
```

---

## 3. 문제 2: 숫자/문자열 ID 타입 혼용

### 에러 상황

실제 샘플에서 일부 ID 필드가 문자열이 아니라 숫자로 내려왔다.

예시:

```text
nodes[].pipe_groups
nodes[].reachable_symbols
edges[].pipe_group_id
groups[].group_id
```

기존 DTO에서 해당 필드를 `string` 또는 `IReadOnlyList<string>`으로 선언하면 `System.Text.Json` 역직렬화 단계에서 실패할 수 있었다.

### 원인

초기 DTO가 필드명만 보고 ID 계열 값을 문자열로 가정했다.

하지만 실제 AI graph JSON에서는 다음처럼 타입이 섞여 있었다.

- `node_id`: 문자열
- `edge_id`: 문자열
- `symbol_ids`: 문자열 배열
- `pipe_group_id`: 숫자 가능
- `group_id`: 숫자 가능

### 해결

렌더링에 직접 쓰지 않는 보존용 metadata 필드는 `JsonElement`로 받았다.

```csharp
public IReadOnlyList<JsonElement>? PipeGroups { get; init; }

public JsonElement? PipeGroupId { get; init; }
```

그리고 mapper에서 표시용 문자열이 필요할 때만 안전하게 변환했다.

```csharp
private static string? ToDisplayString(JsonElement? value)
{
    if (value is null)
    {
        return null;
    }

    return value.Value.ValueKind switch
    {
        JsonValueKind.String => value.Value.GetString(),
        JsonValueKind.Number => value.Value.GetRawText(),
        _ => value.Value.GetRawText()
    };
}
```

---

## 4. 문제 3: 렌더링 계약과 원본 AI 계약을 분리해야 함

### 에러 상황

AI graph JSON에는 `image_path` 같은 필드가 있었지만 기존 `DiagramScene` 모델에는 배경 이미지 렌더링 필드가 없었다.

또한 AI graph의 `bbox_px`, `polyline_px`는 pixel 기반 좌표였고 기존 scene/document mock과 좌표 단위가 달랐다.

### 원인

AI 결과 계약과 프론트 렌더링 계약이 동일하지 않았다.

AI 결과를 렌더러에 직접 맞추려고 하면 다음 문제가 생긴다.

- AI JSON shape 변경에 취약함
- 렌더러가 API 계약을 너무 많이 알게 됨
- mock scene, legacy scene, AI graph 분기가 화면 계층으로 새어 나감

### 해결

API 응답 경계에서만 shape를 분기하고, 렌더러에는 항상 `DiagramScene`만 전달했다.

```text
API shape variants
→ DrawingApiResultMapper
→ DiagramScene
→ Renderer
```

---

## 5. 배운 점

API 계약이 확정되지 않은 AI 결과를 다룰 때는 DTO를 지나치게 엄격하게 잡으면 위험하다.

특히 다음 필드는 실제 샘플 기준으로 타입을 확인해야 한다.

- id 계열 필드
- metadata 필드
- bbox/polyline 좌표
- optional 배열
- wrapper 내부 data 구조

렌더링에 직접 쓰는 핵심 필드는 타입을 명확히 잡고, 보존용 metadata는 `JsonElement`로 유연하게 받는 편이 안전했다.

---

## 6. 체크리스트

- [ ] API 응답 shape별 감지 순서가 안전한가?
- [ ] AI graph 전용 DTO가 있는가?
- [ ] 기존 AnalysisDocument로 오인될 가능성이 없는가?
- [ ] 숫자/문자열 혼용 필드를 방어했는가?
- [ ] 렌더러는 API shape를 모르고 `DiagramScene`만 받는가?
- [ ] 원본 metadata는 필요 시 보존하되 렌더링과 분리했는가?

---

## 7. 한 줄 요약

AI 결과 JSON은 바로 렌더링하지 말고, API 경계에서 전용 Adapter를 거쳐 프론트 표준 scene 모델로 변환해야 한다.
