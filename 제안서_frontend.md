# 제안서 — Frontend 측 (AI 엔진 추상화 대응)

## 0. 배경 / 목표

AI 측이 [표준 계약](제안서_AI.md) 을 따르고 backend 가 [generic runner](제안서_backend.md) 로 받기 시작하면, **frontend 가 받는 schema 가 풍부해지고 enum 이 확장**된다 (특히 `fine_class`). 호환성을 깨지 않고 새 정보를 활용하도록 정리.

이 문서는 frontend (WPF C#) 팀의 작업 명세.

## 1. schema 변경 영향 분석

### 1-1. 현재 받는 응답 ([DrawingAnalysisDocumentDto](frontend/Services/Analysis/Dtos/) 등)

```
DrawingAnalysisDocumentDto
├─ Symbols   : { id, type, bbox, text, confidence }
├─ Edges     : { id, from, to, polyline, label? }
├─ Texts     : { id, content, bbox }
└─ Metadata  : { engine?, ... }
```

### 1-2. 표준 계약 후 추가되는 필드

```
node
├─ id, type, bbox, confidence, text                     # 그대로
└─ fine_class : string?    NEW   ex) "gate_valve", "ball_valve"

edge
└─ label      : string?    유지/풍부화

metadata
├─ engine     : string     ex) "v3"
├─ model_versions : { detect, classify }      NEW
├─ weights     : { ... }                      NEW (정보용)
└─ use_vlm     : bool                         NEW (v3 만)
```

→ 기존 필드 호환 유지 + **신규 nullable 필드만 추가**. 깨지는 변경 아님.

### 1-3. type enum 확장 가능성

backend 가 AI 의 매핑을 그대로 받음. type 은 기존 6 종(`valve/fitting/instrument/equipment/annotation/rotating`) 유지 약속이지만, fine_class 가 새로 생김. frontend 에서 unknown type 방어 코드 점검 필요.

## 2. 작업 항목

### 2-1. (필수) DTO 에 `FineClass` / `MetadataExt` 필드 추가

[frontend/Services/Analysis/Dtos/](frontend/Services/Analysis/Dtos/) (현재 위치 추정):

```csharp
public sealed class DrawingSymbolDto {
    public string Id { get; init; } = "";
    public string Type { get; init; } = "";
    public string? FineClass { get; init; }   // NEW (nullable)
    public BoundingBoxDto Bbox { get; init; } = new();
    public string? Text { get; init; }
    public double Confidence { get; init; }
}

public sealed class DrawingMetadataDto {
    public string? Engine { get; init; }
    public Dictionary<string, string>? ModelVersions { get; init; }   // NEW
    public Dictionary<string, string>? Weights { get; init; }         // NEW
    public bool? UseVlm { get; init; }                                // NEW
    // 기존 필드 유지
}
```

JSON 키는 backend (= AI 측 result.json) 와 일치 — `fine_class`, `model_versions`. C# 의 `JsonPropertyName` 어트리뷰트 활용.

### 2-2. (필수) unknown type 방어

[Controls/Diagram/SymbolTemplateSelector.cs](frontend/Controls/Diagram/SymbolTemplateSelector.cs) 등 type → DataTemplate 매핑하는 곳:

```csharp
// 모르는 type 도 fallback 으로 표시되도록
return type switch {
    "valve" => valveTemplate,
    "fitting" => fittingTemplate,
    // ...
    _ => unknownTemplate ?? annotationTemplate  // 빈 박스 + 라벨
};
```

이미 그렇게 돼있으면 OK, 확인만.

### 2-3. (권장) FineClass 표시

valve 의 경우 `fine_class = "gate_valve"` 면 사용자에게 더 정확한 정보 노출:

- DiagramSymbolControl 의 tooltip 에 `FineClass ?? Type` 표시
- ResultReview 의 심볼 detail panel 에 fine_class 필드 추가
- 검색/필터링 시 fine_class 키워드 매칭 (옵션)

### 2-4. (옵션) 엔진 선택 UI

UploadView 에서 엔진 선택 dropdown 노출 (이미 있다면 v3 추가만):

```csharp
// UploadViewModel
public ObservableCollection<EngineOption> AvailableEngines { get; }
// /api/v1/drawings/engines 응답으로 채움

public EngineOption SelectedEngine { get; set; }  // default 는 응답의 "default": true
```

대안: 자동 default 사용 — UI 단순화 (현재 동작 유지).

### 2-5. (옵션) Metadata 패널 — 엔진 / 모델 버전 노출

ResultReview 화면 상단에 작은 영역으로:
```
엔진: v3   |   detect: v9, classify: v3+v5   |   VLM: 사용
```

운영 / 디버깅 가치는 있지만 사용자 가치는 낮음 — 우선순위 ↓.

## 3. 검증

### 3-1. 호환성 회귀 테스트

- 기존 pid 엔진 응답 (fine_class 없음) 으로 정상 렌더링되는지
- 새 v3 엔진 응답 (fine_class 있음) 으로 정상 렌더링되는지
- type 이 enum 밖 값 (예: 오타) 일 때 unknownTemplate 으로 표시되는지

### 3-2. (권장) schema validator

[RenderDiagnosticsLogger](frontend/Services/Analysis/RenderDiagnosticsLogger.cs) 패턴으로 schema sanity check:

```csharp
internal static class ResponseSchemaValidator {
    public static void ValidateOrLog(DrawingAnalysisDocumentDto dto) {
        if (string.IsNullOrEmpty(dto.SchemaVersion)) {
            RenderDiagnosticsLogger.LogSceneWarning("schema",
                "schema_version missing — old backend?");
        }
        // type 이 known enum 인지 체크 등
    }
}
```

응답이 이상해도 표시는 되게 두고 (best-effort), 로그에만 경고.

### 3-3. e2e 시연

- backend B2 단계 완료 후, frontend 가 추가 작업 없이도 동작하는지 (필수 호환)
- backend B3 단계에서 v3 응답이 들어왔을 때 fine_class 가 표시되는지 (권장 작업)

## 4. 단계별 진행

| 단계 | 작업 | 의존성 |
|---|---|---|
| F1 | DTO 에 nullable 신규 필드 추가 (2-1) | backend B2 완료 권장 (실제 응답 확인) |
| F2 | unknown type 방어 (2-2) 확인/패치 | F1 |
| F3 | FineClass 표시 (2-3) | F1 |
| F4 | 엔진 선택 UI (2-4, 옵션) | backend `/engines` API 동작 |
| F5 | 메타데이터 패널 (2-5, 옵션) | F3 |

F1 → F2 → F3 까지가 필수 라인. F4/F5 는 별도 PR.

## 5. 위험 / 트레이드오프

| 항목 | 위험 | 완화 |
|---|---|---|
| backend 응답이 AI 의 result.json 과 1:1 매핑 안 될 수 있음 | wrapper 변환 시점에 차이 발생 | backend 측 (제안서_backend.md 1-1) 가 result.json 을 그대로 응답 본문으로 전달 약속 |
| schema_version 정책 미준수 | 1.x 안에서 깨지는 변경 들어오면 frontend 패치 강제 | additive only 정책 — 명문화는 제안서_AI.md 1-4 |
| 엔진 선택 UI 추가 시 default 동작 변경 | 사용자가 모르고 v21 선택 → 가중치 없어 실패 | 백엔드 `/engines` 의 `default:true` 만 노출, 나머진 advanced 토글 안에 |

## 6. 부수 정리 (인수인계.md 미해결 항목 포함)

- [ ] [App.xaml.cs:51](frontend/App.xaml.cs) `PID_USE_REAL_API` 환경변수 의존 — Mock vs Real API 토글. start-all.ps1 자동 셋업 PR 권장
- [ ] frontend 의 ApiClient 에 로깅 부재 — request/response 추적 어려움. `Debug.WriteLine` 정도라도 추가하면 디버깅 용이 ([인수인계.md] 10 절 참조)

## 7. 의문 / 협의 필요

- [ ] `fine_class` 의 화면 표기 — Type 옆 작은 글씨? Tooltip 만? 디자인 / UX 협의
- [ ] `node.type` 미존재 (`null`) 시 표시 정책 — "unknown" 카테고리 신설 vs fallback to annotation
- [ ] 엔진 선택 UI 가 사용자 가치 있는지 — power user 대상이라면 admin 화면에만 두는 옵션
- [ ] `metadata.weights` 같은 운영 정보 frontend 노출 — 디버그 빌드에만? 항상?
