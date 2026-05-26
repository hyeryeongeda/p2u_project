# P2U | P&ID AutoUI

<div align="center">

<img src="./frontend/Assets/Images/p2u_logo.png" width="28%" alt="P2U logo" />

### AI 기반 P&ID 도면 분석 및 결과 검토 데스크톱 애플리케이션

복잡한 P&ID 도면에서 심볼, 배관, 텍스트, 연결 관계를 분석하고 WPF 기반 UI에서 검토할 수 있도록 지원합니다.

<p>
  <img src="https://img.shields.io/badge/C%23%20WPF-512BD4?style=flat-square&logo=dotnet&logoColor=white" alt="C# WPF" />
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Celery-37814A?style=flat-square&logo=celery&logoColor=white" alt="Celery" />
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/Redis-DC382D?style=flat-square&logo=redis&logoColor=white" alt="Redis" />
  <img src="https://img.shields.io/badge/RabbitMQ-FF6600?style=flat-square&logo=rabbitmq&logoColor=white" alt="RabbitMQ" />
  <img src="https://img.shields.io/badge/YOLO-111111?style=flat-square" alt="YOLO" />
  <img src="https://img.shields.io/badge/PaddleOCR-0077B6?style=flat-square" alt="PaddleOCR" />
  <img src="https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker" />
  <img src="https://img.shields.io/badge/Jira-0052CC?style=flat-square&logo=jira&logoColor=white" alt="Jira" />
</p>


</div>

---

## 목차

- [팀원](#팀원)
- [프로젝트 소개](#프로젝트-소개)
- [핵심 문제와 해결 방향](#핵심-문제와-해결-방향)
- [주요 기능](#주요-기능)
- [서비스 화면](#서비스-화면)
- [시스템 아키텍처](#시스템-아키텍처)
- [기술 스택](#기술-스택)
- [실행 방법](#실행-방법)
- [환경 변수](#환경-변수)
- [주요 API](#주요-api)
- [디렉터리 구조](#디렉터리-구조)
- [프로젝트 산출물](#프로젝트-산출물)

## 팀원

<table width="100%">
  <tr>
    <td width="33%" align="center" valign="top">
      <img src="./readme-assets/team_photo/hyeryeong.jpg" width="150px" height="190px" alt="김혜령" />
      <br><b>김혜령</b>
      <br><sub>Frontend Lead / WPF UI<br>권한·도면 검토 화면 / Git·Jira 관리</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <img src="./readme-assets/team_photo/haeun.png" width="150px" height="190px" alt="김하은" />
      <br><b>김하은</b>
      <br><sub>Frontend<br>인증·마이페이지·대시보드</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <img src="./readme-assets/team_photo/myungjin.jpg" width="150px" height="190px" alt="김명진" />
      <br><b>김명진</b>
      <br><sub>Backend Lead / FastAPI<br>분석 API / 로컬 백엔드 시스템</sub>
    </td>
  </tr>
  <tr>
    <td width="33%" align="center" valign="top">
      <img src="./readme-assets/team_photo/yunhwan.jpg" width="150px" height="190px" alt="박윤환" />
      <br><b>박윤환</b>
      <br><sub>AI<br>심볼 분석 / 텍스트 매칭</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <img src="./readme-assets/team_photo/kyoungsoo.jpg" width="150px" height="190px" alt="임경수" />
      <br><b>임경수</b>
      <br><sub>AI Lead<br>연결 관계 분석 / 그래프 복원</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <img src="./readme-assets/team_photo/eonseo.jpg" width="150px" height="190px" alt="오언서" />
      <br><b>오언서</b>
      <br><sub>Infra<br>Docker / RabbitMQ / 실행 환경 구성</sub>
    </td>
  </tr>
</table>

## 프로젝트 소개

P2U는 P&ID 도면 파일을 업로드하면 AI 분석 파이프라인을 통해 설비 심볼, 배관, 텍스트 태그, 연결 관계를 추출하는 데스크톱 기반 도면 분석 플랫폼입니다. 분석 결과는 WPF 클라이언트에서 시각적으로 검토할 수 있으며, 확대/축소, pan, 상세 정보 확인, 연결 관계 하이라이트를 통해 도면의 핵심 구조를 따라갈 수 있습니다.

CAD 도구에 익숙하지 않은 사용자도 UI 기반으로 도면의 주요 요소와 관계를 확인할 수 있도록 하는 것이 목표입니다. 주요 대상 사용자는 공정, 배관, 계장, 도면 관리 담당자입니다.

| 구분 | 내용 |
| :-- | :-- |
| 프로젝트명 | P2U / P&ID AutoUI |
| 목표 | P&ID 도면 업로드, AI 분석, 결과 검토, 접근 권한 관리까지 이어지는 도면 분석 업무 흐름 구현 |
| 진행 기간 | 2026.04 ~ 2026.05 |
| 유형 | SSAFY 자율 프로젝트 / 기업 연계 프로젝트 |
| 주요 대상 | 공정, 배관, 계장, 도면 관리 담당자 |

## 핵심 문제와 해결 방향

| 문제 | 해결 방향 |
| --- | --- |
| P&ID 도면 해석에 많은 시간이 소요됨 | AI 분석 파이프라인으로 심볼, 배관, 텍스트, 연결 관계 자동 추출 |
| CAD 도구 의존도가 높음 | WPF 기반 검토 UI에서 분석 결과 확인 |
| 분석 결과를 사람이 다시 따라가며 검증해야 함 | 클릭, 하이라이트, 확대/축소, 전체화면 검토 흐름 제공 |
| 도면 접근 권한 관리가 필요함 | 관리자, 매니저, 일반 사용자 역할 기반 접근 관리 제공 |

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| 인증 및 승인 흐름 | 이메일 기반 로그인, 회원가입, 관리자 승인 대기 상태를 제공합니다. |
| 도면 업로드 및 분석 요청 | 파일 선택 또는 드래그 앤 드롭 업로드, 확장자/용량 검증, 분석 진행률과 상태 메시지를 표시합니다. |
| 분석 결과 검토 | 심볼, 배관, 텍스트, 연결 관계를 시각화하고 zoom, pan, 상세 정보 확인을 지원합니다. |
| 전체화면 및 하이라이트 검토 | 연결 관계 강조, 전체화면 검토, 라이트/고대비 테마 기반 상세 검토 흐름을 제공합니다. |
| 권한 공유 및 관리자 기능 | 도면 공유 요청, 승인/거절, 가입 승인, 구성원 검색과 권한 관리를 지원합니다. |

## 서비스 화면

<table>
  <tr>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/1. Login.png" width="100%" alt="로그인 화면" />
      <br><b>로그인</b>
      <br><sub>이메일 기반 계정으로 WPF 클라이언트에 로그인합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/2. Signup.png" width="100%" alt="회원가입 화면" />
      <br><b>회원가입</b>
      <br><sub>사용자 정보를 입력하고 관리자 승인을 요청합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/3. Dashboard.png" width="100%" alt="대시보드 화면" />
      <br><b>대시보드</b>
      <br><sub>도면 목록과 분석 상태를 확인하고 새 도면 분석을 시작합니다.</sub>
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/4. Analyzing.png" width="100%" alt="분석 진행 화면" />
      <br><b>분석 진행</b>
      <br><sub>업로드 이후 분석 진행률과 상태 메시지를 표시합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/5. Detail.png" width="100%" alt="결과 검토 화면" />
      <br><b>결과 검토</b>
      <br><sub>도면 canvas와 분석 패널에서 추출 결과를 검토합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/5-1. Detail_Light_Theme.png" width="100%" alt="라이트 테마 상세 화면" />
      <br><b>라이트 테마 상세</b>
      <br><sub>밝은 테마에서 도면과 상세 속성을 확인합니다.</sub>
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/5-2. Detail_High_Contrast_Theme.png" width="100%" alt="고대비 테마 상세 화면" />
      <br><b>고대비 테마 상세</b>
      <br><sub>대비가 높은 화면으로 결과 검토 가시성을 높입니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/6. Share.png" width="100%" alt="공유 화면" />
      <br><b>공유</b>
      <br><sub>도면 접근 권한을 요청하거나 공유 상태를 확인합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/7. FullScreen.png" width="100%" alt="전체화면 검토 화면" />
      <br><b>전체화면</b>
      <br><sub>도면을 넓은 화면에서 집중적으로 검토합니다.</sub>
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/7-1. FullScreen_Highlighting.png" width="100%" alt="연결 하이라이트 화면" />
      <br><b>연결 하이라이트</b>
      <br><sub>선택한 설비와 연결된 배관, 태그, 관계를 강조합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/8. Manager_Share_Deshboard.png" width="100%" alt="매니저 공유 대시보드 화면" />
      <br><b>매니저 공유 대시보드</b>
      <br><sub>매니저가 승인해야 할 공유 요청을 확인합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/9. Login_Pending.png" width="100%" alt="가입 승인 대기 화면" />
      <br><b>가입 승인 대기</b>
      <br><sub>관리자 승인 전 계정 상태를 안내합니다.</sub>
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/10. Admin_Accept.png" width="100%" alt="관리자 승인 화면" />
      <br><b>관리자 승인</b>
      <br><sub>관리자가 가입 요청을 승인하거나 거절합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/11. Admin_Member.png" width="100%" alt="관리자 구성원 관리 화면" />
      <br><b>관리자 구성원 관리</b>
      <br><sub>구성원 검색, 부서, 역할, 상태를 관리합니다.</sub>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/7. FullScreen(dxf5).png" width="100%" alt="DXF 전체화면 보조 화면" />
      <br><b>DXF 보조 검토</b>
      <br><sub>DXF 샘플 기반 전체화면 검토 예시입니다.</sub>
    </td>
  </tr>
</table>

<details>
<summary>추가 DXF 샘플 화면</summary>

<br>

<table>
  <tr>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/5. Detail(dxf5).png" width="100%" alt="DXF 상세 검토 보조 화면" />
      <br><b>DXF 상세 검토</b>
    </td>
    <td width="33%" valign="top">
      <img src="./readme-assets/P2U_UI/7-1. FullScreen_Highlighting(dxf5).png" width="100%" alt="DXF 연결 하이라이트 보조 화면" />
      <br><b>DXF 연결 하이라이트</b>
    </td>
  </tr>
</table>

</details>

## 시스템 아키텍처

P2U는 WPF 클라이언트, FastAPI 백엔드, Celery 기반 비동기 worker, AI 분석 파이프라인으로 구성됩니다. Redis는 진행률과 상태 캐시에 사용하고, PostgreSQL은 사용자/도면 메타데이터와 최종 분석 결과를 저장하며, RabbitMQ는 분석 작업 큐 역할을 담당합니다.

```mermaid
flowchart LR
    Client["WPF Client\nP&ID AutoUI"] --> API["FastAPI\n/api/v1"]
    API --> DB["PostgreSQL\nusers, departments, drawings,\ngrants, result JSONB"]
    API --> Redis["Redis\nprogress/status cache"]
    API --> MQ["RabbitMQ\nCelery task queue"]
    MQ --> Worker["Celery Worker\nanalysis + overlay task"]
    Worker --> AI["AI Pipeline\nrender/detect/classify/OCR/graph"]
    AI --> Result["graph/result JSON"]
    Result --> DB
    Worker --> Files["File Storage\nbackups/drawings, backups/results"]
    Worker --> Redis
    API --> Client
    DB --> API
    Flower["Flower\nCelery monitor"] --> MQ
    Flower --> Redis
```

### 분석 파이프라인

```mermaid
flowchart TD
    A["도면 업로드"] --> B["입력 파일 준비"]
    B --> C["DXF/DWG/PDF 렌더링"]
    C --> D["심볼 검출"]
    D --> E["심볼 분류"]
    E --> F["텍스트 추출 및 매칭"]
    F --> G["배관 추출"]
    G --> H["연결 관계 추론"]
    H --> I["graph/result JSON 저장"]
    I --> J["WPF 결과 검토 화면"]
```

### 서비스 처리 흐름

1. 사용자가 WPF 앱에서 로그인합니다.
2. 홈 화면에서 기존 도면을 조회하거나 새 도면을 업로드합니다.
3. 클라이언트가 `/api/v1/drawings/upload`로 파일을 업로드합니다.
4. 클라이언트가 `/api/v1/drawings/{drawing_id}/run`으로 분석을 요청합니다.
5. FastAPI가 Celery 작업을 큐에 넣고 worker가 AI 파이프라인을 실행합니다.
6. 클라이언트가 `/api/v1/drawings/{drawing_id}/status`를 polling합니다.
7. 완료 후 `/api/v1/drawings/{drawing_id}/result`로 결과를 조회합니다.
8. WPF 도면 canvas와 결과 패널에서 분석 결과를 검토합니다.

## 기술 스택

| 영역 | 기술 |
| --- | --- |
| Frontend | C#, WPF, .NET Windows, MVVM, XAML Binding, ResourceDictionary |
| Backend | Python, FastAPI, Celery, PostgreSQL, Redis, RabbitMQ, SQLAlchemy, Alembic, Docker Compose |
| AI / Inference | Python, Ultralytics YOLO, SAHI, PaddleOCR, OpenCV, PyMuPDF, ezdxf, scikit-image, scipy |
| Collaboration | Git/GitLab, Jira, Notion, Markdown |

<details>
<summary>세부 기술 정보</summary>

### Frontend

| Category | Stack |
| :-- | :-- |
| Language | C# |
| Framework | WPF, .NET Windows |
| Target | `net10.0-windows` |
| Architecture | MVVM, XAML Binding, Command Pattern |
| UI Assets | WPF ResourceDictionary, PNG 기반 P&ID 심볼 |

### Backend

| Category | Stack |
| :-- | :-- |
| Language | Python |
| Framework | FastAPI |
| Async Job | Celery |
| Database | PostgreSQL |
| Broker / Cache | RabbitMQ, Redis |
| ORM / Migration | SQLAlchemy, Alembic |
| Auth / Security | Argon2 password hashing, Bearer token 기반 인증 |
| Deployment | Docker, Docker Compose |

### AI / Inference

| Category | Stack |
| :-- | :-- |
| Runtime | Python 3.10+ 권장 |
| Detection | Ultralytics YOLO, SAHI |
| OCR / Vision | PaddleOCR, OpenCV |
| Geometry | PyMuPDF, ezdxf, scikit-image, scipy |
| Output | graph JSON, overlay image, backend result JSON |

</details>

## 실행 방법

### Prerequisites

- Windows 개발 환경
- .NET SDK 10.x 이상
- Docker / Docker Compose
- Python 3.10+ 또는 3.11 권장
- WSL2 또는 Linux 기반 worker 실행 환경 권장

<details open>
<summary>Quick Start</summary>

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
.\exec\start.ps1
```

> 최초 1회 셋업(`worker-gpu-all.tar.gz` docker load, `ai-models-v2.tar.gz` 풀기, `.env` 채우기, 시연 시나리오) 은 [`exec/README.md`](exec/README.md) 참고. GPU 환경 셋업은 [`exec/GPU_SETUP.md`](exec/GPU_SETUP.md).

</details>

<details>
<summary>Frontend 실행</summary>

루트 디렉터리에서 실행:

```powershell
dotnet run --project frontend/frontend.csproj
```

프론트엔드 디렉터리에서 실행:

```powershell
cd frontend
dotnet run
```

빌드:

```powershell
dotnet build frontend/frontend.csproj
dotnet build S14P31S306.sln
```

</details>

<details>
<summary>Backend 실행</summary>

```bash
cd backend
cp .env.example .env
docker compose up --build
```

Windows PowerShell:

```powershell
cd backend
Copy-Item .env.example .env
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

</details>

<details>
<summary>AI 단독 실행</summary>

backend 스택을 거치지 않고 DXF 파일 한 장을 직접 실행할 수 있습니다.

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

산출물 예시:

```text
AI/pipeline/precision/runs/sample/07_final/graph.json
```

자세한 옵션은 [AI README](./AI/README.md)를 참고합니다.

</details>

<details>
<summary>GPU Worker / 엔진별 Worker 실행</summary>

현재 저장소에는 엔진별 worker 구성을 위한 `backend/docker-compose.engines.yml`과 CPU fallback을 위한 `backend/docker-compose.cpu-fallback.yml`이 포함되어 있습니다.

GPU 환경에서 엔진별 worker를 분리해 실행할 때:

```bash
cd backend
docker compose -f docker-compose.yml -f docker-compose.engines.yml --profile build-only build worker-base
docker compose -f docker-compose.yml -f docker-compose.engines.yml build worker-precision worker-baseline worker-strict
docker compose -f docker-compose.yml -f docker-compose.engines.yml up -d
```

CPU fallback worker를 사용할 때:

```bash
cd backend
docker compose -f docker-compose.yml -f docker-compose.cpu-fallback.yml up --build -d
```

엔진별 worker 운영 세부 내용은 [backend/ENGINES.md](./backend/ENGINES.md)를 참고합니다.

</details>

## 환경 변수

README에는 실제 토큰, 실제 계정, 실제 비밀번호, 발표 서버 확정 주소를 기록하지 않습니다. 발표 또는 QA 환경 값은 로컬 PowerShell 세션이나 보안 채널에서만 주입합니다.

<details open>
<summary>Frontend 환경 변수</summary>

| 변수명 | 예시 | 설명 |
| :-- | :-- | :-- |
| `PID_USE_REAL_API` | `true` | `false`일 때만 mock mode입니다. 미설정 또는 `true`는 real API mode입니다. |
| `PID_API_BASE_URL` | `http://localhost:18000` | real API mode에서 사용할 FastAPI base URL입니다. 미설정 시 FE 기본값도 `http://localhost:18000`입니다. |
| `PID_API_ACCESS_TOKEN` | `<qa-access-token>` | QA용 초기 bearer token 주입 값입니다. README에는 실제 토큰을 기록하지 않습니다. |
| `PID_API_USER_IDENTIFIER` | `demo-user` | 초기 token 사용 시 표시할 사용자 식별자입니다. |
| `PID_MOCK_SCENE` | `Fixtures/empty-result` | 사용할 mock scene을 지정합니다. |

Mock mode:

```powershell
$env:PID_USE_REAL_API = "false"
Remove-Item Env:PID_API_BASE_URL -ErrorAction SilentlyContinue
dotnet run --project frontend/frontend.csproj
```

Real API mode:

```powershell
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "http://localhost:18000"
dotnet run --project frontend/frontend.csproj
```

발표 서버를 사용할 때는 실제 주소를 문서에 남기지 않고 로컬 세션에만 주입합니다.

```powershell
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "https://<presentation-api-host>"
dotnet run --project frontend/frontend.csproj
```

환경 변수를 바꾼 뒤에는 실행 중인 WPF 앱을 종료하고 다시 실행해야 새 값이 적용됩니다.

### 발표 전 Frontend 체크리스트

- mock demo: `PID_USE_REAL_API=false`인지 확인하고, `PID_API_BASE_URL`은 비우거나 기본값 그대로 둡니다.
- real API demo: `PID_USE_REAL_API=true`인지 확인하고, `PID_API_BASE_URL`이 `http://localhost:18000` 또는 발표 서버 URL인지 확인합니다.
- backend demo: Docker Desktop 실행 여부와 `docker compose -f backend/docker-compose.yml ps` 상태를 확인합니다.
- local backend: Swagger `http://localhost:18000/docs` 또는 health `http://localhost:18000/api/v1/health` 응답을 확인합니다.
- 통합 실행: `run.bat start-all` (또는 `docker_exec/start-all.ps1`) 은 frontend를 real API mode로 띄우며, 기본 API host port는 `18000`입니다.
- 실제 토큰, 계정, 비밀번호, 서버 확정 주소는 README에 기록하지 않고 발표 환경 변수 또는 보안 채널로만 전달합니다.

### Backend

`backend/.env.example`을 복사해 `backend/.env`를 만든 뒤 값을 채웁니다. 아래 값은 예시이며 실제 운영 비밀번호가 아닙니다.

```env
POSTGRES_USER=app
POSTGRES_PASSWORD=change_me
POSTGRES_DB=pid

REDIS_PASSWORD=change_me

RABBITMQ_USER=admin
RABBITMQ_PASSWORD=change_me
```

</details>

<details>
<summary>AI / Worker 환경 변수</summary>

추론은 worker 컨테이너 내부에서 실행합니다. 모든 weight는 host `AI/models/`에 통합되어 worker에 마운트됩니다.

### 엔진 / 모델 경로

| 변수명 | 설명 |
| :-- | :-- |
| `AI_PIPELINE_DIR` | `AI/pipeline` mount 경로입니다. 기본값은 `/opt/ai/pipeline`입니다. |
| `AI_MODELS_DIR` | YOLO `.pt` 디렉터리입니다. 기본값은 `/opt/ai/models`입니다. |
| `EXEC_V3_MODELS_DIR` | precision 엔진 모델 루트입니다. 기본값은 `/opt/ai/models`입니다. |
| `EXEC_V3_DETECT_WEIGHTS` | precision 심볼 검출 weight입니다. 기본값은 `symbol_detect_v9.pt`입니다. |
| `EXEC_V3_VALVE_BIN_WEIGHTS` | precision valve binary 분류 weight입니다. 기본값은 `cls_v3_valve_binary.pt`입니다. |
| `EXEC_V3_FINE_WEIGHTS` | precision fine 분류 weight입니다. 기본값은 `cls_v5_fine.pt`입니다. |
| `AI_GPU_DEVICE` | CUDA device index입니다. 빈 문자열이면 CPU를 사용합니다. |
| `AI_TORCH_INDEX` | torch wheel index입니다. GPU 빌드 시 CUDA wheel index로 override할 수 있습니다. |

### Worker 동시성 / 리소스

| 변수명 | 설명 |
| :-- | :-- |
| `WORKER_CONCURRENCY` | Celery worker concurrency입니다. 기본값은 `auto`입니다. |
| `WORKER_GPU_MEM_PER_PROCESS_MB` | GPU 환경에서 프로세스당 메모리 예약값입니다. 기본값은 `6000`입니다. |
| `WORKER_MAX_CONCURRENCY` | worker concurrency 상한입니다. 기본값은 `8`입니다. |
| `WORKER_PREFETCH_MULTIPLIER` | Celery prefetch 값입니다. 긴 task 분배를 위해 기본값은 `1`입니다. |

### DWG -> DXF 변환

| 변수명 | 설명 |
| :-- | :-- |
| `LIBREDWG_BIN` | `dwg2dxf` 실행 경로입니다. 기본값은 `dwg2dxf`입니다. |
| `LIBREDWG_TIMEOUT_SECONDS` | 변환 타임아웃입니다. 기본값은 `60`초입니다. |
| `LIBREDWG_OUTPUT_VERSION` | `r12`, `r14`, `r2000`, `r2004`, `r2007`, `r2010`, `r2013` 또는 빈 문자열을 사용할 수 있습니다. |

### Dummy 추론

| 변수명 | 설명 |
| :-- | :-- |
| `USE_DUMMY_INFERENCE` | `true`일 때 worker가 진행률을 시뮬레이션하고 stub 결과를 저장합니다. |
| `DUMMY_INFERENCE_SLEEP` | dummy mode step당 sleep 시간입니다. 기본값은 `0.2`초입니다. |

</details>

### 발표 전 Frontend 체크리스트

- Mock demo: `PID_USE_REAL_API=false`인지 확인하고 `PID_API_BASE_URL`은 비우거나 기본값을 사용합니다.
- Real API demo: `PID_USE_REAL_API=true`인지 확인하고 `PID_API_BASE_URL`이 로컬 또는 발표 환경 값인지 확인합니다.
- Backend demo: Docker Desktop 실행 여부와 `docker compose -f backend/docker-compose.yml ps` 상태를 확인합니다.
- Local backend: Swagger `http://localhost:18000/docs` 또는 health `http://localhost:18000/api/v1/health` 응답을 확인합니다.
- 통합 실행: `run.bat start-all` 또는 `docker_exec/start-all.ps1`은 frontend를 real API mode로 띄우며 기본 API host port는 `18000`입니다.
- 실제 토큰, 계정, 비밀번호, 서버 확정 주소는 README에 기록하지 않습니다.

## 주요 API

전체 명세는 backend 기동 후 Swagger UI에서 확인할 수 있습니다.

<details open>
<summary>API 요약</summary>

| Domain | Method / Path | 설명 |
| :-- | :-- | :-- |
| Health | `GET /api/v1/health` | 서버 헬스체크 |
| Health | `GET /api/v1/health/ready` | 모델/변환기 준비 상태 확인 |
| Auth | `POST /api/v1/auth/signup` | 회원가입 요청 |
| Auth | `POST /api/v1/auth/login` | 로그인 |
| User | `GET /api/v1/users/me` | 내 정보 조회 |
| Department | `GET /api/v1/departments` | 부서 목록 조회 |
| Admin | `GET /api/v1/admin/users/pending` | 가입 대기 사용자 조회 |
| Drawing | `GET /api/v1/drawings/engines` | 추론 엔진 목록 / input format 호환 매트릭스 |
| Drawing | `POST /api/v1/drawings/upload` | 도면 업로드 |
| Drawing | `POST /api/v1/drawings/{drawing_id}/run` | 분석 실행 및 큐 적재 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/status` | 진행 상태와 진행률 조회 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result` | 분석 결과 조회 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result/meta` | 결과 메타데이터만 조회 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/result/download` | 결과 JSON 파일 다운로드 |
| Drawing | `GET /api/v1/drawings/{drawing_id}/file` | 원본 파일 다운로드 |
| Drawing | `DELETE /api/v1/drawings/{drawing_id}` | 도면 hard delete |
| Drawing | `PATCH /api/v1/drawings/{drawing_id}` | 도면 이름 수정 |
| Grant | `GET /api/v1/grants/incoming` | 승인할 권한 요청 목록 |
| Grant | `PATCH /api/v1/grants/{grant_id}/approve` | 권한 요청 승인 |

</details>

## 디렉터리 구조

<details open>
<summary>Frontend</summary>

```text
frontend/
├── Assets/                  # 로고, 도면 심볼 이미지, mock 분석 scene
├── Components/              # 공통 WPF UserControl
├── Controls/                # 도면 렌더링 전용 컨트롤
├── Core/                    # ObservableObject, RelayCommand 등 MVVM 기반 코드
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

</details>

<details>
<summary>Backend</summary>

```text
backend/
├── docker-compose.yml
├── docker-compose.cpu-fallback.yml
├── docker-compose.engines.yml
├── .env.example
├── ENGINES.md
└── api/
    ├── Dockerfile.web
    ├── Dockerfile.worker
    ├── Dockerfile.worker.base
    ├── Dockerfile.worker.precision
    ├── Dockerfile.worker.baseline
    ├── Dockerfile.worker.strict
    ├── alembic/
    ├── dependencies/
    ├── inference_kits/
    ├── ml/
    ├── models/
    ├── routers/
    ├── schemas/
    ├── services/
    ├── tasks/
    ├── utils/
    ├── main.py
    ├── celery_app.py
    ├── config.py
    ├── database.py
    ├── requirements-web.txt
    └── requirements-worker.txt
```

</details>

<details>
<summary>AI</summary>

```text
AI/
├── README.md
├── INSTALL.md
├── .env.example
├── requirements.txt
├── exec_v1/
├── lib/
├── pipeline/
│   ├── precision/
│   ├── baseline/
│   ├── robust/
│   ├── strict/
│   ├── omni/
│   └── runs/
├── models/                  # YOLO .pt 등 weight 파일 위치
└── tools/
```

AI weight(`.pt`)는 `backend/`가 아니라 저장소 루트의 `AI/models/`에 위치하며, worker 컨테이너에 마운트됩니다.

</details>

## 프로젝트 산출물

| 항목 | 링크 |
| --- | --- |
| Onboarding 문서 | 현재 저장소에서 `docs/onboarding.md` 파일 미확인 |
| Frontend README | [frontend/README.md](./frontend/README.md) |
| AI README | [AI/README.md](./AI/README.md) |
| AI INSTALL | [AI/INSTALL.md](./AI/INSTALL.md) |
| Backend engine guide | [backend/ENGINES.md](./backend/ENGINES.md) |
| Docker 실행 스크립트 문서 | [docker_exec/README.md](./docker_exec/README.md) |
| Swagger UI | backend 실행 후 `http://localhost:18000/docs` |
| RabbitMQ Management | backend 실행 후 `http://localhost:15672` |
| Flower | backend 실행 후 `http://localhost:15555` |

---

© 2026 P2U. All rights reserved.
