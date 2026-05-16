# start-all.ps1 — Windows-native Docker Desktop mode 통합 부팅.
#
# 흐름:
#   1) docker_exec/ 안 tar.gz 검사 (없으면 Google Drive 자동 다운로드)
#   2) ai-models-v2.tar.gz → Windows AI/models/ 에 풀기 (tar.exe)
#   3) worker-gpu-all.tar.gz → docker load (Windows daemon)
#   4) docker compose up (backend/ + gpu.yml + engines.yml)
#   5) Frontend (Windows WPF)
#
# 사용:
#   .\start-all.ps1
#
# WSL 모드를 원하면: .\start-all-wsl.ps1
# (gdown 다운로드는 WSL 안에서 — Docker Desktop WSL2 backend 가정)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)
$RepoRoot  = (Get-Location).Path
$ScriptDir = $PSScriptRoot
$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "http://localhost:$($env:API_HOST_PORT)"

$WorkerGpuAllGdriveId = "16JjxvyzwAThek2sITQXI6WDFaHAuZX7g"
$AiModelsV2GdriveId   = "1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA"

$TarFile   = Join-Path $ScriptDir "worker-gpu-all.tar.gz"
$ModelFile = Join-Path $ScriptDir "ai-models-v2.tar.gz"
$AiDir     = Join-Path $RepoRoot "AI"

Write-Host "==============================================="
Write-Host "  P&ID Worker — Windows Docker mode"
Write-Host "  RepoRoot    = $RepoRoot"
Write-Host "  docker_exec = $ScriptDir"
Write-Host "  AI dir      = $AiDir"
Write-Host "==============================================="

# ── 1) docker_exec/ 안 tar.gz 검사 + 자동 다운 (WSL gdown 사용) ─
function Ensure-TarFile {
    param([string]$Path, [string]$GdriveId, [string]$Label)
    if (Test-Path $Path) {
        $sz = [Math]::Round((Get-Item $Path).Length / 1GB, 2)
        Write-Host "  ✓ $Label 존재 ($sz GB)" -ForegroundColor Green
        return
    }
    Write-Host "  ⚠ $Label 없음 — WSL gdown 으로 다운로드..." -ForegroundColor Yellow
    $pathWsl = (wsl wslpath -u "$Path").Trim()
    wsl bash -c @"
if ! command -v gdown >/dev/null 2>&1; then
  pip install --quiet gdown 2>/dev/null || pip3 install --quiet gdown 2>/dev/null || { echo 'gdown 실패'; exit 1; }
fi
gdown 'https://drive.google.com/uc?id=$GdriveId' -O '$pathWsl'
"@
    if (-not (Test-Path $Path)) {
        Write-Host "  ✗ $Label 다운 실패. 수동: https://drive.google.com/file/d/$GdriveId/view" -ForegroundColor Red
        exit 1
    }
    $sz = [Math]::Round((Get-Item $Path).Length / 1GB, 2)
    Write-Host "  ✓ $Label 다운 완료 ($sz GB)" -ForegroundColor Green
}

Write-Host ""
Write-Host "── 1/5. tar.gz 검사 ──" -ForegroundColor Cyan
Ensure-TarFile $TarFile   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFile $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

# ── 2) ai-models 풀기 → AI/models/ ──────────────
Write-Host ""
Write-Host "── 2/5. AI 모델 풀기 → $AiDir ──" -ForegroundColor Cyan
if (-not (Test-Path $AiDir)) { New-Item -ItemType Directory -Path $AiDir | Out-Null }
tar -xzf $ModelFile -C $AiDir
$modelCount = (Get-ChildItem -Path "$AiDir\models" -Filter *.pt -ErrorAction SilentlyContinue).Count
Write-Host "  모델: $modelCount 개" -ForegroundColor Green

# ── 3) docker load (Windows daemon) ────────────
Write-Host ""
Write-Host "── 3/5. docker load ──" -ForegroundColor Cyan
docker load -i $TarFile
docker images | Select-String "worker-gpu" | ForEach-Object { Write-Host "    $_" -ForegroundColor Gray }

# ── 4) docker compose up (Windows Docker, engines.yml) ─
Write-Host ""
Write-Host "── 4/5. docker compose up (engines.yml 포함) ──" -ForegroundColor Cyan
if (-not (Test-Path "backend/.env")) {
    Copy-Item "backend/.env.example" "backend/.env"
    Write-Host "  [setup] backend/.env 생성 (from .env.example)" -ForegroundColor Yellow
}
docker compose -f backend/docker-compose.yml `
               -f backend/docker-compose.gpu.yml `
               -f backend/docker-compose.engines.yml `
               up -d
if ($LASTEXITCODE -ne 0) {
    Write-Host "  ⚠ engines.yml 실패 — 옛 단일 worker 로 fallback" -ForegroundColor Yellow
    docker compose -f backend/docker-compose.yml up -d
}

# Health 폴링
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

# ── 5) Frontend (Windows WPF) ──────────────────
Write-Host ""
Write-Host "── 5/5. Frontend (Windows WPF) ──" -ForegroundColor Cyan
$frontend = Start-Process "dotnet" -ArgumentList "run --project frontend/frontend.csproj" -PassThru
$frontend.Id | Out-File -Encoding ascii ".frontend.pid"
Write-Host "  Frontend PID: $($frontend.Id)" -ForegroundColor Cyan

Write-Host ""
Write-Host "==============================================="
Write-Host "  ✅ 완료" -ForegroundColor Green
Write-Host "==============================================="
Write-Host "  API:    http://localhost:$($env:API_HOST_PORT)/docs"
Write-Host "  Flower: http://localhost:$($env:FLOWER_HOST_PORT)"
Write-Host "  종료:   .\docker_exec\stop-all.ps1  (또는 run.bat 2)"
