# docker_exec — 운영 스크립트 모음

backend + frontend 의 기동/종료 스크립트.

## 📂 파일 구성

```
S14P31S306/
├── run.bat                       ★ 통합 wrapper (repo 루트, 더블클릭 쉬움)
└── docker_exec/
    ├── README.md                 본 문서
    │
    │  ── Windows-native Docker Desktop 모드 ──
    ├── start-all.ps1             backend (Win Docker) + frontend WPF
    ├── stop-all.ps1
    ├── start-backend.ps1
    ├── stop-backend.ps1
    │
    └── ── WSL mode (tar/all/load.sh) ──
        ├── start-all-wsl.ps1     backend (WSL) + frontend WPF
        ├── stop-all-wsl.ps1
        ├── start-backend-wsl.ps1
        └── stop-backend-wsl.ps1
```

## 🚀 사용 — 가장 쉬운 방법

### 옵션 A: 루트의 `run.bat` 더블클릭 (메뉴)

```
===============================================
  docker_exec — P&ID Worker 실행 메뉴
===============================================

 [Windows-native Docker Desktop]
   1. start-all       backend + frontend WPF
   2. stop-all
   3. start-backend
   4. stop-backend

 [WSL mode (tar/all/load.sh 사용)]
   5. start-all-wsl
   6. stop-all-wsl
   7. start-backend-wsl
   8. stop-backend-wsl

   Q. 종료

>>> 번호 또는 이름 입력:
```

### 옵션 B: cmd 에서 인자

```cmd
:: 번호로:
run.bat 1
run.bat 5

:: 이름으로:
run.bat start-all
run.bat start-all-wsl
run.bat stop-all-wsl
```

### 옵션 C: PowerShell 직접

```powershell
cd C:\Users\SSAFY\Downloads\git306\connect\S14P31S306\docker_exec
.\start-all-wsl.ps1                    # 또는 다른 ps1
```

> PowerShell 실행 정책 오류 시: `run.bat` 사용 (자동 우회) 또는
> `Set-ExecutionPolicy -Scope Process Bypass` 후 .ps1 실행.

---

## 🆚 Windows-native vs WSL mode 차이

| **항목** | **Windows-native (1~4)** | **WSL mode (5~8)** |
| --- | --- | --- |
| Docker daemon | Windows Docker Desktop | Docker Desktop WSL2 backend |
| 호출 경로 | PowerShell → docker compose 직접 | PowerShell → wsl bash → load.sh |
| 사용 compose | `backend/docker-compose.yml` (Win path) | WSL `~/backend/docker-compose.yml` (자동 검출) |
| 5엔진 worker 격리 | `backend/docker-compose.engines.yml` 직접 추가 | `tar/all/load.sh` 가 자동 |
| 이미지 source | `docker compose build` (코드에서 빌드) | `tar/all/worker-gpu-all.tar.gz` (사전 빌드, Google Drive 다운로드 가능) |
| 모델 weight | host `../AI/models/` 그대로 | `ai-models-v2.tar.gz` 자동 풀기 |
| frontend | Windows native WPF dotnet | Windows native WPF dotnet (동일) |

> **WSL mode 가 운영 권장** — 사전 빌드된 image 사용으로 빌드 시간 0,
> 학습 환경과 deps 정합도 100%.

---

## 🎛️ 환경 변수

| **변수** | **기본값** | **용도** |
| --- | --- | --- |
| `API_HOST_PORT` | 18000 | API 포트 |
| `FLOWER_HOST_PORT` | 15555 | Flower UI 포트 |
| `TAR_DIR` | `..\..\..\tar\all` | (WSL mode) tar/all 위치 |
| `WSL_BACKEND_DIR` | `~/backend` | (WSL mode) WSL 안 backend 위치 |

### 변경 예
```powershell
$env:TAR_DIR = "D:\packages\tar\all"
.\start-all-wsl.ps1
```

---

## ✅ 사용 후 확인

```powershell
# API health
Invoke-WebRequest http://localhost:18000/api/v1/health

# Swagger
http://localhost:18000/docs

# Flower (Celery 모니터)
http://localhost:15555
```

---

## 🐛 트러블슈팅

| **증상** | **원인** | **해결** |
| --- | --- | --- |
| `이 시스템에서 스크립트를 실행할 수 없으므로` | PowerShell 실행 정책 | `run.bat` 사용 (자동 우회) |
| `tar/all 디렉토리 없음` (WSL mode) | 기본 path (git306/tar/all) 없음 | `$env:TAR_DIR = '...'` 명시 |
| `~/backend 없음 — skip` (WSL stop) | WSL 안 backend 미배치 | `$env:WSL_BACKEND_DIR = '...'` |
| frontend 가 mock 분기 | 옛 셸 환경변수 잔존 | 새 PowerShell 열기 |
| Backend 응답 없음 (60초 대기 후) | docker 부팅 늦음 / 에러 | `docker compose logs api worker` |
