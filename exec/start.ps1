# start.ps1 — AI/, backend/ 를 WSL 홈으로 복사 후 docker compose up -d.
# GPU 자동 검출: nvidia-smi + docker nvidia runtime 둘 다 인식 시 engines.yml,
# 아니면 cpu-fallback.yml.

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

# repo 루트 = 본 스크립트의 상위 디렉토리
Set-Location (Split-Path -Parent $PSScriptRoot)
$RepoRoot = (Get-Location).Path

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }
if ([string]::IsNullOrWhiteSpace($env:WSL_AI_DIR))       { $env:WSL_AI_DIR = "~/AI" }
if ([string]::IsNullOrWhiteSpace($env:WSL_BACKEND_DIR))  { $env:WSL_BACKEND_DIR = "~/backend" }

$AiDir      = Join-Path $RepoRoot "AI"
$BackendDir = Join-Path $RepoRoot "backend"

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
    if ($LASTEXITCODE -ne 0) { throw "wsl bash 실패 (exit $LASTEXITCODE)" }
}

function Set-Step {
    param([int]$Step, [string]$Label)
    $pct = [int]((($Step - 1) / 3) * 100)
    Write-Progress -Id 0 -Activity "P&ID Backend 부팅" -Status "$Step/3 — $Label" -PercentComplete $pct
}

# ----- 사전 점검 -----
if (-not (Test-Path $AiDir))      { throw "AI/ 디렉토리 없음: $AiDir" }
if (-not (Test-Path $BackendDir)) { throw "backend/ 디렉토리 없음: $BackendDir" }
if (-not (Get-Command wsl -ErrorAction SilentlyContinue)) { throw "wsl 미설치 — 'wsl --install' 로 설치" }

$aiWin      = ConvertTo-WslPath $AiDir
$backendWin = ConvertTo-WslPath $BackendDir

# ----- [1/3] WSL 홈으로 동기화 -----
Set-Step 1 "AI/, backend/ → WSL 홈"
Write-Host "[1/3] AI/, backend/ → WSL 홈 동기화..." -ForegroundColor Cyan
Write-Host "      AI      : $aiWin → $($env:WSL_AI_DIR)" -ForegroundColor Gray
Write-Host "      backend : $backendWin → $($env:WSL_BACKEND_DIR)" -ForegroundColor Gray

Invoke-WslBash @"
set -e
AI_DST=$($env:WSL_AI_DIR)
BE_DST=$($env:WSL_BACKEND_DIR)
mkdir -p "`$(dirname "`$AI_DST")" "`$(dirname "`$BE_DST")"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --delete '$aiWin/'      "`$AI_DST/"
  rsync -a --delete '$backendWin/' "`$BE_DST/"
else
  rm -rf "`$AI_DST" "`$BE_DST"
  cp -r '$aiWin'      "`$AI_DST"
  cp -r '$backendWin' "`$BE_DST"
fi
"@
Write-Host "  ✓ 동기화 완료" -ForegroundColor Green

# ----- [2/3] GPU 검출 -----
Set-Step 2 "GPU 검출"
Write-Host "[2/3] GPU 검출..." -ForegroundColor Cyan

$prevPref = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$dockerInfo = (& docker info 2>&1 | Out-String)
$ErrorActionPreference = $prevPref

$hasDockerNvidia  = $dockerInfo -match "nvidia"
$hasHostNvidiaSmi = $null -ne (Get-Command nvidia-smi -ErrorAction SilentlyContinue)
$gpuAvailable     = $hasDockerNvidia -and $hasHostNvidiaSmi

if ($gpuAvailable) {
    Write-Host "  ✓ GPU 인식 → engines.yml (5 GPU worker)" -ForegroundColor Green
    $overrideFile = "docker-compose.engines.yml"
} else {
    Write-Host "  ⚠ GPU 미감지 → cpu-fallback.yml (CPU worker 1개)" -ForegroundColor Yellow
    $overrideFile = "docker-compose.cpu-fallback.yml"
}

# ----- [3/3] docker compose up -d -----
Set-Step 3 "docker compose up -d"
Write-Host "[3/3] docker compose up -d ($overrideFile)..." -ForegroundColor Cyan

Invoke-WslBash @"
set -e
cd $($env:WSL_BACKEND_DIR)
if [ ! -f .env ] && [ -f .env.example ]; then cp .env.example .env; fi
export API_HOST_PORT=$($env:API_HOST_PORT)
export FLOWER_HOST_PORT=$($env:FLOWER_HOST_PORT)
docker compose -f docker-compose.yml -f $overrideFile up -d
running=`$(docker compose -f docker-compose.yml -f $overrideFile ps --services --filter status=running 2>/dev/null | grep '^worker' || true)
if [ -n "`$running" ]; then
  echo "  → worker restart (새 코드 적용): `$running"
  docker compose -f docker-compose.yml -f $overrideFile restart `$running
fi
"@

Write-Progress -Id 0 -Activity "P&ID Backend 부팅" -Completed
Write-Host ""
Write-Host "✅ Backend ready." -ForegroundColor Green
Write-Host "   API     : http://localhost:$($env:API_HOST_PORT)/api/v1/health" -ForegroundColor Gray
Write-Host "   Swagger : http://localhost:$($env:API_HOST_PORT)/docs" -ForegroundColor Gray
Write-Host "   Flower  : http://localhost:$($env:FLOWER_HOST_PORT)" -ForegroundColor Gray
