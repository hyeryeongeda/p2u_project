# GPU 가속 설치 가이드

P&ID Worker 의 5엔진 모드는 **NVIDIA GPU + Docker GPU 런타임** 환경을 전제로 합니다.
환경이 갖춰지지 않으면 `start-all*.ps1` 가 **CPU fallback** 으로 떨어지고 (옛 worker 1개가
모든 engine 큐를 listen) 추론 속도가 수~수십 배 느려집니다.

본 문서는 GPU 가속을 활성화하는 절차 + 검증 방법 + 문제 해결을 다룹니다.

---

## ✅ 사전 체크 — 지금 상태 확인

`start-all.ps1` (Windows) 또는 `start-all-wsl.ps1` (WSL) 실행했을 때 step 4 또는 5 에서
다음 메시지 둘 중 하나가 뜹니다:

```
✓ GPU 인식 (host nvidia-smi + docker nvidia runtime)        ← 정상
⚠ GPU/runtime 미감지 → CPU fallback                         ← 설치 필요
```

또는 수동 검증:

```powershell
# Windows mode
nvidia-smi                          # 호스트 드라이버
docker info | Select-String nvidia  # docker nvidia runtime
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

```bash
# WSL mode (WSL 안에서)
nvidia-smi                          # WSL 에서 GPU 보이는지
docker info | grep nvidia           # WSL docker nvidia runtime
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

위 세 명령이 모두 GPU 정보를 출력하면 GPU 가속 동작. 하나라도 빠지면 아래 절차로 보완.

---

## 🪟 Windows-native Docker Desktop 모드

### 1) NVIDIA 드라이버

가장 먼저 확인할 것. **Windows host 의 드라이버가 Docker Desktop 의 GPU 통로**라 이게
없으면 어떤 방법도 안 됩니다.

- 다운로드: https://www.nvidia.com/download/index.aspx (GeForce/Quadro/RTX 모두 동일 페이지)
- 또는 GeForce Experience 자동 업데이트
- **CUDA Toolkit 별도 설치 불필요** — Docker 컨테이너가 자체 CUDA 라이브러리를 가짐

설치 후 재부팅 → PowerShell 에서 확인:

```powershell
nvidia-smi
```

`NVIDIA-SMI ... | Driver Version: ... | CUDA Version: 12.x` 가 뜨면 OK.

### 2) Docker Desktop

- 다운로드: https://www.docker.com/products/docker-desktop/
- 설치 옵션에서 **"Use WSL 2 instead of Hyper-V"** 체크 (권장)
- 최초 실행 시 라이선스 동의 → WSL 2 backend 자동 설치

설치 후:

- 트레이 아이콘 → Settings → **General** → "Use the WSL 2 based engine" ✓
- Settings → **Resources** → **WSL Integration** → backend WSL 배포판 (보통 Ubuntu) 토글 ON

### 3) NVIDIA Container Toolkit (Docker Desktop 의 GPU passthrough)

Docker Desktop 4.x 이상에선 WSL 2 backend 가 NVIDIA Container Toolkit 을
**자동 설정** 합니다. 별도 설치 단계 없음. 확인만:

```powershell
docker info | Select-String "Runtimes"
# Runtimes: io.containerd.runc.v2 nvidia runc        ← "nvidia" 들어 있어야 함
```

`nvidia` 가 안 보이면 Docker Desktop 4.x 이상으로 업데이트 + Settings → General →
"Use containerd for pulling and storing images" 토글 변화 시 docker 재시작.

### 4) 최종 검증

```powershell
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

호스트 nvidia-smi 와 동일한 GPU 목록이 출력되면 OK. 이제 `start-all.ps1` 가 GPU 모드로 진입.

---

## 🐧 WSL mode

WSL2 위에서 docker 데몬을 직접 돌리는 경우 (Docker Desktop 통합 X).

### 1) Windows host 드라이버 (필수)

위 Windows 모드 1) 과 동일. **WSL 의 nvidia-smi 는 host 드라이버를 paravirt 로 빌려 씀** —
WSL 안에 별도 드라이버를 깔면 안 됨 (충돌).

### 2) WSL 안 CUDA / nvidia-smi 확인

WSL 셸에서:

```bash
nvidia-smi
```

GPU 목록이 안 나오면:

```bash
# WSL 커널이 GPU paravirt 지원 버전인지 확인 (5.10.x 이상)
uname -r

# /dev/dxg 가 있어야 GPU passthrough 동작
ls -la /dev/dxg

# Windows 측에서 wsl --update 로 커널 최신화
```

`/dev/dxg` 가 없으면 PowerShell 에서:

```powershell
wsl --update
wsl --shutdown
```

### 3) Docker 데몬 (WSL 안)

```bash
# 이미 설치돼 있는지
docker --version

# 없으면 — Ubuntu 기준
sudo apt update
sudo apt install -y docker.io
sudo usermod -aG docker $USER          # 그룹 변경 — 새 셸 필요
```

### 4) NVIDIA Container Toolkit (WSL 안 docker 용)

이게 핵심. WSL 안 docker 데몬에 nvidia 런타임을 등록.

```bash
# 1. NVIDIA 저장소 등록
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
  | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg

curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

# 2. 설치
sudo apt update
sudo apt install -y nvidia-container-toolkit

# 3. docker 데몬에 nvidia 런타임 등록
sudo nvidia-ctk runtime configure --runtime=docker

# 4. docker 데몬 재시작
sudo service docker restart
```

### 5) 최종 검증

```bash
docker info | grep -i nvidia
# Runtimes: nvidia runc                    ← 들어와 있어야 함

docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

OK 면 `start-all-wsl.ps1` 가 GPU 모드 인식.

---

## 🔧 자주 만나는 문제

### "docker: Error response from daemon: could not select device driver"

→ NVIDIA Container Toolkit 안 깔림. 위 절차 4) 진행.

### "Unable to find image 'nvidia/cuda:12.4.1-base-ubuntu22.04' locally"

→ **에러 아님**. docker 가 이미지 캐시 없어서 처음 pull 받는 중. 한 번 받고 나면 안 뜸.
(현재 start 스크립트는 cuda 베이스 이미지 pull 안 받도록 host-side 체크만 사용 — 이 메시지가
스크립트 안에서 뜨면 안 됨. 수동 `docker run` 했을 때만 정상적으로 등장.)

### `nvidia-smi` 가 호스트엔 보이는데 WSL 엔 안 보임

→ Windows 측 드라이버가 너무 옛 버전. 470+ 이상 필요 (WSL GPU paravirt 도입 버전). 최신으로
업데이트.

### Docker Desktop 트레이 아이콘이 노란색 / 빨간색

→ 데몬 시작 실패. Settings → Troubleshoot → "Clean / Purge data" 후 재시작. 데이터 잃어도
괜찮은 상태에서만 (volumes 도 같이 날아감).

### `Use containerd` 모드 켰는데 GPU 안 잡힘

→ Docker Desktop 의 containerd 모드는 일부 버전에서 NVIDIA Container Toolkit 자동
구성이 안 됨. **containerd 모드 끄고** dockerd 모드로 돌아가면 해결되는 경우 多.

### Frontend (WPF) 가 안 보임 / 응답 없음

→ GPU 와 무관. `Backend 응답 없음` 메시지가 health 60s 대기 후 떴는지 확인. backend 가 안
뜨면 `docker compose ... logs api worker-precision` 으로 확인.

---

## 💡 GPU 없는 환경에서 굳이 돌리려면

CPU fallback 모드가 자동으로 떨어지지만 **5엔진 모드 대비 추론이 매우 느림** (~30~60×).
간단한 smoke test 외엔 비추.

```powershell
# 강제로 CPU fallback 사용 (GPU 있어도)
docker compose -f backend/docker-compose.yml -f backend/docker-compose.cpu-fallback.yml up -d
```

---

## 📚 참고 링크

- NVIDIA Container Toolkit 공식: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html
- WSL 에서 CUDA: https://docs.nvidia.com/cuda/wsl-user-guide/index.html
- Docker Desktop GPU 지원: https://docs.docker.com/desktop/features/gpu/
