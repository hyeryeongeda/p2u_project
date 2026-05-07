# Frontend Dev Environment

이 문서는 WPF 프론트엔드의 dev 실행 환경, mock/real API 전환 방식, API base URL 설정을 실제 코드 기준으로 정리한다.

## 실행 모드 개요

### Mock Mode

- 기본 모드다. `PID_USE_REAL_API`를 비우거나 `false`로 두면 분석, 도면 목록, 결과 저장, 공유 권한 서비스가 mock 구현으로 등록된다.
- Home 목록은 `MockDrawingListService`의 seed와 `Assets/MockScenes/Dashboard/*.json`을 사용한다.
- 분석 결과는 `MockAnalysisService`와 `MockAnalysisSceneLoader`가 `Assets/MockScenes`에서 JSON을 읽어 만든다.
- `PID_MOCK_SCENE`으로 특정 mock scene을 수동 선택할 수 있다.
- 로그인/회원가입/관리자/부서 API 서비스는 mock 분기가 아니며 `ApiClient`를 사용한다. 서버 없이 화면 흐름만 볼 때는 `LoginViewModel`의 개발용 로컬 계정 또는 `PID_API_ACCESS_TOKEN` 주입 흐름을 사용한다.

### Real API Mode

- `PID_USE_REAL_API=true`, `1`, `yes` 중 하나로 설정하면 real API 모드가 켜진다.
- `AnalysisApiService`가 업로드, 분석 실행, polling, 결과 조회, 원본 JSON 다운로드를 담당한다.
- Home 목록은 `ApiDrawingListService`가 `AnalysisApiService.GetDrawingsAsync()`를 통해 `GET /api/v1/drawings?scope=...`를 호출한다.
- 공유 권한은 `ApiDrawingAccessGrantService`, 결과 저장 흐름은 백엔드 자동 저장 전제를 둔 `AutoSavedResultStorageService`가 등록된다.
- 앱 시작 시 환경변수를 읽으므로 mock/real 전환 또는 base URL 변경 뒤에는 WPF 앱을 재실행해야 한다.

## 환경변수

| 변수명 | 예시 값 | 설명 | 필수 여부 | 사용 위치 |
|---|---|---|---|---|
| `PID_USE_REAL_API` | `true`, `1`, `yes`, `false` | 분석/도면 목록/공유 권한/결과 저장 서비스를 real API 구현으로 등록할지 결정한다. true/1/yes만 활성으로 처리한다. | 선택. 기본값은 mock mode | `frontend/App.xaml.cs` |
| `PID_API_BASE_URL` | `http://localhost:8000` | `ApiClient`의 `HttpClient.BaseAddress`로 사용된다. 미설정 시 `http://localhost:8000`을 사용한다. | 선택. real API 검증 시 권장 | `frontend/App.xaml.cs`, `frontend/Services/Api/ApiClient.cs` |
| `PID_API_ACCESS_TOKEN` | `eyJ...` | 앱 시작 시 `AuthTokenProvider`에 넣는 초기 bearer token이다. 자동화/수동 QA에서 로그인 우회가 필요할 때 사용한다. | 선택 | `frontend/App.xaml.cs` |
| `PID_API_USER_IDENTIFIER` | `qa@example.com` | `PID_API_ACCESS_TOKEN`이 있을 때 세션 사용자 식별자를 보강한다. 미설정 시 `env-token`을 사용한다. | 선택 | `frontend/App.xaml.cs` |
| `PID_MOCK_SCENE` | `Fixtures/empty-result` | mock 분석 결과 scene을 수동 선택한다. 확장자 없는 파일명 또는 `Dashboard/name`, `Fixtures/name` 상대 경로를 사용할 수 있다. | 선택 | `frontend/Services/Analysis/MockAnalysisSceneLoader.cs` |

## API Base URL

`AnalysisApiService`, `AuthApiService`, `AdminUserApiService`, `DepartmentApiService` 등은 path를 `/api/v1/...` 형태로 넘긴다. `ApiClient.BuildUri()`는 `PID_API_BASE_URL`에 이미 `/api/v1`이 포함된 경우 중복을 줄이도록 처리한다.

| 환경 | FE 기준 | API base URL | 비고 |
|---|---|---|---|
| local | 확인됨 | `http://localhost:8000` | `PID_API_BASE_URL` 미설정 시 기본값. `backend/docker-compose.yml`의 `API_HOST_PORT` 기본값도 8000이다. |
| dev | 확인 필요 | 확인 필요 | 현재 repo README, backend `.env.example`, docker-compose에서 dev 도메인을 확인하지 못했다. |
| prod | 확인 필요 | 확인 필요 | 현재 repo README, backend `.env.example`, docker-compose에서 prod 도메인을 확인하지 못했다. |

base URL 입력 기준:

- `http://localhost:8000`처럼 host까지만 넣어도 `/api/v1/...` 요청이 정상 조합된다.
- `https://example.com/dev/api/v1`처럼 base URL이 이미 `/api/v1`로 끝나도 `ApiClient.BuildUri()`가 `/api/v1` 중복을 줄인다.
- repo에서 dev/prod 도메인은 확인되지 않았으므로, MR 전 인프라 담당자에게 공식 dev/prod base URL을 확인해야 한다.

## Git Bash 설정 예시

### Mock Mode

```bash
unset PID_USE_REAL_API
unset PID_API_BASE_URL
unset PID_MOCK_SCENE
dotnet run --project frontend/frontend.csproj
```

특정 mock scene을 열 때:

```bash
export PID_USE_REAL_API=false
export PID_MOCK_SCENE=Fixtures/empty-result
dotnet run --project frontend/frontend.csproj
```

### Real API Local

```bash
export PID_USE_REAL_API=true
export PID_API_BASE_URL=http://localhost:8000
dotnet run --project frontend/frontend.csproj
```

### Real API Dev

```bash
export PID_USE_REAL_API=true
export PID_API_BASE_URL=<확인 필요: dev API base URL>
dotnet run --project frontend/frontend.csproj
```

## PowerShell 설정 예시

### Mock Mode

```powershell
Remove-Item Env:PID_USE_REAL_API -ErrorAction SilentlyContinue
Remove-Item Env:PID_API_BASE_URL -ErrorAction SilentlyContinue
Remove-Item Env:PID_MOCK_SCENE -ErrorAction SilentlyContinue
dotnet run --project frontend/frontend.csproj
```

특정 mock scene을 열 때:

```powershell
$env:PID_USE_REAL_API = "false"
$env:PID_MOCK_SCENE = "Fixtures/empty-result"
dotnet run --project frontend/frontend.csproj
```

### Real API Local

```powershell
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "http://localhost:8000"
dotnet run --project frontend/frontend.csproj
```

### Real API Dev

```powershell
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "<확인 필요: dev API base URL>"
dotnet run --project frontend/frontend.csproj
```

## 실행 전 체크리스트

- backend 또는 대상 dev 서버가 실행 중인지 확인한다.
- dev 서버 URL을 브라우저나 curl로 접근할 수 있는지 확인한다.
- `PID_USE_REAL_API` 값이 원하는 모드와 맞는지 확인한다.
- `PID_API_BASE_URL` 값이 host 또는 공식 base path와 맞는지 확인한다.
- 환경변수를 변경했다면 WPF 앱을 완전히 종료한 뒤 다시 실행한다.
- mock으로 되돌릴 때는 `PID_USE_REAL_API`를 제거하거나 `false`로 설정한다.
- 기본 mock scene으로 되돌릴 때는 `PID_MOCK_SCENE`도 제거한다.
- real API 전환 후 Home 목록이 mock seed가 아니라 서버 도면 목록으로 바뀌는지 확인한다.
- mock 전환 후 Home 목록이 `Assets/MockScenes/Dashboard` 기반 seed로 보이는지 확인한다.

## 통합 검증 체크리스트

- 로그인
- 도면 목록 조회
- 내 도면 조회와 접근 가능한 도면 조회
- 업로드
- 분석 실행
- polling 상태 확인
- 결과 화면 진입
- 원본 JSON 확인
- 이미지 다운로드
- 에러 메시지 표시

## 자주 발생하는 문제

### Mock 데이터만 보이는 경우

- `PID_USE_REAL_API`가 비어 있거나 `false`일 가능성이 높다.
- `PID_USE_REAL_API=true`로 설정하고 앱을 재실행한다.

### API 호출이 localhost로 나가는 경우

- `PID_API_BASE_URL`이 설정되지 않으면 기본값 `http://localhost:8000`을 사용한다.
- dev 검증 시에는 공식 dev base URL을 명시하고 앱을 재실행한다.

### dev URL 뒤에 `/api/v1`이 중복되는 경우

- `ApiClient.BuildUri()`가 base path와 request path의 `/api/v1` 중복을 줄이도록 구현되어 있다.
- 그래도 404가 난다면 실제 요청 URL, proxy prefix, 공식 dev base URL을 함께 확인한다.

### CORS 또는 네트워크 오류처럼 보이는 경우

- WPF `HttpClient` 호출은 브라우저 CORS와 다르게 동작하므로 먼저 서버 접근성, DNS, VPN, 방화벽, base URL 오타를 확인한다.
- `PID_API_BASE_URL`이 http/https scheme까지 포함한 절대 URL인지 확인한다.

### 환경변수 변경 후 앱 재실행을 안 한 경우

- `App.xaml.cs`는 시작 시점에 환경변수를 읽는다.
- 실행 중인 앱에서는 mock/real API 모드나 base URL 변경이 반영되지 않는다.

## 확인 필요 사항

- dev API base URL
- prod API base URL
- dev 검증 계정 또는 seed 데이터
- 원본 JSON 확인과 이미지 다운로드를 포함한 real API 통합 검증 가능 시점
