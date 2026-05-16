# start-backend-wsl.ps1 — WSL mode backend 만 (frontend X).
# 동작은 start-all-wsl.ps1 의 1~5 단계와 동일, frontend 부분 생략.

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)
$RepoRoot  = (Get-Location).Path
$ScriptDir = $PSScriptRoot
$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }

$WslAiDir      = if ($env:WSL_AI_DIR)      { $env:WSL_AI_DIR }      else { '~/AI' }
$WslBackendDir = if ($env:WSL_BACKEND_DIR) { $env:WSL_BACKEND_DIR } else { '~/backend' }

$WorkerGpuAllGdriveId = "16JjxvyzwAThek2sITQXI6WDFaHAuZX7g"
$AiModelsV2GdriveId   = "1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA"

$TarFileWin   = Join-Path $ScriptDir "worker-gpu-all.tar.gz"
$ModelFileWin = Join-Path $ScriptDir "ai-models-v2.tar.gz"
$ScriptDirWsl = (wsl wslpath -u "$ScriptDir").Trim()
$RepoRootWsl  = (wsl wslpath -u "$RepoRoot").Trim()
$TarFileWsl   = "$ScriptDirWsl/worker-gpu-all.tar.gz"
$ModelFileWsl = "$ScriptDirWsl/ai-models-v2.tar.gz"

function Ensure-TarFile {
    param([string]$WinPath, [string]$WslPath, [string]$GdriveId, [string]$Label)
    if (Test-Path $WinPath) { return }
    Write-Host "  ⚠ $Label 없음 — WSL gdown 다운로드..." -ForegroundColor Yellow
    wsl bash -c @"
if ! command -v gdown >/dev/null 2>&1; then
  pip install --quiet gdown 2>/dev/null || pip3 install --quiet gdown 2>/dev/null || { echo 'gdown 실패'; exit 1; }
fi
gdown 'https://drive.google.com/uc?id=$GdriveId' -O '$WslPath'
"@
    if (-not (Test-Path $WinPath)) {
        Write-Host "  ✗ 다운로드 실패: https://drive.google.com/file/d/$GdriveId/view" -ForegroundColor Red
        exit 1
    }
}

Write-Host "[1/5] tar.gz 검사..." -ForegroundColor Cyan
Ensure-TarFile $TarFileWin   $TarFileWsl   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFileWin $ModelFileWsl $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

$excludes = "--exclude=.git --exclude=__pycache__ --exclude=*.pyc --exclude=node_modules " +
            "--exclude=.venv --exclude=runs --exclude=_eval_out --exclude=pipeline.bak.* " +
            "--exclude=pipeline.broken-attempt --exclude=.idea --exclude=.vscode"

Write-Host "[2/5] AI/ → ${WslAiDir}/" -ForegroundColor Cyan
wsl bash -c "mkdir -p $WslAiDir && rsync -a --delete $excludes '$RepoRootWsl/AI/' '$WslAiDir/'"

Write-Host "[2/5] backend/ → ${WslBackendDir}/" -ForegroundColor Cyan
wsl bash -c "mkdir -p $WslBackendDir && rsync -a --delete $excludes '$RepoRootWsl/backend/' '$WslBackendDir/'"

Write-Host "[3/5] 모델 풀기..." -ForegroundColor Cyan
wsl bash -c "tar -xzf '$ModelFileWsl' -C '$WslAiDir/'"

Write-Host "[4/5] docker load..." -ForegroundColor Cyan
wsl bash -c "gunzip -c '$TarFileWsl' | docker load 2>&1 | tail -5"

Write-Host "[5/5] GPU 검출 + docker compose up..." -ForegroundColor Cyan

# GPU 검출
$gpuAvailable = $false
$dockerInfo = wsl docker info 2>&1 | Out-String
if ($dockerInfo -match "Runtimes:.*nvidia") {
    $gpuTest = wsl bash -c "docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi -L 2>/dev/null | head -1" 2>&1
    if ($gpuTest -match "GPU \d:") { $gpuAvailable = $true }
}

if ($gpuAvailable) {
    Write-Host "  ✓ GPU mode: engines.yml" -ForegroundColor Green
    wsl bash -c @"
cd $WslBackendDir
docker compose -f docker-compose.yml -f docker-compose.gpu.yml -f docker-compose.engines.yml up -d 2>&1
"@
} else {
    Write-Host "  ⚠ CPU fallback 모드 (GPU 미인식)" -ForegroundColor Yellow
    wsl bash -c @"
cd $WslBackendDir
docker compose -f docker-compose.yml -f docker-compose.cpu-fallback.yml up -d 2>&1
"@
}

Write-Host ""
Write-Host "✅ Backend ready. API: http://localhost:$($env:API_HOST_PORT)" -ForegroundColor Green
