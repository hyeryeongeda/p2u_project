# MockScenes

이 폴더는 실제 분석 서버 없이 WPF 결과 화면, 도면 렌더러, mapper/parser 호환성을 확인하기 위한 mock JSON을 보관한다. 파일은 삭제하지 않고 용도에 따라 `Dashboard`와 `Fixtures`로 나눈다.

## 폴더 구분

- `Dashboard`: 앱의 mock 대시보드에 직접 노출되는 일반 도면 mock이다. `MockDrawingListService.s_seed`에 등록된 파일만 Home 목록에 표시된다.
- `Fixtures`: empty, partial, legacy, backend contract처럼 특정 상태나 mapper/parser 검증을 위한 payload다. 기본 화면에는 노출하지 않고 `PID_MOCK_SCENE` 환경변수로 수동 검증한다.

## Dashboard 파일

- `asset-fallback-scene.json`: 기본 fallback mock scene 또는 기본 분석 mock으로 사용되는 파일이다.
- `plant-distribution-high-density-scene.json`: 대시보드에 노출되는 고밀도 플랜트 분포 mock이다.
- `branch-manifold-mid-scene.json`: 대시보드에 노출되는 branch/manifold 계열 mock이다.
- `response-layout-showcase.json`: 레이아웃/렌더링 확인용 대시보드 mock이다.
- `dxf3_graph_total_2026_04_30.json`: 실제 AI graph 샘플 기반 대형 scene mock이다.

## Fixtures 파일

- `backend-scene-contract.json`: backend scene contract 검증용 fixture다.
- `empty-result.json`: empty result UI 확인용 fixture다.
- `legacy-connections-result.json`: legacy connections/parser fallback 확인용 fixture다.
- `no-scene-partial-result.json`: scene이 없거나 부분 결과만 있는 상태 확인용 fixture다.

## 로딩 방식

mock 대시보드에 표시되는 파일은 `MockDrawingListService.s_seed`에 등록된 `Dashboard` 파일이다. `Fixtures` 파일은 `s_seed`에 등록하지 않으므로 Home 목록에 자동 노출되지 않는다.

`MockAnalysisSceneLoader`는 `Assets/MockScenes` 하위 폴더 전체에서 JSON을 찾는다. 따라서 `Dashboard`와 `Fixtures` 파일 모두 빌드 출력 폴더에 복사된 뒤 로드될 수 있다.

`PID_MOCK_SCENE`은 기존처럼 확장자 없는 파일명만으로도 동작해야 한다. 예: PID_MOCK_SCENE=empty-result, PID_MOCK_SCENE=no-scene-partial-result, PID_MOCK_SCENE=backend-scene-contract

하위 폴더를 명시해도 동작한다. 예: PID_MOCK_SCENE=Dashboard/asset-fallback-scene, PID_MOCK_SCENE=Fixtures/empty-result

파일명만으로 찾았을 때 같은 이름이 여러 폴더에 있으면 로더는 모호한 선택을 막기 위해 예외를 발생시킨다. 이 경우 `Dashboard/name` 또는 `Fixtures/name`처럼 상대 경로를 지정한다.

## 삭제 시 영향

- `Dashboard` 파일을 삭제하면 mock 대시보드 항목 또는 결과 화면 진입 검증이 깨질 수 있다.
- `Fixtures` 파일을 삭제하면 기본 화면에는 변화가 없어 보여도 empty, partial, legacy, backend contract 수동 검증 흐름이 사라진다.
- fixture 파일은 안 쓰는 파일이 아니라 기본 목록에 노출하지 않는 검증용 파일이다.

## 새 파일 추가 기준

- Home mock 대시보드에 보여야 하는 일반 도면 mock은 `Dashboard`에 추가한다.
- `Dashboard` mock을 추가한 뒤에는 `MockDrawingListService.s_seed`에 등록해야 목록에 표시된다.
- 특정 mapper/parser/UI 상태 검증용 payload는 `Fixtures`에 추가한다.
- `Fixtures` 파일을 추가한 뒤에는 `PID_MOCK_SCENE`으로 로드 가능한지 확인하고 이 README의 파일 목록을 갱신한다.

## 이동 또는 삭제 전 체크리스트

- JSON payload 내부 내용을 변경하지 않았는지 확인한다.
- `frontend.csproj`가 `Assets/MockScenes/**/*.json`을 output에 복사하는지 확인한다.
- `dotnet build`를 실행한다.
- mock 모드에서 Home 대시보드의 Dashboard 항목 수가 유지되는지 확인한다.
- 각 Dashboard mock 결과 화면 진입을 확인한다.
- PID_MOCK_SCENE=empty-result, PID_MOCK_SCENE=no-scene-partial-result, PID_MOCK_SCENE=legacy-connections-result, PID_MOCK_SCENE=backend-scene-contract 수동 로드를 확인한다.
- 파일을 삭제해야 한다면 먼저 자동 테스트나 대체 fixture가 있는지 확인한다.
