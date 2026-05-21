# Frontend 실행 가이드

이 WPF 프론트엔드는 기본 실행 모드가 real API mode입니다. mock mode는 명시적으로 `PID_USE_REAL_API=false`를 설정했을 때만 사용합니다.

## 실행 모드

환경 변수는 WPF 앱 시작 시 한 번 읽습니다. 값을 바꾼 뒤에는 실행 중인 WPF 앱을 종료하고 다시 실행해야 합니다.

### Real API mode

- `PID_USE_REAL_API` 미설정 또는 `true`, `1`, `yes` 등 어떤 값이든 `false`가 아니면 real API mode로 실행됩니다.
- `PID_API_BASE_URL` 미설정 시 기본값은 `http://localhost:18000`입니다.
- 분석 업로드, run, status polling, result 조회, raw JSON 다운로드는 `AnalysisApiService`가 `/api/v1/drawings/...` 엔드포인트로 호출합니다.
- 인증이 필요한 API는 로그인 흐름을 사용하거나 `PID_API_ACCESS_TOKEN`을 설정해야 합니다. 토큰 값은 로그에 남기지 않고 존재 여부만 기록합니다.

PowerShell 예시:

```powershell
$env:PID_USE_REAL_API="true"
$env:PID_API_BASE_URL="http://localhost:18000"
dotnet run --project frontend/frontend.csproj
```

발표 서버를 사용할 때는 실제 주소를 문서에 남기지 말고, 발표 PC의 PowerShell 세션에서만 placeholder 위치에 값을 넣습니다.

```powershell
$env:PID_USE_REAL_API="true"
$env:PID_API_BASE_URL="https://<presentation-api-host>"
dotnet run --project frontend/frontend.csproj
```

`PID_USE_REAL_API`를 아예 설정하지 않아도 real API mode입니다.

```powershell
Remove-Item Env:PID_USE_REAL_API -ErrorAction SilentlyContinue
Remove-Item Env:PID_API_BASE_URL -ErrorAction SilentlyContinue
dotnet run --project frontend/frontend.csproj
```

### Mock mode

- mock fixture와 mock mode 자체는 유지합니다.
- mock mode는 `PID_USE_REAL_API=false`일 때만 사용합니다.
- 특정 mock scene은 기존처럼 `PID_MOCK_SCENE`으로 지정할 수 있습니다.

PowerShell 예시:

```powershell
$env:PID_USE_REAL_API="false"
dotnet run --project frontend/frontend.csproj
```

특정 mock scene 예시:

```powershell
$env:PID_USE_REAL_API="false"
$env:PID_MOCK_SCENE="Fixtures/empty-result"
dotnet run --project frontend/frontend.csproj
```

## 환경 변수

| 변수 | 기본값 | 설명 |
|---|---|---|
| `PID_USE_REAL_API` | real API mode | `false`일 때만 mock mode. 미설정 또는 `true`는 real API mode |
| `PID_API_BASE_URL` | `http://localhost:18000` | real API base URL |
| `PID_API_ACCESS_TOKEN` | 없음 | 앱 시작 시 주입할 bearer token. 로그에는 존재 여부만 기록 |
| `PID_API_USER_IDENTIFIER` | `env-token` | `PID_API_ACCESS_TOKEN` 사용 시 세션 사용자 식별자 보강 |
| `PID_MOCK_SCENE` | 기본 mock scene | mock mode에서 사용할 scene fixture |

## 발표 환경 체크리스트

- mock demo: `PID_USE_REAL_API=false`인지 확인하고, `PID_API_BASE_URL`은 비우거나 기본값 그대로 둡니다.
- real API demo: `PID_USE_REAL_API=true`인지 확인하고, `PID_API_BASE_URL`이 `http://localhost:18000` 또는 발표 서버 URL인지 확인합니다.
- local backend: `run.bat start` 또는 `.\exec\start.ps1` (내부적으로 WSL 안 `docker compose up -d` 호출) 로 Docker backend stack 을 띄웁니다.
- Docker 상태: `docker compose -f backend/docker-compose.yml ps`에서 `api`, `worker`, `db`, `redis`, `rabbitmq` 상태를 확인합니다.
- API 확인: Swagger `http://localhost:18000/docs` 또는 health `http://localhost:18000/api/v1/health` 응답을 확인합니다.
- 통합 실행: `run.bat start` 는 backend 만 띄우고, frontend WPF 는 Visual Studio / `dotnet run` 으로 별도 실행합니다. 기본 API host port 는 `18000`.
- 보안: 실제 서버 주소, 토큰, 계정, 비밀번호는 README에 기록하지 않고 발표 환경 변수 또는 보안 채널로만 전달합니다.

## 진단 로그

render diagnostics log 위치:

```text
%TEMP%\PIDAutoUI\render-diagnostics.log
```

추가된 주요 로그:

- `ApiModeTrace`: 환경 변수 raw 값, resolved mode, base URL, token 존재 여부, 주입 서비스 타입
- `DrawingIdTrace`: upload 응답, run/status/result/result-download 요청의 `drawing_id`, local id 여부, UUID 여부
- `RawResultSummary`, `RawNodeSample`, `RawEdgeSample`: BE raw payload 구조와 좌표 의심 형식
- `SceneNodeSample`, `SceneEdgeSample`, `BoundsSummary`, `ViewportSummary`: FE 변환 scene과 renderer viewport 요약

## BE/AI 팀 확인 필요

- `backend/.env`의 `USE_DUMMY_INFERENCE=True`이면 FE가 real API mode여도 고정 dummy result가 반환될 수 있습니다.
- 실제 도면별 분석 검증 시 `USE_DUMMY_INFERENCE=False`가 필요합니다. FE 작업에서는 `backend/.env`를 직접 수정하지 않습니다.
- `/api/v1/drawings/{drawing_id}/result`가 `drawing_id`별 실제 결과를 반환하는지 확인이 필요합니다.
- `/result`와 `/result/download`의 payload 차이를 확인해야 합니다.
- `bbox_px` format이 `xyxy`인지 `xywh`인지 확인해야 합니다.
- `polyline_px` 좌표계가 `bbox_px`와 같은지 확인해야 합니다.
- `image_size_px`와 scene `width`/`height`의 기준을 확인해야 합니다.

## 주의 사항

- 이번 FE 진단 로그는 좌표 계약 확인을 위한 비교 정보만 남깁니다.
- bbox/polyline 좌표 변환 로직은 별도 합의 전까지 유지합니다.
- real API 실패 시 자동 mock fallback은 없습니다.
