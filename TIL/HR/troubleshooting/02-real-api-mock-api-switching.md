# [TIL] Real API와 Mock API 분기는 DI부터 화면 진입 흐름까지 함께 봐야 한다

## 1. 배경

프로젝트에서는 `PID_USE_REAL_API` 설정에 따라 실제 백엔드 API와 mock 데이터를 전환해서 사용한다.

처음에는 업로드/분석 플로우만 real API로 연결하면 된다고 생각했지만, 실제로는 다음 경로들도 함께 분기되어야 했다.

- 홈 도면 목록 조회
- 기존 도면 열기
- 도면 결과 조회
- mock scene seed 노출
- 홈 화면 재진입 시 목록 재조회

---

## 2. 문제 1: Real API 모드인데 홈 목록은 mock 데이터를 사용함

### 에러 상황

`PID_USE_REAL_API=true`로 실행했는데도 홈/대시보드의 기존 도면 목록이 항상 `MockDrawingListService`에서 로드됐다.

또한 기존 도면을 클릭하면 실제 result API가 아니라 mock scene을 만들어 결과 화면으로 이동했다.

### 원인

DI 구성에서 real API 모드임에도 목록 서비스가 mock으로 고정되어 있었다.

```csharp
services.AddSingleton<IDrawingListService, MockDrawingListService>();
```

또한 `HomeViewModel.OpenDrawing()`은 result API를 호출하지 않고 mock result 생성 로직을 직접 사용하고 있었다.

### 해결

real API 모드에서는 `ApiDrawingListService`를 주입하도록 변경했다.

```csharp
if (useRealApi)
{
    services.AddSingleton<IDrawingListService, ApiDrawingListService>();
    services.AddSingleton<IDrawingResultService, AnalysisApiService>();
}
else
{
    services.AddSingleton<IDrawingListService, MockDrawingListService>();
}
```

그리고 기존 도면 클릭 시 real mode에서는 다음 API를 호출하도록 분리했다.

```text
GET /api/v1/drawings/{drawing_id}/result
```

---

## 3. 문제 2: 홈 화면 재진입 시 목록이 갱신되지 않음

### 에러 상황

분석 완료 후 결과 화면에서 대시보드로 돌아왔지만 새로 저장된 결과가 목록에 나타나지 않았다.

### 원인

`HomeViewModel`이 생성자에서만 `LoadAsync()`를 호출하고 있었다.

ViewModel이 history에서 재사용되는 경우 생성자는 다시 실행되지 않는다.  
따라서 홈 화면으로 돌아와도 목록 조회가 다시 실행되지 않았다.

### 해결

목록 로딩을 `OnNavigatedTo()` 기준으로 옮겼다.

```csharp
public override void OnNavigatedTo()
{
    Session.CurrentStep = WorkflowStep.Home;
    UserMenu.Refresh();
    SyncProcessingStateFromSession();
    _ = LoadAsync();
}
```

동시에 중복 로딩을 막기 위해 `IsLoading` guard를 유지했다.

---

## 4. 문제 3: mock 파일은 존재하지만 홈 목록에 노출되지 않음

### 에러 상황

`frontend/Assets/MockScenes/dxf3_graph_total_2026_04_30.json` 파일은 존재하고 빌드 출력에도 복사됐지만 홈 mock 목록에는 표시되지 않았다.

### 원인

`MockDrawingListService`는 폴더 전체를 자동 스캔하지 않고 `s_seed`에 등록된 항목만 반환한다.

즉, 파일이 존재해도 seed에 없으면 사용자가 선택할 수 없다.

### 해결

`MockDrawingListService.s_seed`에 항목을 명시적으로 추가했다.

```csharp
new()
{
    Id = "DR-2026-005",
    Title = "DXF3 Graph Total 2026-04-30",
    SceneFileName = "dxf3_graph_total_2026_04_30",
    CreatedAt = new DateTime(2026, 4, 30),
    ModifiedAt = new DateTime(2026, 4, 30)
}
```

---

## 5. 배운 점

Real API와 mock API를 함께 쓰는 프로젝트에서는 단순히 API service 하나만 바꾸면 안 된다.

다음 흐름이 모두 같은 모드 기준으로 연결되어야 한다.

```text
목록 조회
→ 항목 선택
→ 결과 조회
→ Session 저장
→ 결과 화면 표시
→ 홈 복귀 시 재조회
```

한 경로라도 mock에 남아 있으면 real API 검증이 제대로 되지 않는다.

---

## 6. 체크리스트

- [ ] real mode에서 목록 서비스가 실제 API를 사용하는가?
- [ ] 기존 도면 클릭 시 mock result를 직접 생성하지 않는가?
- [ ] result 조회 서비스가 DI로 분리되어 있는가?
- [ ] 홈 화면 재진입 시 목록을 다시 조회하는가?
- [ ] mock 파일 추가 시 seed 등록이 필요한 구조인지 확인했는가?
- [ ] mock 검증용 fixture가 사용자 목록에 노출되지 않도록 분리했는가?

---

## 7. 한 줄 요약

Real/mock 분기는 서비스 하나의 문제가 아니라, 사용자가 화면에서 진입하는 전체 데이터 흐름의 문제다.
