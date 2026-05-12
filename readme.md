# P2U: P&ID AutoUI

<div align="center">

**P&ID 도면을 분석해 주요 설비, 배관, 태그, 연결 관계를 UI에서 검토하는 도면 분석 플랫폼**

<img src="./frontend/Assets/Images/p2u_logo.png" width="42%" alt="P2U logo" />

<br>

| 구분 | 내용 |
| :--: | :-- |
| 프로젝트명 | P2U / P&ID AutoUI |
| 목표 | P&ID 도면 업로드, AI 분석, 결과 검토, 접근 권한 관리까지 이어지는 도면 분석 업무 흐름 구현 |
| 진행 기간 | 2026.04 ~ 2026.05 |
| 유형 | SSAFY 자율 프로젝트 / 기업 연계 프로젝트 |
| 주요 대상 | 공정/배관/계장/도면 관리 담당자 |

</div>

---

## 목차

1. [프로젝트 소개](#프로젝트-소개)
2. [주요 기능](#주요-기능)
3. [기술 스택](#기술-스택)
4. [시스템 구조](#시스템-구조)
5. [실행 흐름](#실행-흐름)
6. [디렉터리 구조](#디렉터리-구조)
7. [Getting Started](#getting-started)
8. [환경 변수](#환경-변수)
9. [프로젝트 산출물](#프로젝트-산출물)
10. [팀원](#팀원)

## 프로젝트 소개

P2U는 P&ID 도면 파일을 업로드하면 백엔드 분석 파이프라인과 AI 추론을 통해 설비 심볼, 배관, 텍스트 태그, 연결 관계를 추출하고, WPF 클라이언트에서 결과를 시각적으로 검토할 수 있도록 만든 데스크톱 기반 도면 분석 서비스입니다.

프론트엔드는 C# WPF와 MVVM 구조로 구성되어 있으며, 백엔드는 FastAPI, Celery, PostgreSQL, Redis, RabbitMQ를 기반으로 도면 업로드와 비동기 분석 작업을 처리합니다. AI 파이프라인은 DXF/DWG/PDF 계열 도면을 입력으로 받아 렌더링, 심볼 검출, 분류, OCR/텍스트 매칭, 배관 추출, 연결 그래프 생성을 단계적으로 수행합니다.

## 주요 기능

### 사용자 인증 및 계정 관리

- 이메일 형식의 로그인 ID 기반 회원가입과 로그인
- 관리자 승인 전까지 가입 계정을 대기 상태로 관리
- 사용자 권한 구분: 관리자, 부서장/매니저, 일반 엔지니어
- 내 정보 조회, 비밀번호 변경, 회원 탈퇴 흐름 제공

### 부서 및 구성원 관리

- 부서 목록, 부서 트리, 부서 생성/수정/삭제
- 관리자용 가입 승인/거절
- 구성원 검색, 필터링, 부서/권한/상태 변경
- 부서장 지정 및 부서별 권한 정책 관리

### 도면 업로드 및 분석

- 도면 파일 선택 또는 드래그 앤 드롭 업로드
- 지원 흐름: PDF, DWG, DXF 기반 분석
- 업로드 파일 확장자와 용량 검증
- 분석 요청 후 진행률, 상태, 실패 메시지 표시
- 분석 완료 시 결과 화면으로 자동 이동

### 분석 결과 검토

- 추출된 설비, 배관, 텍스트, 연결 관계 요약
- 도면 canvas 기반 시각화
- zoom, pan 기반 결과 탐색
- 검토 이슈와 경고 메시지 표시
- 분석 결과 JSON 다운로드 및 저장 흐름

### 접근 권한 공유

- 도면 소유자/관리자 기준 접근 권한 관리
- 사용자에게 도면 접근 권한 요청 및 부여
- 요청 상태 관리: 대기, 승인, 거절, 회수
- 내가 요청한 권한과 내가 승인할 권한 목록 조회

### Mock/Real API 전환

- 기본 실행은 real API mode이며, 실제 백엔드 API와 연동
- `PID_USE_REAL_API=false` 설정 시 mock 분석 데이터로 UI 확인 가능
- `PID_API_BASE_URL` 미설정 시 FE 기본값은 `http://localhost:18000`
- `PID_MOCK_SCENE`으로 특정 mock scene 수동 선택 가능
- 로컬 UI 개발과 통합 API 검증을 분리하기 쉬운 구조

## 기술 스택

### Frontend

| Category | Stack |
| :--: | :-- |
| Language | C# |
| Framework | WPF, .NET Windows |
| Target | `net10.0-windows` |
| Architecture | MVVM, XAML Binding, Command Pattern |
| UI Assets | WPF ResourceDictionary, PNG 기반 P&ID 심볼 |

### Backend

| Category | Stack |
| :--: | :-- |
| Language | Python |
| Framework | FastAPI |
| Async Job | Celery |
| Database | PostgreSQL 16 |
| Broker / Cache | RabbitMQ 3, Redis 7 |
| ORM / Migration | SQLAlchemy 2, Alembic |
| Auth / Security | Argon2 password hashing, Bearer token 기반 인증 |
| Deployment | Docker, Docker Compose |

### AI / Inference

| Category | Stack |
| :--: | :-- |
| Runtime | Python 3.10+ 권장 |
| Detection | Ultralytics YOLO, SAHI |
| OCR / Vision | PaddleOCR, OpenCV |
| Geometry | PyMuPDF, ezdxf, scikit-image, scipy |
| Optional VLM | Qwen2.5-VL 기반 텍스트-심볼 매칭 보강 |
| Output | graph JSON, overlay image, backend result JSON |

### Collaboration

| Category | Tool |
| :--: | :-- |
| Version Control | Git / GitLab |
| Issue Tracking | Jira |
| Documentation | Notion, Markdown |

## 시스템 구조

```mermaid
flowchart LR
    User["WPF Client\nP&ID AutoUI"] --> API["FastAPI\n/api/v1"]
    API --> DB["PostgreSQL\nusers, departments, drawings, grants"]
    API --> Redis["Redis\nsession/cache/result backend"]
    API --> MQ["RabbitMQ\nCelery broker"]
    MQ --> Worker["Celery Worker\nanalysis task"]
    Worker --> AI["AI Pipeline\nrender/detect/classify/OCR/graph"]
    Worker --> Files["File Storage\nuploads/results"]
    Worker --> DB
    API --> Files
```

### 분석 파이프라인

```mermaid
flowchart TD
    A["도면 업로드"] --> B["분석 작업 큐 적재"]
    B --> C["DWG/DXF/PDF 입력 준비"]
    C --> D["도면 렌더링"]
    D --> E["심볼 검출"]
    E --> F["심볼 분류"]
    F --> G["텍스트 추출 및 매칭"]
    G --> H["배관 추출"]
    H --> I["설비-배관 연결 추론"]
    I --> J["graph/result JSON 저장"]
    J --> K["WPF 결과 검토 화면"]
```

## 실행 흐름

1. 사용자가 WPF 앱에서 로그인합니다.
2. 홈 화면에서 기존 도면을 조회하거나 새 도면을 업로드합니다.
3. 클라이언트가 `/api/v1/drawings/upload`로 파일을 업로드합니다.
4. 클라이언트가 `/api/v1/drawings/{drawing_id}/run`으로 분석을 요청합니다.
5. FastAPI가 Celery 작업을 큐에 넣고, worker가 AI 파이프라인을 실행합니다.
6. 클라이언트가 `/api/v1/drawings/{drawing_id}/status`를 polling합니다.
7. 완료 후 `/api/v1/drawings/{drawing_id}/result`로 결과를 조회합니다.
8. WPF 도면 canvas와 결과 패널에서 분석 결과를 검토합니다.

## 디렉터리 구조

### Frontend

```text
frontend/
├── Assets/                  # 로고, 도면 심볼 이미지, mock 분석 scene
├── Components/              # 공통 WPF UserControl
├── Controls/                # 도면 렌더링 전용 컨트롤
├── Core/                    # ObservableObject, RelayCommand 등 MVVM 기반
├── Models/                  # 도면, 분석 결과, 사용자, 저장 결과 모델
├── Resources/               # 색상, 브러시 리소스
├── Services/                # API, 분석, 저장, 탐색, 파일 선택 서비스
├── State/                   # AppSession과 workflow 상태
├── Styles/                  # 버튼, 카드, 입력, 타이포그래피 스타일
├── ViewModels/              # Auth, Workflow, Diagram, Admin, Profile ViewModel
├── Views/                   # XAML 화면
├── App.xaml
├── App.xaml.cs
├── MainWindow.xaml
└── frontend.csproj
```

### Backend

```text
backend/
├── docker-compose.yml
├── .env.example
├── models/                  # AI weight mount 대상
└── api/
    ├── alembic/             # DB migration
    ├── dependencies/        # 인증/권한 dependency
    ├── inference_kits/      # 추론 kit
    ├── ml/                  # inference dispatcher/runtime
    ├── models/              # SQLAlchemy model
    ├── routers/             # FastAPI router
    ├── schemas/             # Pydantic schema
    ├── services/            # 도메인 서비스
    ├── tasks/               # Celery task
    ├── utils/               # 응답/예외/보안 유틸
    ├── main.py
    ├── requirements-web.txt
    └── requirements-worker.txt
```

### AI

```text
AI/
└── exec_v1/
    ├── run.py               # DXF 분석 entry point
    ├── config.py            # 환경 변수 및 모델 경로 로딩
    ├── stages/              # m01_render ~ m07_export 단계
    ├── tools/               # graph 변환 도구
    ├── _pkg/                # bundled detection/classification/text/pipe libs
    ├── requirements.txt
    ├── README.md
    └── INSTALL.md
```

## Getting Started

### Prerequisites

- Windows 개발 환경
- .NET SDK 10.x 이상
- Docker / Docker Compose
- Python 3.10+ 또는 3.11 권장
- WSL2 또는 Linux 기반 worker 실행 환경 권장

### Quick Start (Windows, 통합 실행)

repo root 에서 PowerShell 한 줄로 backend stack 과 WPF frontend 를 함께 기동/정리할 수 있습니다.

| 명령 | 동작 |
| :-- | :-- |
| `.\start-all.ps1` | backend(docker) + frontend(dotnet) 같이 기동 |
| `.\start-backend.ps1` | backend stack 만 기동 |
| `.\stop-all.ps1` | 둘 다 정리 (frontend 자식 프로세스 포함) |
| `.\stop-backend.ps1` | backend 만 정리 (볼륨 유지) |

`backend/.env` 가 없으면 자동으로 `backend/.env.example` 을 복사합니다. backend health 가 응답하면 frontend 를 띄우고, 30초 안에 응답이 없으면 경고만 출력하고 frontend 는 그대로 진행합니다.

처음 실행 시 PowerShell 보안 정책에 막히면 한 번만 실행:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

### Frontend 실행

루트 디렉터리에서 실행합니다.

```powershell
dotnet run --project frontend/frontend.csproj
```

프론트엔드 디렉터리에서 실행할 수도 있습니다.

```powershell
cd frontend
dotnet run
```

### Frontend 빌드

```powershell
dotnet build frontend/frontend.csproj
```

솔루션 기준 빌드:

```powershell
dotnet build S14P31S306.sln
```

### Backend 실행

```bash
cd backend
cp .env.example .env
docker compose up --build
```

주요 서비스 기본 포트:

| Service | URL / Port |
| :-- | :-- |
| FastAPI | `http://localhost:18000` |
| Swagger | `http://localhost:18000/docs` |
| Flower | `http://localhost:15555` |
| RabbitMQ Management | `http://localhost:15672` |
| PostgreSQL | `localhost:5433` |
| Redis | `localhost:6379` |

### AI 파이프라인 단독 실행

```bash
cd AI/exec_v1
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py --dxf path/to/sample.dxf
```

Windows PowerShell에서는 가상환경 활성화 명령이 다릅니다.

```powershell
cd AI\exec_v1
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py --dxf path\to\sample.dxf
```

## 환경 변수

### Frontend

| 변수명 | 예시 | 설명 |
| :-- | :-- | :-- |
| `PID_USE_REAL_API` | `true` | `false`일 때만 mock mode. 미설정 또는 `true`는 real API mode |
| `PID_API_BASE_URL` | `http://localhost:18000` | real API mode에서 사용할 FastAPI base URL. 미설정 시 FE 코드 기본값도 `http://localhost:18000` |
| `PID_API_ACCESS_TOKEN` | `확정 토큰 값 입력 금지` | QA용 초기 bearer token 주입. README에는 실제 토큰을 기록하지 않음 |
| `PID_API_USER_IDENTIFIER` | `demo-user` | 초기 token 사용 시 표시용 사용자 식별자 |
| `PID_MOCK_SCENE` | `Fixtures/empty-result` | 사용할 mock scene 지정 |

Mock mode PowerShell 예시:

```powershell
$env:PID_USE_REAL_API = "false"
Remove-Item Env:PID_API_BASE_URL -ErrorAction SilentlyContinue
dotnet run --project frontend/frontend.csproj
```

Real API mode PowerShell 예시:

```powershell
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "http://localhost:18000"
dotnet run --project frontend/frontend.csproj
```

발표 서버를 사용할 때는 실제 주소를 문서에 남기지 말고, 발표 PC의 PowerShell 세션에서만 placeholder 위치에 값을 넣습니다.

```powershell
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "https://<presentation-api-host>"
dotnet run --project frontend/frontend.csproj
```

환경 변수를 바꾼 뒤에는 이미 실행 중인 WPF 앱을 종료하고 다시 실행해야 새 값이 적용됩니다.

### 발표 전 Frontend 체크리스트

- mock demo: `PID_USE_REAL_API=false`인지 확인하고, `PID_API_BASE_URL`은 비우거나 기본값 그대로 둡니다.
- real API demo: `PID_USE_REAL_API=true`인지 확인하고, `PID_API_BASE_URL`이 `http://localhost:18000` 또는 발표 서버 URL인지 확인합니다.
- backend demo: Docker Desktop 실행 여부와 `docker compose -f backend/docker-compose.yml ps` 상태를 확인합니다.
- local backend: Swagger `http://localhost:18000/docs` 또는 health `http://localhost:18000/api/v1/health` 응답을 확인합니다.
- 통합 실행: `.\start-all.ps1`은 frontend를 real API mode로 띄우며, 기본 API host port는 `18000`입니다.
- 실제 토큰, 계정, 비밀번호, 서버 확정 주소는 README에 기록하지 않고 발표 환경 변수 또는 보안 채널로만 전달합니다.

### Backend

`backend/.env.example`을 복사해 `backend/.env`를 만든 뒤 값을 채웁니다.

```env
POSTGRES_USER=app
POSTGRES_PASSWORD=change_me
POSTGRES_DB=pid

REDIS_PASSWORD=change_me

RABBITMQ_USER=admin
RABBITMQ_PASSWORD=change_me
```

### AI / Worker

| 변수명 | 설명 |
| :-- | :-- |
| `PP_WEIGHTS` | v21 엔진 기본 weight 경로 (default `/opt/ai/models/v21_best.pt`) |
| `AI_PIPELINE_DIR` | `AI/pipeline` mount 경로 (pid 엔진 entry) |
| `AI_MODELS_DIR` | YOLO `.pt` 디렉터리 (default `/opt/ai/models`) |
| `AI_DETECT_WEIGHTS` | 심볼 검출 모델 path |
| `AI_CLS_WEIGHTS` | 심볼 분류 모델 path |
| `AI_ESS_WEIGHTS` | essential 분류 모델 path |
| `AI_GPU_DEVICE` | 사용할 CUDA device index (없으면 cpu) |
| `AI_OUTPUT_DIR` | AI 실행 산출물 저장 경로 |

## 주요 API

| Domain | Method / Path | 설명 |
| :-- | :-- | :-- |
| Health | `GET /api/v1/health` | 서버 헬스체크 |
| Health | `GET /api/v1/health/ready` | 모델/변환기 준비 상태 확인 |
| Auth | `POST /api/v1/auth/signup` | 회원가입 요청 |
| Auth | `POST /api/v1/auth/login` | 로그인 |
| User | `GET /api/v1/users/me` | 내 정보 조회 |
| Department | `GET /api/v1/departments` | 부서 목록 조회 |
| Admin | `GET /api/v1/admin/users/pending` | 가입 대기 사용자 조회 |
| Drawing | `POST /api/v1/drawings/upload` | 도면 업로드 |
| Drawing | `POST /api/v1/drawings/{drawing_id}/run` | 분석 실행 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/status` | 분석 진행 상태 조회 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result` | 분석 결과 조회 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result/download` | 분석 결과 JSON 다운로드 |
| Grant | `GET /api/v1/grants/incoming` | 승인할 권한 요청 목록 |
| Grant | `PATCH /api/v1/grants/{grant_id}/approve` | 권한 요청 승인 |

## 프로젝트 산출물

- [Frontend 코드 구조 분석](./docs/frontend-code-map.md)
- [Frontend 개발 환경 문서](./frontend/README.md)
- [AI exec_v1 README](./AI/exec_v1/README.md)
- [AI exec_v1 설치 문서](./AI/exec_v1/INSTALL.md)
- Swagger UI: 백엔드 실행 후 `http://localhost:18000/docs`

## 팀원

<div align="center">

<table width="100%">
  <tr>
    <td width="33%" align="center">
      <img src="./readme-assets/team_photo/myungjin.jpg" width="150px" height="190px" style="object-fit: cover;" alt="김명진" />
      <br>
      <b>김명진</b>
    </td>
    <td width="33%" align="center">
      <img src="./readme-assets/team_photo/haeun.png" width="150px" height="190px" style="object-fit: cover;" alt="김하은" />
      <br>
      <b>김하은</b>
    </td>
    <td width="33%" align="center">
      <img src="./readme-assets/team_photo/hyeryeong.jpg" width="150px" height="190px" style="object-fit: cover;" alt="김혜령" />
      <br>
      <b>김혜령</b>
    </td>
  </tr>
  <tr>
    <td width="33%" align="center">
      <img src="./readme-assets/team_photo/yunhwan.jpg" width="150px" height="190px" style="object-fit: cover;" alt="박윤환" />
      <br>
      <b>박윤환</b>
    </td>
    <td width="33%" align="center">
      <img src="./readme-assets/team_photo/eonseo.jpg" width="150px" height="190px" style="object-fit: cover;" alt="오언서" />
      <br>
      <b>오언서</b>
    </td>
    <td width="33%" align="center">
      <img src="./readme-assets/team_photo/kyoungsoo.jpg" width="150px" height="190px" style="object-fit: cover;" alt="임경수" />
      <br>
      <b>임경수</b>
    </td>
  </tr>
</table>

</div>

---

© 2026 P2U. All rights reserved.
