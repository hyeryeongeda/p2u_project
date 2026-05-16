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
    User["WPF Client\nP&ID AutoUI"] --> API["FastAPI\n/api/v1\n(Dockerfile.web)"]
    API --> DB["PostgreSQL\nusers, departments, drawings,\ngrants, drawings.result(JSONB)"]
    API --> Redis["Redis\nsession + progress\n(분석 결과 본체는 저장 X)"]
    API --> MQ["RabbitMQ\nCelery broker"]
    MQ --> Worker["Celery Worker\nanalysis + overlay task\n(Dockerfile.worker, ML 풀스택)"]
    Worker --> AI["AI Pipeline\nrender/detect/classify/OCR/graph"]
    Worker --> Files["File Storage\nbackups/drawings, backups/results"]
    Worker -->|"진행률 (0~100, 1h TTL)"| Redis
    Worker -->|"최종 결과 (JSONB, 영구)"| DB
    API --> Files
    Flower["Flower\nCelery 모니터 UI"] --> MQ
    Flower --> Redis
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
├── docker-compose.yml              # 6 컨테이너 (api/flower/worker/db/redis/rabbitmq)
├── docker-compose.override.yml     # 로컬 dev 오버라이드 (선택)
├── docker-compose.gpu.yml          # GPU 노드용 오버라이드 (CUDA wheel + nvidia runtime)
├── .env.example
└── api/
    ├── Dockerfile.web              # FastAPI / Flower 용 — ML 의존성 없음 (가벼움)
    ├── Dockerfile.worker           # Celery worker 용 — torch + paddle + LibreDWG 풀스택
    ├── alembic/                    # DB migration
    ├── alembic.ini
    ├── dependencies/               # 인증/권한 dependency
    ├── inference_kits/             # pp(=pid_extract) 등 번들된 추론 kit
    ├── ml/                         # inference dispatcher / engine selection
    ├── models/                     # SQLAlchemy model (drawings, users, …)
    ├── routers/                    # FastAPI router
    ├── schemas/                    # Pydantic schema
    ├── services/                   # 도메인 서비스
    ├── tasks/                      # Celery task (inference, overlay, health, example)
    ├── scripts/                    # worker_entrypoint.sh, setup_ai_venv.sh
    ├── utils/                      # 응답/예외/보안/진행률 유틸
    ├── main.py
    ├── celery_app.py
    ├── config.py
    ├── database.py
    ├── requirements-web.txt
    └── requirements-worker.txt
```

> AI weight (`.pt`) 는 `backend/` 가 아니라 **저장소 루트의 `AI/models/`** 에 있고, worker 컨테이너에 `../AI:/opt/ai` 로 마운트된다 (api 컨테이너에는 `../AI/models:/opt/ai/models:ro` read-only).

### AI

```text
AI/
├── README.md
├── INSTALL.md
├── .env.example
├── requirements.txt
├── pipeline/                # 엔진별 self-contained 파이프라인
│   ├── precision/           # exec_v3, 운영 default (DXF/DWG)
│   │   ├── run.py           # 단일 entry point (--dxf … --name …)
│   │   ├── config.py        # 환경 변수 + hyperparameter
│   │   ├── stages/          # a_render → g_export
│   │   └── lib/             # 자체 라이브러리 (render/pipe/text/classify)
│   ├── baseline/            # v22 (DXF/DWG)
│   ├── robust/              # v23 (DXF/DWG)
│   ├── strict/              # yh (DXF/DWG)
│   └── omni/                # 다형식 in-process (README만)
├── models/                  # YOLO .pt (gitignore)
└── tools/                   # graph_to_backend.py 등
```

## Getting Started

### Prerequisites

- Windows 개발 환경
- .NET SDK 10.x 이상
- Docker / Docker Compose
- Python 3.10+ 또는 3.11 권장
- WSL2 또는 Linux 기반 worker 실행 환경 권장

### Quick Start (Windows, 통합 실행)

repo root 에서 `run.bat` 를 더블클릭하거나 인자로 실행하면 `docker_exec/` 안의 8 개 ps1 중 하나가 돌아갑니다. (PowerShell 실행 정책 자동 우회)

| 명령 | 동작 |
| :-- | :-- |
| `run.bat start-all` | backend(Windows Docker) + frontend WPF 통합 기동 (모델 자동 다운/풀기 + GPU 검출) |
| `run.bat start-backend` | backend 만 기동 |
| `run.bat stop-all` | 둘 다 정리 (frontend 자식 프로세스 포함) |
| `run.bat stop-backend` | backend 만 정리 (볼륨 유지) |
| `run.bat start-all-wsl` | backend(WSL Docker) + frontend WPF — 코드 자동 rsync |
| `run.bat stop-all-wsl` | WSL backend + frontend 정리 |
| `run.bat start-backend-wsl` | WSL backend 만 기동 |
| `run.bat stop-backend-wsl` | WSL backend 만 정리 |

번호 매핑은 `run.bat` 더블클릭 메뉴 또는 `docker_exec/README.md` 참조. `backend/.env` 가 없으면 `backend/.env.example` 을 자동 복사합니다. backend health 60초 폴링 후 응답이 없어도 frontend 는 그대로 진행합니다.

PowerShell 에서 직접 실행하고 싶을 때만 한 번 정책 완화:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
cd docker_exec
.\start-all.ps1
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

### Backend GPU 노드에서 기동

GPU 가 있는 워커 노드에서는 `docker-compose.gpu.yml` 을 함께 얹어 CUDA wheel + NVIDIA runtime 으로 worker 를 띄웁니다.

```bash
cd backend
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build -d
```

CPU dev 머신에서는 base compose 만으로 자동 fallback (느리지만 정상 동작).

> **첫 부팅**: worker 컨테이너가 `setup_ai_venv.sh` 로 `/opt/ai/.venv` 를 idempotent 하게 생성합니다. 첫 boot 은 수 분 걸리고, 이후엔 requirements 해시 비교로 skip 되어 빠르게 기동.

### AI 파이프라인 단독 실행

backend 스택을 거치지 않고 DXF 한 장을 직접 돌려보고 싶을 때:

```bash
cd AI
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python pipeline/precision/run.py --dxf path/to/sample.dxf --name sample
```

Windows PowerShell:

```powershell
cd AI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python pipeline\precision\run.py --dxf path\to\sample.dxf --name sample
```

산출물은 `AI/pipeline/precision/runs/sample/07_final/graph.json`. 자세한 옵션은 [AI/README.md](./AI/README.md) 참고.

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
- 통합 실행: `run.bat start-all` (또는 `docker_exec/start-all.ps1`) 은 frontend를 real API mode로 띄우며, 기본 API host port는 `18000`입니다.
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

추론은 worker 컨테이너 내부에서 직접 실행합니다 (외부 GPU 서비스 의존 없음). 모든 weight 는 host `AI/models/` 에 통합되어 worker 에 마운트됩니다.

**엔진 / 모델 경로**

| 변수명 | 설명 |
| :-- | :-- |
| `AI_PIPELINE_DIR` | `AI/pipeline` mount 경로 (default `/opt/ai/pipeline`) |
| `AI_MODELS_DIR` | YOLO `.pt` 디렉터리 (default `/opt/ai/models`) |
| `EXEC_V3_MODELS_DIR` | precision 엔진 모델 루트 (default `/opt/ai/models`) |
| `EXEC_V3_DETECT_WEIGHTS` | precision 심볼 검출 (default `symbol_detect_v9.pt`) |
| `EXEC_V3_VALVE_BIN_WEIGHTS` | precision valve binary 분류 (default `cls_v3_valve_binary.pt`) |
| `EXEC_V3_FINE_WEIGHTS` | precision fine 분류 (default `cls_v5_fine.pt`) |
| `AI_GPU_DEVICE` | CUDA device index (빈 문자열 = CPU) |
| `AI_TORCH_INDEX` | torch wheel index. GPU 빌드 시 `https://download.pytorch.org/whl/cu121` 등으로 override |

**Worker 동시성 / 리소스**

| 변수명 | 설명 |
| :-- | :-- |
| `WORKER_CONCURRENCY` | Celery worker concurrency (default `auto`) |
| `WORKER_GPU_MEM_PER_PROCESS_MB` | GPU 환경에서 프로세스당 메모리 예약 (default 6000) |
| `WORKER_MAX_CONCURRENCY` | 상한 (default 8) |
| `WORKER_PREFETCH_MULTIPLIER` | Celery prefetch (default 1 — 긴 task 공정 분배) |

**DWG → DXF 변환 (LibreDWG, worker 컨테이너에 빌드되어 있음)**

| 변수명 | 설명 |
| :-- | :-- |
| `LIBREDWG_BIN` | `dwg2dxf` 실행 경로 (default `dwg2dxf`) |
| `LIBREDWG_TIMEOUT_SECONDS` | 변환 타임아웃 (default 60) |
| `LIBREDWG_OUTPUT_VERSION` | r12/r14/r2000/r2004/r2007/r2010/r2013 또는 비워두면 입력 버전 유지 |

**Dummy 추론 (실제 ML 붙기 전 진행률 시뮬)**

| 변수명 | 설명 |
| :-- | :-- |
| `USE_DUMMY_INFERENCE` | `true` 시 worker 가 14초 동안 진행률만 시뮬, stub 결과 저장 |
| `DUMMY_INFERENCE_SLEEP` | dummy 모드 step 당 sleep (default 0.2초) |

## 주요 API

전체 명세는 backend 기동 후 [Swagger UI](http://localhost:18000/docs) 에서 확인. 아래는 자주 쓰는 엔드포인트만.

| Domain | Method / Path | 설명 |
| :-- | :-- | :-- |
| Health | `GET /api/v1/health` | 서버 헬스체크 |
| Health | `GET /api/v1/health/ready` | 모델/변환기 준비 상태 확인 |
| Auth | `POST /api/v1/auth/signup` | 회원가입 요청 |
| Auth | `POST /api/v1/auth/login` | 로그인 |
| User | `GET /api/v1/users/me` | 내 정보 조회 |
| Department | `GET /api/v1/departments` | 부서 목록 조회 |
| Admin | `GET /api/v1/admin/users/pending` | 가입 대기 사용자 조회 |
| Drawing | `GET /api/v1/drawings/engines` | 추론 엔진 목록 / input_format 호환 매트릭스 |
| Drawing | `POST /api/v1/drawings/upload` | 도면 업로드 |
| Drawing | `POST /api/v1/drawings/{drawing_id}/run` | 분석 실행 (큐 적재) |
| Drawing | `GET /api/v1/drawings/{drawing_id}/status` | 진행 상태 + 진행률 조회 (polling) |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result` | 분석 결과 조회 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result/meta` | 결과 메타만 조회 (페이로드 절약) |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result/download` | 결과 JSON 파일 다운로드 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/file` | 원본 파일 다운로드 |
| Drawing | `DELETE /api/v1/drawings/{drawing_id}` | 도면 hard delete |
| Drawing | `PATCH /api/v1/drawings/{drawing_id}` | 도면 이름 수정 |
| Grant | `GET /api/v1/grants/incoming` | 승인할 권한 요청 목록 |
| Grant | `PATCH /api/v1/grants/{grant_id}/approve` | 권한 요청 승인 |

## 프로젝트 산출물

- [Onboarding 문서](./docs/onboarding.md)
- [Frontend 개발 환경 문서](./frontend/README.md)
- [AI 파이프라인 README](./AI/README.md)
- [AI 파이프라인 설치 문서](./AI/INSTALL.md)
- Swagger UI: backend 실행 후 `http://localhost:18000/docs`
- RabbitMQ Management: `http://localhost:15672`
- Flower (Celery 모니터): `http://localhost:15555`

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
