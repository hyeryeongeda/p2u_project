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
| 호출 경로 | PowerShell → docker compose 직접 | PowerShell → wsl bash → docker compose |
| 사용 compose | Windows path `backend/docker-compose.yml + gpu.yml + engines.yml` | WSL `~/backend/docker-compose.yml + gpu.yml + engines.yml` |
| 코드 동기화 | 불필요 (Win path 직접) | **Windows AI/, backend/ → WSL ~/AI, ~/backend rsync** |
| 모델 풀기 위치 | Windows `AI/models/` | WSL `~/AI/models/` |
| docker load 위치 | Windows daemon | WSL daemon (같은 Docker Desktop) |
| frontend | Windows native WPF dotnet | Windows native WPF dotnet (동일) |

### 공통 흐름 (둘 다)
1. `docker_exec/` 안 `worker-gpu-all.tar.gz` + `ai-models-v2.tar.gz` 검사
2. 없으면 → **WSL 안에서 gdown** 으로 Google Drive 자동 다운로드 (둘 다)
3. 모델 풀기 + docker load
4. **GPU 자동 검출 분기**:
   - GPU 인식 → `docker-compose.engines.yml` (5 GPU worker)
   - GPU 미인식 → `docker-compose.cpu-fallback.yml` (옛 worker 가 engine_* 큐 listen, CPU 추론)
5. frontend

> **WSL mode 권장** — Windows path 의 코드 변경이 자동으로 WSL 에 반영, dev/ops 일관성.

### 🎮 GPU 검출 로직

```
docker info 에 'nvidia' 들어있나?  +  host 에 nvidia-smi 명령 있나?
   ↓
둘 다 yes → GPU mode (engines.yml, 5 GPU worker)
하나라도 no → CPU fallback (옛 worker 1개가 모든 engine_* 큐 처리)
```

cuda 베이스 이미지를 새로 pull 받지 않도록 **호스트 측만 체크**합니다 (이전엔
`docker run --gpus all nvidia/cuda:... nvidia-smi` 로 검증했는데, 첫 부팅 시 수백MB pull +
PS Stop 모드에서 stderr 가 NativeCommandError 로 잡혀 부팅 abort 되는 사고 있어 제거).

GPU mode = 5 GPU worker container (precision/baseline/robust/strict/omni)
CPU fallback = 1 옛 worker container (CPU 추론, 30~60× 느림)

> **GPU 설치 가이드는 [GPU_SETUP.md](GPU_SETUP.md) 참고** — Windows 드라이버, Docker Desktop
> WSL Integration, WSL 안 nvidia-container-toolkit 설치까지 단계별 안내 + 자주 만나는 문제.

---

## 🎛️ 환경 변수

| **변수** | **기본값** | **용도** |
| --- | --- | --- |
| `API_HOST_PORT` | 18000 | API 포트 |
| `FLOWER_HOST_PORT` | 15555 | Flower UI 포트 |
| `WSL_AI_DIR` | `~/AI` | (WSL mode) WSL 안 AI 위치 |
| `WSL_BACKEND_DIR` | `~/backend` | (WSL mode) WSL 안 backend 위치 |

### 변경 예
```powershell
$env:WSL_AI_DIR = "~/projects/AI"
.\start-all-wsl.ps1
```

---

## 📥 자동 다운로드 — `docker_exec/` 안에서

`worker-gpu-all.tar.gz` 또는 `ai-models-v2.tar.gz` 가 `docker_exec/` 에 없으면 **WSL gdown 으로 자동 다운로드**.

| **파일** | **크기** | **Google Drive** |
| --- | --- | --- |
| worker-gpu-all.tar.gz | 5.3 GB | https://drive.google.com/file/d/16JjxvyzwAThek2sITQXI6WDFaHAuZX7g/view |
| ai-models-v2.tar.gz | 699 MB | https://drive.google.com/file/d/1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA/view |

> 한 번 받으면 `docker_exec/` 안에 그대로 — 다음 실행 시 검색만 (다운로드 skip).
> `.gitignore` 에 추적 안 되도록 등록됨.

---

## ✅ 사용 후 확인

```powershell
# API health
Invoke-WebRequest http://localhost:18000/api/v1/health -UseBasicParsing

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
