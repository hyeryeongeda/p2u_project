# exec — 포팅 / 배포 매뉴얼

본 문서는 GitLab 에서 소스를 클론한 직후부터 시연까지 따라가면 되는 단일 매뉴얼입니다.
부팅·종료 스크립트(`start.ps1`, `stop.ps1`)와 그에 필요한 사전 셋업·DB·시연 시나리오를 포함합니다.

---

## 📂 폴더 구성

```
exec/
├── README.md       ★ 본 문서 (포팅 매뉴얼 본체)
├── start.ps1       AI/, backend/ → WSL ~/ 동기화 + GPU/CPU 자동 분기 + compose up -d
└── stop.ps1        docker compose down -v --remove-orphans (볼륨까지 완전 정리)
```

---

## 0. 빠른 시작 (한 번 셋업한 뒤)

```powershell
cd C:\Users\SSAFY\Downloads\git306\origin\S14P31S306
.\exec\start.ps1     # 부팅 (CPU/GPU 자동 분기)
.\exec\stop.ps1      # 종료 + 데이터 초기화
```

frontend WPF 는 위 두 스크립트에 포함되지 않습니다.
Visual Studio 또는 `dotnet run --project frontend` 로 별도 실행.

---

# 1. GitLab 소스 클론 이후 빌드 및 배포

## 1-1) 사용 스택 / 버전 (JVM·WAS 부재)

본 프로젝트는 **Java 스택을 쓰지 않음** — JVM/WAS 항목 모두 N/A.
백엔드는 Python + FastAPI + Celery, 프론트엔드는 .NET WPF.

### 백엔드

| **구분** | **제품** | **버전** | **비고** |
| --- | --- | --- | --- |
| 언어 / 런타임 | Python | **3.11** (`python:3.11-slim-bookworm`) | 컨테이너 베이스 이미지 |
| 웹 프레임워크 | FastAPI | ≥ 0.110 | OpenAPI 자동 노출 (`/docs`) |
| WSGI/ASGI 서버 | uvicorn | ≥ 0.29 | `[standard]` extras (uvloop, httptools) |
| ORM / 마이그레이션 | SQLAlchemy 2 / **Alembic** ≥ 1.13 | sync psycopg3 | 부팅 시 `alembic upgrade head` 자동 |
| Task queue | Celery 5 + RabbitMQ 3 | RabbitMQ broker, Redis result-backend | |
| DB | **PostgreSQL 16** (`postgres:16`) | named volume | |
| Cache / Session | **Redis 7** (`redis:7-alpine`) | password 필수 | |
| Broker | **RabbitMQ 3** (`rabbitmq:3-management`) | 관리 UI 포함 | |
| Container | Docker Compose v2 | profiles 없이 override 파일 분리 | |
| ML | PyTorch + YOLO (Ultralytics) | weight 는 `AI/models/*.pt` | |

### 프론트엔드

| **구분** | **제품** | **버전** |
| --- | --- | --- |
| 프레임워크 | **.NET 10 WPF (`net10.0-windows`)** | `frontend.csproj` |
| 언어 | C# 12 | Nullable + ImplicitUsings 활성 |
| 빌드 SDK | dotnet SDK 10.x | Windows 전용 (`UseWPF=true`) |
| 직렬화 | `System.Text.Json` | `JsonNumberHandling.AllowReadingFromString \| AllowNamedFloatingPointLiterals` |

### IDE / 권장 개발 환경

| **항목** | **권장** |
| --- | --- |
| OS | Windows 11 + WSL2 (Ubuntu 22.04) |
| Backend IDE | VS Code (+ Python, Pylance) 또는 PyCharm 2024.x |
| Frontend IDE | Visual Studio 2022 17.10+ (또는 Rider 2024.x) — .NET 10 SDK 설치 필수 |
| Docker | Docker Desktop 4.30+ (Settings → Resources → WSL Integration ON) |
| GPU (선택) | NVIDIA Driver R555+ / WSL2 nvidia-container-toolkit |

## 1-2) 빌드·기동 시 사용되는 환경 변수

전체 키 목록은 `backend/.env.example` 가 권위. 아래는 카테고리별 요약.

### App / Compose

| **키** | **기본값** | **설명** |
| --- | --- | --- |
| `APP_NAME` | `P&ID Detection API` | OpenAPI 제목 |
| `APP_VERSION` | `1.0.0` | |
| `DEBUG` | `false` | true 면 상세 traceback |
| `API_HOST_PORT` | `18000` | API 외부 포트 |
| `FLOWER_HOST_PORT` | `15555` | Celery Flower UI |
| `CORS_ORIGINS` | `["*"]` | JSON 배열 |

### DB / Cache / Broker (필수)

| **키** | **기본값** | **설명** |
| --- | --- | --- |
| `POSTGRES_USER` | `change_me` | docker-compose 가 자동으로 `DATABASE_URL` 조립 |
| `POSTGRES_PASSWORD` | `change_me` | |
| `POSTGRES_DB` | `change_me` | |
| `REDIS_PASSWORD` | `change_me` | |
| `SESSION_TTL_SECONDS` | `86400` | sliding idle TTL |
| `SESSION_ABSOLUTE_TTL_SECONDS` | `43200` | absolute cap |
| `RABBITMQ_USER` | `change_me` | |
| `RABBITMQ_PASSWORD` | `change_me` | |

### 파일 업로드 / 결과

| **키** | **기본값** | **설명** |
| --- | --- | --- |
| `UPLOAD_DIR` | `./backups/drawings` | 원본 도면 저장 |
| `RESULT_DIR` | `./backups/results` | 분석 결과 JSON |
| `MAX_UPLOAD_SIZE_MB` | `50` | |
| `ALLOWED_DRAWING_EXTS` | `[".pdf",".png",".jpg",".jpeg",".tif",".tiff",".dxf",".dwg"]` | |

### ML / 추론

| **키** | **기본값** | **설명** |
| --- | --- | --- |
| `ML_DEVICE` | `cuda:0` | GPU 없으면 `cpu` |
| `ML_CONFIDENCE_THRESHOLD` | `0.25` | |
| `ML_IOU_THRESHOLD` | `0.45` | |
| `LIBREDWG_BIN` | `dwg2dxf` | DWG→DXF 변환기, 컨테이너에 `apt install libredwg-tools` 필요 |
| `USE_DUMMY_INFERENCE` | `false` | true 면 실제 ML 없이 진행률만 시뮬 |
| `DEMO_SHA256_LOOKUP` | `false` | true 면 sha256 hit 시 `graph<N>.json` 즉시 replay |
| `DEMO_RESULT_DIR` | `/app/data/demo` | 컨테이너 내부 경로 |
| `DEMO_INFERENCE_DURATION_SECONDS` | `15` | 시연용 진행률 시뮬 길이 |

### 시드 계정 (DB 비었을 때 부팅 시 1회 생성)

**중요** — 비밀번호는 외부 노출 방지 차원으로 `.env.example` 에서 마스킹되어 있고, 실제 dev 데모 비번은 사내 보안 채널로 공유. 미설정 시 `api/config.py` 의 평문 디폴트로 폴백.

| **계정 종류** | **로그인 ID** | **비밀번호 (.env.example)** | **부서** | **용도** |
| --- | --- | --- | --- | --- |
| 관리자 (admin) | `admin@ssafy.com` | `admin` | 관리부 (ADMIN) | 회원가입 승인, 구성원 관리 |
| 일반 사용자 | `ssafy@ssafy.com` | `!ssafy123` | 공정기술팀 (ENG) | 데모 / QA, 도면 업로드 |
| 매니저 (공정설계팀장) | `manager-proc@ssafy.com` | `!manager123` | 공정설계팀 | 도면 공유 승인 플로우 |
| 매니저 (공정기술팀장) | `manager-eng@ssafy.com` | `!manager123` | 공정기술팀 | 동일 (다른 부서) |

해당 환경 변수 키 이름:

```dotenv
# admin
SEED_ADMIN_LOGIN_ID         SEED_ADMIN_PASSWORD
SEED_ADMIN_NAME             SEED_ADMIN_DEPARTMENT_NAME
SEED_ADMIN_DEPARTMENT_CODE

# 일반 사용자
SEED_USER_LOGIN_ID          SEED_USER_PASSWORD
SEED_USER_NAME              SEED_USER_DEPARTMENT_NAME
SEED_USER_DEPARTMENT_CODE

# 매니저 (공정설계팀장)
SEED_MANAGER_PROC_LOGIN_ID  SEED_MANAGER_PROC_PASSWORD
SEED_MANAGER_PROC_NAME      SEED_MANAGER_PROC_DEPARTMENT_NAME

# 매니저 (공정기술팀장)
SEED_MANAGER_ENG_LOGIN_ID   SEED_MANAGER_ENG_PASSWORD
SEED_MANAGER_ENG_NAME       SEED_MANAGER_ENG_DEPARTMENT_NAME
```

> 시연 시 이 4개 계정만으로 모든 플로우 (회원가입 승인, 일반 업로드, 도면 공유 승인) 가 시연 가능합니다.

## 1-3) 배포 시 특이사항

1. **WSL2 필수.** Docker Desktop 의 WSL2 backend 사용. Hyper-V backend / Windows-native 모드는 지원하지 않습니다. (`start.ps1` 가 `wsl bash -c` 로 동작).
2. **worker 이미지는 `docker load` 가 필수.** `worker-gpu-*:latest` 이미지는 사내 빌드 결과물이라 public registry 에 없습니다. 최초 1회 `worker-gpu-all.tar.gz` 를 받아 `docker load` 해야 compose 가 pull 실패하지 않음.
3. **AI 모델 가중치는 `AI/models/*.pt` 에 미리 있어야 함.** `ai-models-v2.tar.gz` 를 `AI/` 에서 풀어두면 됨. 누락 시 worker 가 503 응답.
4. **GPU/CPU 자동 분기.** `start.ps1` 가 host 의 `nvidia-smi` + `docker info` 에 `nvidia` 런타임 둘 다 확인되면 `docker-compose.engines.yml` (5 worker GPU 모드), 아니면 `docker-compose.cpu-fallback.yml` (1 worker CPU 모드, 30~60× 느림).
5. **DB 마이그레이션은 자동.** API 컨테이너 entrypoint 가 `alembic upgrade head` 를 먼저 수행. 별도 수동 migrate 불필요. (`backend/api/alembic/versions/` 에 마이그레이션 22개 누적)
6. **시드 계정도 자동.** Drawing 이 0건이고 user 가 0명인 fresh DB 부팅 시 `SEED_*` 환경변수 기준으로 4개 계정을 자동 생성.
7. **frontend 는 별도 배포.** WPF 데스크탑 앱이라 컨테이너 안 들어감. `dotnet publish -c Release -r win-x64 --self-contained false frontend/` 로 빌드 산출물 만들거나 Visual Studio 에서 실행.
8. **`backend/.env` 는 절대 커밋 금지.** `.gitignore` 등록 상태. `.env.example` 만 추적.
9. **데이터 초기화는 `stop.ps1`.** named volume 까지 삭제하므로 DB / Redis / RabbitMQ 가 완전 초기 상태로 돌아감 (시드 계정은 다음 부팅 시 재생성).
10. **시연용 sha256 데모.** `DEMO_SHA256_LOOKUP=true` 로 켜면 `dxf4.dxf` / `dxf5.dxf` 등 지정 파일은 ML 추론 없이 `graph4.json` / `graph5.json` 결과를 그대로 replay (진행률 시뮬 + 결과 commit). 시연 환경의 무거운 ML 부담 없이 결과 화면을 안정적으로 보여주기 위해 사용.

## 1-4) DB·주요 프로퍼티 파일 목록

### DB 관리

- **마이그레이션 도구**: **Alembic** (`backend/api/alembic/`)
  - `backend/api/alembic.ini` — 설정 (script_location, log 포맷 등)
  - `backend/api/alembic/env.py` — async ↔ sync 어댑터, naming convention
  - `backend/api/alembic/versions/*.py` — 마이그레이션 스크립트 (현재 22개)
  - 부팅 시 API 컨테이너에서 `alembic upgrade head` 자동 호출
- **모델 정의**: `backend/api/models/*.py` (Drawing, User, Department, DrawingAccessGrant 등)
- **시드 데이터**: `backend/api/scripts/seed_*.py` + `.env` 의 `SEED_*` 변수

### 접속 정보

| **서비스** | **호스트 (compose 외부)** | **포트** | **자격증명 출처** |
| --- | --- | --- | --- |
| PostgreSQL | 컨테이너 `postgres` (서비스명) | 컨테이너 내 5432 | `POSTGRES_USER` / `POSTGRES_PASSWORD` |
| Redis | 컨테이너 `redis` | 컨테이너 내 6379 | `REDIS_PASSWORD` (비밀번호만, 기본 user) |
| RabbitMQ | 컨테이너 `rabbitmq` | 컨테이너 내 5672 / mgmt 15672 | `RABBITMQ_USER` / `RABBITMQ_PASSWORD` |
| API | localhost | `${API_HOST_PORT}` (기본 18000) | 시드 계정 또는 가입 |
| Flower | localhost | `${FLOWER_HOST_PORT}` (기본 15555) | basic auth 없음 (사내망 전제) |

> DB 외부 클라이언트(DBeaver 등) 로 직접 붙고 싶으면 `docker-compose.yml` 에 `ports: ["15432:5432"]` 같은 host port 노출 추가.

### 주요 프로퍼티 / 설정 파일

| **파일** | **역할** |
| --- | --- |
| `backend/.env` | 런타임 설정 (DB, Redis, RabbitMQ, ML, SEED_* 전부). **커밋 금지** |
| `backend/.env.example` | 위 파일의 템플릿 + 항목별 주석 |
| `backend/api/config.py` | `pydantic_settings.BaseSettings` 기반 Settings. 모든 .env 키의 권위 |
| `backend/docker-compose.yml` | base compose (api, db, redis, rabbitmq, flower) |
| `backend/docker-compose.engines.yml` | GPU 모드 override (5 worker: precision/baseline/robust/strict/omni) |
| `backend/docker-compose.cpu-fallback.yml` | CPU 모드 override (1 worker) |
| `backend/api/alembic.ini` | alembic 설정 |
| `frontend/frontend.csproj` | .NET 10 WPF 빌드 정의 |
| `frontend/App.xaml.cs` | DI / 서비스 wiring (실 API ↔ Mock 분기) |

---

# 2. 외부 서비스 정보

본 프로젝트는 **외부 SaaS / 인증 의존이 없습니다.** 사내 폐쇄망 / 로컬 환경 전제로 설계됨.

| **항목** | **사용 여부** | **비고** |
| --- | --- | --- |
| 소셜 로그인 (OAuth) | ❌ | 자체 로그인만 (`/auth/login`) |
| Photon Cloud / 멀티플레이 | ❌ | 단일 데스크탑 앱 |
| 외부 코드 컴파일 SaaS | ❌ | |
| 결제 / 푸시 / SMS / 이메일 | ❌ | 내부 알림은 Redis pub/sub 기반 자체 구현 |
| Cloud DB (RDS 등) | ❌ | 로컬 PostgreSQL 16 |
| Object Storage (S3 등) | ❌ | 로컬 디스크 (`UPLOAD_DIR` / `RESULT_DIR`) |

### 외부 의존 (가입 없이 받기만)

| **자산** | **출처** | **링크** |
| --- | --- | --- |
| `worker-gpu-all.tar.gz` (≈5.3 GB) | Google Drive (팀 공유) | https://drive.google.com/file/d/1KMbX1E-A8xWi2c87bRjwCJBSmHVHqqEW/view |
| `ai-models-v2.tar.gz` (≈699 MB) | Google Drive (팀 공유) | https://drive.google.com/file/d/1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA/view |

위 두 파일은 GitLab 트래킹 제외 (5 GB / 700 MB) 라 Google Drive 로 별도 배포.
**팀 외부 공개 금지** — 학습된 모델 가중치 + 사내 빌드 worker 이미지 포함.

---

# 3. DB 덤프 (별도 dump 파일 없음)

본 프로젝트는 **DB dump 를 별도 관리하지 않습니다.** 이유:

1. **스키마는 Alembic 마이그레이션이 권위.** `alembic upgrade head` 가 빈 DB 에서 최신 스키마까지 결정론적으로 도달.
2. **시연 데이터는 시드 + 시연 sha256 매핑으로 즉시 재생산.**
   - 시드 계정 4종은 `SEED_*` 환경변수로 부팅 시 자동 생성
   - 시연 도면(`dxf4.dxf` / `dxf5.dxf`) 은 `DEMO_SHA256_LOOKUP=true` 일 때 `backend/api/data/demo/graph<N>.json` 을 결과로 replay
3. **`stop.ps1` 이 named volume 까지 정리**해 다음 부팅이 항상 깨끗한 초기 상태.

### DB 백업이 필요한 경우 (수동)

```powershell
# 호스트에서 컨테이너로 pg_dump
wsl bash -c "cd ~/backend && docker compose exec -T postgres pg_dump -U `$POSTGRES_USER `$POSTGRES_DB | gzip > /tmp/pid_dump_$(date +%Y%m%d).sql.gz"

# 복원
wsl bash -c "cd ~/backend && zcat /tmp/pid_dump_YYYYMMDD.sql.gz | docker compose exec -T postgres psql -U `$POSTGRES_USER `$POSTGRES_DB"
```

---

# 4. 시연 시나리오

### 사전 조건

- `.\exec\start.ps1` 로 backend 부팅 완료, `/api/v1/health` 200 OK
- frontend WPF (`dotnet run --project frontend` 또는 Visual Studio F5) 기동
- 시연용 도면 파일 (`dxf4.dxf`, `dxf5.dxf`) 준비
- `DEMO_SHA256_LOOKUP=true` 권장 (실제 ML 추론 부담 없이 결과 안정성)

### 흐름 A — 일반 사용자 분석

1. **로그인** — `ssafy@ssafy.com` / `!ssafy123` 입력 → `Sign In`
2. **도면 업로드** — Home 화면 좌상단 `+ 도면 업로드` 클릭 → `dxf4.dxf` 선택
3. **분석 진행** — Analysis Progress 화면에서 진행률 0→100% 시뮬 (DEMO 모드 ≈15초)
4. **결과 검토** — 자동으로 Result Review 화면 진입. 좌측 다이어그램, 우측 심볼/연결 리스트 확인
5. **저장** — 우상단 `저장` 클릭 → 토스트 "분석 결과 저장 완료"
6. **목록 복귀** — 좌상단 home 아이콘 → 방금 저장한 도면 카드 노출

### 흐름 B — 도면 공유 + 매니저 승인

1. 흐름 A 완료 상태에서 도면 카드의 `공유 요청` 메뉴 선택
2. 공유 받을 매니저 (`공정설계팀장`) 선택 → 요청 전송
3. 로그아웃 → `manager-proc@ssafy.com` / `!manager123` 로 재로그인
4. 매니저 대시보드 → `도면 권한 / 공유 관리` 탭 → 대기 중인 요청에서 `승인` 클릭
5. 토스트 "공유 승인 완료" + 해당 요청 항목 처리됨 표시
6. 로그아웃 후 일반 사용자로 재로그인 → 매니저가 공유한 도면이 본인 목록에 보임

### 흐름 C — 관리자 회원가입 승인

1. 로그아웃 상태에서 `회원가입` → 새 계정 입력 (예: `qa-tester@ssafy.com`)
2. 토스트 "가입 승인 대기 중" + 로그인 화면 복귀
3. `admin@ssafy.com` / `admin` 로 로그인
4. 관리자 대시보드 → `회원가입 승인` 탭 → 방금 가입 요청 `승인`
5. 로그아웃 → 새 계정으로 로그인 가능 확인

### 흐름 D — CPU/GPU 모드 검증 (운영 점검용, 시연 본 흐름 아님)

```powershell
# 현재 어떤 모드로 떠 있나
wsl bash -c "docker ps --format '{{.Names}}\t{{.Image}}' | grep worker"

# GPU 모드면 5종 (worker-gpu-base/precision/baseline/robust/strict)
# CPU 모드면 1개 (worker-gpu-base + 큐 listen)
```

### 데모 도중 막힐 때

| **증상** | **즉시 조치** |
| --- | --- |
| 분석이 안 끝남 | `docker compose logs worker --tail 200` 확인. 가중치 누락이면 `AI/models/` 점검 |
| 결과 화면이 비어 있음 | sha256 미스 → graph json fallback 확인. `DEMO_SHA256_LOOKUP=true` 인지 |
| 로그인 실패 | DB 초기 상태인지 확인. `stop.ps1` → `start.ps1` 재기동 시 시드 계정 재생성 |
| Flower 안 열림 | 포트 15555 점유 확인 (`FLOWER_HOST_PORT` 로 변경) |

---

## 📥 부록 — 최초 1회 셋업 절차 (요약)

1. **GitLab 클론**
   ```powershell
   git clone <repo-url> S14P31S306
   cd S14P31S306
   ```

2. **두 자산 파일 다운로드** (위 외부 서비스 절 링크)
   ```bash
   # WSL 에서
   pip install gdown
   gdown 'https://drive.google.com/uc?id=1KMbX1E-A8xWi2c87bRjwCJBSmHVHqqEW' -O worker-gpu-all.tar.gz
   gdown 'https://drive.google.com/uc?id=1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA' -O ai-models-v2.tar.gz
   ```

3. **AI 모델 풀기**
   ```bash
   tar -xzf ai-models-v2.tar.gz -C AI/
   ls AI/models/   # *.pt 파일들 확인
   ```

4. **worker 이미지 docker load**
   ```bash
   docker load -i worker-gpu-all.tar.gz
   # Loaded image: worker-gpu-base:latest
   # Loaded image: worker-gpu-precision:latest
   # ... (총 5종)
   ```

5. **`backend/.env` 만들기**
   ```powershell
   Copy-Item backend\.env.example backend\.env
   notepad backend\.env   # POSTGRES_*, REDIS_PASSWORD, RABBITMQ_*, SEED_*_PASSWORD 채우기
   ```

6. **부팅**
   ```powershell
   .\exec\start.ps1
   ```

7. **검증**
   ```powershell
   Invoke-WebRequest http://localhost:18000/api/v1/health -UseBasicParsing
   start http://localhost:18000/docs
   ```

이후엔 `.\exec\start.ps1` / `.\exec\stop.ps1` 만 반복.

---

## 🐛 트러블슈팅

| **증상** | **원인** | **해결** |
| --- | --- | --- |
| `이 시스템에서 스크립트를 실행할 수 없으므로` | PowerShell 실행 정책 | `powershell -ExecutionPolicy Bypass -File .\exec\start.ps1` |
| `wsl: command not found` | WSL 미설치 | 관리자 PowerShell 에서 `wsl --install` |
| `docker: command not found` (in WSL) | Docker Desktop ↔ WSL Integration 꺼짐 | Docker Desktop → Settings → Resources → WSL Integration ON |
| GPU 미감지 (CPU fallback 으로 떨어짐) | nvidia-container-toolkit 미설치 | Docker Desktop → Settings → Resources → GPU 활성, WSL `nvidia-smi` 확인 |
| `cannot connect to Docker daemon` | Docker Desktop 미기동 | Docker Desktop 실행 후 재시도 |
| `pull access denied for worker-gpu-*` | worker 이미지 `docker load` 안 함 | 위 셋업 4) 단계 재실행 |
| API 503 (가중치 부족) | `AI/models/*.pt` 누락 | 위 셋업 3) 단계 재실행 |
| 시드 계정 로그인 실패 | `.env` 미설정 → `config.py` 디폴트 사용 | `.env` 의 `SEED_*_PASSWORD` 확인 또는 `config.py` 디폴트로 시도 |
| `alembic.runtime.migration: Context impl` 출력 후 멎음 | 첫 부팅에서 마이그레이션 실행 중 | 정상. 22개 마이그레이션 완료까지 ≈30초 대기 |
