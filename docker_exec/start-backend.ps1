# start-backend.ps1 — Windows-native Docker mode, backend 만 (frontend X).
# 동작은 start-all.ps1 의 1~4 단계와 동일, frontend 생략.

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)
$RepoRoot  = (Get-Location).Path
$ScriptDir = $PSScriptRoot
$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }

$WorkerGpuAllGdriveId = "16JjxvyzwAThek2sITQXI6WDFaHAuZX7g"
$AiModelsV2GdriveId   = "1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA"

$TarFile   = Join-Path $ScriptDir "worker-gpu-all.tar.gz"
$ModelFile = Join-Path $ScriptDir "ai-models-v2.tar.gz"
$AiDir     = Join-Path $RepoRoot "AI"

function ConvertTo-WslPath([string]$winPath) {
    if ($winPath -match '^([A-Za-z]):[\\/]?(.*)$') {
        $drive = $matches[1].ToLower()
        $rest  = $matches[2] -replace '\\', '/'
        if ($rest) { return "/mnt/$drive/$rest" } else { return "/mnt/$drive" }
    }
    return ($winPath -replace '\\', '/')
}

function Invoke-WslBash([string]$script) {
    $lf = $script -replace "`r`n", "`n"
    wsl bash -c $lf
}

function Ensure-TarFile {
    param([string]$Path, [string]$GdriveId, [string]$Label)
    if (Test-Path $Path) { return }
    Write-Host "  ⚠ $Label 없음 — WSL gdown 다운로드..." -ForegroundColor Yellow
    $pathWsl = ConvertTo-WslPath $Path
    Invoke-WslBash @"
if ! command -v gdown >/dev/null 2>&1; then
  pip install --quiet gdown 2>/dev/null || pip3 install --quiet gdown 2>/dev/null || { echo 'gdown 실패'; exit 1; }
fi
gdown 'https://drive.google.com/uc?id=$GdriveId' -O '$pathWsl'
"@
    if (-not (Test-Path $Path)) {
        Write-Host "  ✗ $Label 다운 실패: https://drive.google.com/file/d/$GdriveId/view" -ForegroundColor Red
        exit 1
    }
}

Write-Host "[1/4] tar.gz 검사..." -ForegroundColor Cyan
Ensure-TarFile $TarFile   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFile $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

Write-Host "[2/4] AI 모델 풀기 → $AiDir" -ForegroundColor Cyan
if (-not (Test-Path $AiDir)) { New-Item -ItemType Directory -Path $AiDir | Out-Null }
tar -xzf $ModelFile -C $AiDir

Write-Host "[3/4] docker load..." -ForegroundColor Cyan
docker load -i $TarFile

Write-Host "[4/4] GPU 검출 + docker compose up..." -ForegroundColor Cyan
if (-not (Test-Path "backend/.env")) { Copy-Item "backend/.env.example" "backend/.env" }

# GPU 검출
$gpuAvailable = $false
$dockerInfo = docker info 2>&1 | Out-String
if ($dockerInfo -match "Runtimes:.*nvidia") {
    $gpuTest = docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi -L 2>$null
    if ($gpuTest -match "GPU \d:") { $gpuAvailable = $true }
}

if ($gpuAvailable) {
    Write-Host "  ✓ GPU mode: engines.yml" -ForegroundColor Green
    docker compose -f backend/docker-compose.yml `
                   -f backend/docker-compose.gpu.yml `
                   -f backend/docker-compose.engines.yml `
                   up -d
} else {
    Write-Host "  ⚠ CPU fallback (GPU 미인식)" -ForegroundColor Yellow
    docker compose -f backend/docker-compose.yml `
                   -f backend/docker-compose.cpu-fallback.yml `
                   up -d
}

Write-Host ""
Write-Host "✅ Backend ready. API: http://localhost:$($env:API_HOST_PORT)" -ForegroundColor Green
