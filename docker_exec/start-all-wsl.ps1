# start-all-wsl.ps1 — WSL mode 통합 부팅.
#
# 흐름:
#   1) docker_exec/ 안 tar.gz 검사 (없으면 Google Drive 자동 다운로드)
#   2) Windows AI/, backend/ → WSL ~/AI, ~/backend rsync (코드 동기화)
#   3) WSL 안에서 ai-models-v2.tar.gz 풀기 (~/AI/models)
#   4) WSL docker load (worker-gpu-all.tar.gz)
#   5) WSL ~/backend 에서 docker compose up (engines.yml 포함)
#   6) Frontend (Windows WPF) 시작
#
# 사용:
#   .\start-all-wsl.ps1
#
# 환경 변수:
#   WSL_AI_DIR      — WSL 안 AI 디렉토리 (기본: ~/AI)
#   WSL_BACKEND_DIR — WSL 안 backend 디렉토리 (기본: ~/backend)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)
$RepoRoot   = (Get-Location).Path
$ScriptDir  = $PSScriptRoot
$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "http://localhost:$($env:API_HOST_PORT)"

$WslAiDir      = if ($env:WSL_AI_DIR)      { $env:WSL_AI_DIR }      else { '~/AI' }
$WslBackendDir = if ($env:WSL_BACKEND_DIR) { $env:WSL_BACKEND_DIR } else { '~/backend' }

# Google Drive IDs
$WorkerGpuAllGdriveId = "16JjxvyzwAThek2sITQXI6WDFaHAuZX7g"
$AiModelsV2GdriveId   = "1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA"

$TarFileWin   = Join-Path $ScriptDir "worker-gpu-all.tar.gz"
$ModelFileWin = Join-Path $ScriptDir "ai-models-v2.tar.gz"
$ScriptDirWsl = (wsl wslpath -u "$ScriptDir").Trim()
$RepoRootWsl  = (wsl wslpath -u "$RepoRoot").Trim()
$TarFileWsl   = "$ScriptDirWsl/worker-gpu-all.tar.gz"
$ModelFileWsl = "$ScriptDirWsl/ai-models-v2.tar.gz"

Write-Host "==============================================="
Write-Host "  P&ID Worker — WSL mode 부팅"
Write-Host "  RepoRoot        = $RepoRoot"
Write-Host "  docker_exec     = $ScriptDir"
Write-Host "  WSL AI dir      = $WslAiDir"
Write-Host "  WSL backend dir = $WslBackendDir"
Write-Host "==============================================="

# ─────────────────────────────────────────────────
# 1) docker_exec/ 안 tar.gz 검사 + 없으면 자동 다운
# ─────────────────────────────────────────────────
function Ensure-TarFile {
    param([string]$WinPath, [string]$WslPath, [string]$GdriveId, [string]$Label)
    if (Test-Path $WinPath) {
        $sz = [Math]::Round((Get-Item $WinPath).Length / 1GB, 2)
        Write-Host "  ✓ $Label 존재 ($sz GB)" -ForegroundColor Green
        return
    }
    Write-Host "  ⚠ $Label 없음 — WSL 안에서 gdown 으로 다운로드..." -ForegroundColor Yellow
    wsl bash -c @"
if ! command -v gdown >/dev/null 2>&1; then
  pip install --quiet gdown 2>/dev/null || pip3 install --quiet gdown 2>/dev/null || {
    echo 'gdown 설치 실패'; exit 1
  }
fi
gdown 'https://drive.google.com/uc?id=$GdriveId' -O '$WslPath'
"@
    if (-not (Test-Path $WinPath)) {
        Write-Host "  ✗ $Label 다운로드 실패. 수동: https://drive.google.com/file/d/$GdriveId/view" -ForegroundColor Red
        exit 1
    }
    $sz = [Math]::Round((Get-Item $WinPath).Length / 1GB, 2)
    Write-Host "  ✓ $Label 다운로드 완료 ($sz GB)" -ForegroundColor Green
}

Write-Host ""
Write-Host "── 1/6. tar.gz 검사 ──" -ForegroundColor Cyan
Ensure-TarFile $TarFileWin   $TarFileWsl   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFileWin $ModelFileWsl $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

# ─────────────────────────────────────────────────
# 2) Windows AI/, backend/ → WSL rsync 동기화
# ─────────────────────────────────────────────────
Write-Host ""
Write-Host "── 2/6. 코드 동기화 (Windows → WSL) ──" -ForegroundColor Cyan

$excludes = "--exclude=.git --exclude=__pycache__ --exclude=*.pyc --exclude=node_modules " +
            "--exclude=.venv --exclude=runs --exclude=_eval_out --exclude=pipeline.bak.* " +
            "--exclude=pipeline.broken-attempt --exclude=.idea --exclude=.vscode"

Write-Host "  AI/ → ${WslAiDir}/" -ForegroundColor Gray
wsl bash -c "mkdir -p $WslAiDir && rsync -a --delete $excludes '$RepoRootWsl/AI/' '$WslAiDir/'"
if ($LASTEXITCODE -ne 0) { Write-Host "  ✗ AI 동기화 실패"; exit 1 }

Write-Host "  backend/ → ${WslBackendDir}/" -ForegroundColor Gray
wsl bash -c "mkdir -p $WslBackendDir && rsync -a --delete $excludes '$RepoRootWsl/backend/' '$WslBackendDir/'"
if ($LASTEXITCODE -ne 0) { Write-Host "  ✗ backend 동기화 실패"; exit 1 }

# ─────────────────────────────────────────────────
# 3) 모델 풀기 (WSL ~/AI 안에)
# ─────────────────────────────────────────────────
Write-Host ""
Write-Host "── 3/6. 모델 풀기 → ${WslAiDir}/models/ ──" -ForegroundColor Cyan
wsl bash -c "tar -xzf '$ModelFileWsl' -C '$WslAiDir/' && ls '$WslAiDir/models/' | wc -l | xargs echo '  모델 파일:'"

# ─────────────────────────────────────────────────
# 4) WSL docker load
# ─────────────────────────────────────────────────
Write-Host ""
Write-Host "── 4/6. WSL docker load (worker-gpu-all.tar.gz) ──" -ForegroundColor Cyan
wsl bash -c "gunzip -c '$TarFileWsl' | docker load 2>&1 | tail -10"

# ─────────────────────────────────────────────────
# 5) GPU 검출 + WSL ~/backend 에서 compose up
# ─────────────────────────────────────────────────
Write-Host ""
Write-Host "── 5/6. GPU 검출 + docker compose up ──" -ForegroundColor Cyan

# GPU 검출 (WSL daemon)
$gpuAvailable = $false
$dockerInfo = wsl docker info 2>&1 | Out-String
if ($dockerInfo -match "Runtimes:.*nvidia") {
    # nvidia container runtime 등록은 됐는지 → 실제 GPU 잡히는지도 검사
    $gpuTest = wsl bash -c "docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi -L 2>/dev/null | head -1" 2>&1
    if ($gpuTest -match "GPU \d:") {
        $gpuAvailable = $true
        Write-Host "  ✓ GPU 인식: $($gpuTest -replace 'GPU 0: ','')" -ForegroundColor Green
    }
}

if ($gpuAvailable) {
    Write-Host "  → GPU mode: engines.yml + 5 worker" -ForegroundColor Green
    wsl bash -c @"
cd $WslBackendDir
docker compose -f docker-compose.yml -f docker-compose.gpu.yml -f docker-compose.engines.yml up -d 2>&1
"@
} else {
    Write-Host "  ⚠ GPU 미인식 → CPU fallback 모드 (느림, 옛 worker 가 모든 engine 큐 처리)" -ForegroundColor Yellow
    wsl bash -c @"
cd $WslBackendDir
docker compose -f docker-compose.yml -f docker-compose.cpu-fallback.yml up -d 2>&1
"@
}

# Health 폴링 (60초)
Write-Host ""
Write-Host "[wait] Backend health 대기 (최대 60초)..." -ForegroundColor Yellow
$ready = $false
for ($i = 1; $i -le 60; $i++) {
    try {
        $r = Invoke-WebRequest "http://127.0.0.1:$($env:API_HOST_PORT)/api/v1/health" -TimeoutSec 1 -ErrorAction Stop
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch {}
    Start-Sleep -Seconds 1
}
if ($ready) { Write-Host "  ✓ Backend ready" -ForegroundColor Green }
else        { Write-Host "  ⚠ Backend 응답 없음 — frontend 는 진행" -ForegroundColor Yellow }

# ─────────────────────────────────────────────────
# 6) Frontend (Windows WPF)
# ─────────────────────────────────────────────────
Write-Host ""
Write-Host "── 6/6. Frontend (Windows WPF) ──" -ForegroundColor Cyan
$frontend = Start-Process "dotnet" -ArgumentList "run --project frontend/frontend.csproj" -PassThru
$frontend.Id | Out-File -Encoding ascii ".frontend.pid"
Write-Host "  Frontend PID: $($frontend.Id)" -ForegroundColor Cyan

Write-Host ""
Write-Host "==============================================="
Write-Host "  ✅ 완료" -ForegroundColor Green
Write-Host "==============================================="
Write-Host "  API:    http://localhost:$($env:API_HOST_PORT)/docs"
Write-Host "  Flower: http://localhost:$($env:FLOWER_HOST_PORT)"
Write-Host "  종료:   .\docker_exec\stop-all-wsl.ps1  (또는 run.bat 6)"
