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
# 127.0.0.1 명시 — Windows 'localhost' 는 IPv6 ::1 우선 해석, Docker Desktop 포트포워딩은
# IPv4 만 바인딩이라 ::1 시도가 timeout 으로 hang (frontend 로그인 15s 후 "요청 시간 초과").
$env:PID_API_BASE_URL = "http://127.0.0.1:$($env:API_HOST_PORT)"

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

function Set-Step {
    param([int]$Step, [string]$Label)
    $pct = [int]((($Step - 1) / 5) * 100)
    Write-Progress -Id 0 -Activity "P&ID Worker 부팅" -Status "$Step/5 — $Label" -PercentComplete $pct
}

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
    $pathWsl = ConvertTo-WslPath $Path
    Invoke-WslBash @"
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

Set-Step 1 "tar.gz 검사"
Write-Host ""
Write-Host "── 1/5. tar.gz 검사 ──" -ForegroundColor Cyan
Ensure-TarFile $TarFile   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFile $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

# ── 2) ai-models 풀기 → AI/models/ ──────────────
Set-Step 2 "AI 모델 풀기"
Write-Host ""
Write-Host "── 2/5. AI 모델 풀기 → $AiDir ──" -ForegroundColor Cyan
if (-not (Test-Path $AiDir)) { New-Item -ItemType Directory -Path $AiDir | Out-Null }

# Hash sentinel — tar.gz SHA256 일치 + models/ 존재면 재추출 skip (15~30s 절약).
# 강제 재추출은 sentinel 파일 삭제 (docker_exec/ai-models-v2.tar.gz.sha256) 후 재실행.
$sentinelFile = Join-Path $ScriptDir "ai-models-v2.tar.gz.sha256"
Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제" -Status "SHA256 hash 계산 중..." -PercentComplete 0
$expectedHash = (Get-FileHash $ModelFile -Algorithm SHA256).Hash.ToLower()
$existingHash = if (Test-Path $sentinelFile) { (Get-Content $sentinelFile -Raw).Trim().ToLower() } else { "" }
$modelsExist  = Test-Path "$AiDir\models"

if (($expectedHash -eq $existingHash) -and $modelsExist) {
    Write-Progress -Id 3 -Activity "tar 압축 해제" -Completed
    $modelCount = (Get-ChildItem -Path "$AiDir\models" -Filter *.pt -ErrorAction SilentlyContinue).Count
    Write-Host "  ✓ tar.gz hash 변경 없음 + models/ 존재 — 추출 skip (모델 .pt: $modelCount 개)" -ForegroundColor Green
} else {
    # tar.gz 엔트리 수 사전 카운트 (정확한 % 표시용; 큰 파일이면 수 초 소요)
    Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제" -Status "엔트리 카운트 중..." -PercentComplete 0
    $totalEntries = (& tar -tzf $ModelFile 2>$null | Measure-Object).Count

    $extractJob = Start-Job -ScriptBlock {
        param($Tar, $Dir)
        & tar -xzvf $Tar -C $Dir 2>&1
        if ($LASTEXITCODE -ne 0) { throw "tar exited $LASTEXITCODE" }
    } -ArgumentList $ModelFile, $AiDir

    $extracted = 0
    $startedAt = Get-Date
    while ($extractJob.State -eq 'Running') {
        foreach ($line in (Receive-Job $extractJob)) {
            if ("$line".Trim()) { $extracted++ }
        }
        $elapsed = [int]((Get-Date) - $startedAt).TotalSeconds
        $pct = if ($totalEntries -gt 0) {
            [int](([Math]::Min($extracted, $totalEntries) / $totalEntries) * 100)
        } else { 0 }
        Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제 ($totalEntries entries)" `
            -Status "${elapsed}s — $extracted / $totalEntries 파일" `
            -PercentComplete $pct
        Start-Sleep -Milliseconds 200
    }
    foreach ($line in (Receive-Job $extractJob)) {
        if ("$line".Trim()) { $extracted++ }
    }
    $extractFailed = ($extractJob.State -eq 'Failed')
    Remove-Job $extractJob -Force | Out-Null
    Write-Progress -Id 3 -Activity "tar 압축 해제" -Completed
    if ($extractFailed) {
        Write-Host "  ✗ tar 압축 해제 실패" -ForegroundColor Red
        exit 1
    }
    # 추출 성공 → sentinel 갱신 (다음 부팅에 skip)
    $expectedHash | Out-File -Encoding ascii $sentinelFile

    $modelCount = (Get-ChildItem -Path "$AiDir\models" -Filter *.pt -ErrorAction SilentlyContinue).Count
    Write-Host "  총 $extracted 엔트리 / 모델(.pt): $modelCount 개" -ForegroundColor Green
}

# ── 3) docker load (Windows daemon) ────────────
Set-Step 3 "docker load"
Write-Host ""
Write-Host "── 3/5. docker load ──" -ForegroundColor Cyan
$tarSizeGB = [Math]::Round((Get-Item $TarFile).Length / 1GB, 2)
$loadJob = Start-Job -ScriptBlock {
    param($Tar)
    & docker load -i $Tar 2>&1
} -ArgumentList $TarFile

$layerCount = 0
$loadedImages = New-Object System.Collections.ArrayList
$startedAt = Get-Date
$spinChars = '|','/','-','\'
$spinIdx = 0
while ($loadJob.State -eq 'Running') {
    foreach ($line in (Receive-Job $loadJob)) {
        $s = "$line"
        if ($s -match 'Loading layer')              { $layerCount++ }
        elseif ($s -match '^Loaded image:\s*(.+)$') { [void]$loadedImages.Add($matches[1].Trim()) }
    }
    $elapsed = [int]((Get-Date) - $startedAt).TotalSeconds
    $spin = $spinChars[$spinIdx % 4]
    Write-Progress -Id 2 -ParentId 0 -Activity "docker load ($tarSizeGB GB)" `
        -Status "$spin ${elapsed}s — 레이어 $layerCount 로드, 이미지 $($loadedImages.Count) 완료"
    $spinIdx++
    Start-Sleep -Milliseconds 300
}
foreach ($line in (Receive-Job $loadJob)) {
    if ("$line" -match '^Loaded image:\s*(.+)$') { [void]$loadedImages.Add($matches[1].Trim()) }
}
$loadFailed = ($loadJob.State -eq 'Failed')
Remove-Job $loadJob -Force | Out-Null
Write-Progress -Id 2 -Activity "docker load" -Completed
if ($loadFailed) {
    Write-Host "  ✗ docker load 실패 — Docker Desktop 데몬 상태 확인" -ForegroundColor Red
    exit 1
}
foreach ($img in $loadedImages) { Write-Host "    Loaded: $img" -ForegroundColor Gray }
docker images | Select-String "worker-gpu" | ForEach-Object { Write-Host "    $_" -ForegroundColor Gray }

# ── 4) GPU 검출 + docker compose up ────────────
Set-Step 4 "GPU 검출 + docker compose up"
Write-Host ""
Write-Host "── 4/5. GPU 검출 + docker compose up ──" -ForegroundColor Cyan
if (-not (Test-Path "backend/.env")) {
    Copy-Item "backend/.env.example" "backend/.env"
    Write-Host "  [setup] backend/.env 생성 (from .env.example)" -ForegroundColor Yellow
}

# GPU 검출 — cuda 베이스 이미지 새로 pull 받지 않도록 host 측만 체크
# (실 passthrough 검증은 compose up 단계에서 자연스럽게 surface 됨)
$gpuAvailable = $false
$prevPref = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$dockerInfo = (& docker info 2>&1 | Out-String)
$ErrorActionPreference = $prevPref
$hasDockerNvidia = $dockerInfo -match "nvidia"
$hasHostNvidiaSmi = $null -ne (Get-Command nvidia-smi -ErrorAction SilentlyContinue)
if ($hasDockerNvidia -and $hasHostNvidiaSmi) {
    $gpuAvailable = $true
    Write-Host "  ✓ GPU 인식 (host nvidia-smi + docker nvidia runtime)" -ForegroundColor Green
} elseif ($hasDockerNvidia) {
    Write-Host "  ⚠ docker nvidia runtime 있으나 host nvidia-smi 없음 → CPU fallback" -ForegroundColor Yellow
} elseif ($hasHostNvidiaSmi) {
    Write-Host "  ⚠ host GPU 있으나 docker nvidia runtime 미설정 → CPU fallback" -ForegroundColor Yellow
} else {
    Write-Host "  ⚠ NVIDIA GPU/runtime 미감지 → CPU fallback" -ForegroundColor Yellow
}

if ($gpuAvailable) {
    Write-Host "  → GPU mode: engines.yml + 5 worker" -ForegroundColor Green
    $composeArgs = @(
        "-f", "backend/docker-compose.yml",
        "-f", "backend/docker-compose.gpu.yml",
        "-f", "backend/docker-compose.engines.yml"
    )
} else {
    Write-Host "  ⚠ GPU 미인식 → CPU fallback (옛 worker 가 모든 engine 큐 처리, 느림)" -ForegroundColor Yellow
    $composeArgs = @(
        "-f", "backend/docker-compose.yml",
        "-f", "backend/docker-compose.cpu-fallback.yml"
    )
}
& docker compose @composeArgs up -d

# 코드 새 버전 적용 — bind mount 로 host 의 backend/api/ 가 /app 에 노출돼도
# Celery worker 는 이미 import 한 모듈을 메모리에 들고 도니까 명시적 restart 필요.
# (uvicorn --reload 가 켜진 api 컨테이너는 자동 갱신, worker 만 대상)
$runningWorkers = (& docker compose @composeArgs ps --services --filter "status=running" 2>$null) |
    Where-Object { $_ -match "^worker" }
if ($runningWorkers) {
    Write-Host "  → worker restart (새 코드 적용): $($runningWorkers -join ', ')" -ForegroundColor Cyan
    & docker compose @composeArgs restart @runningWorkers
}

# Health 폴링
Write-Host ""
Write-Host "[wait] Backend health 대기 (최대 60초)..." -ForegroundColor Yellow
$ready = $false
for ($i = 1; $i -le 60; $i++) {
    Write-Progress -Id 1 -ParentId 0 -Activity "Backend health 대기" `
        -Status "$i/60s — http://127.0.0.1:$($env:API_HOST_PORT)/api/v1/health" `
        -PercentComplete ([int](($i / 60) * 100))
    try {
        # -UseBasicParsing: PS 5.1 의 IE 파서 의존 회피 (IE 미설치 환경에서 "Script Execution Risk" 경고 발생).
        $r = Invoke-WebRequest "http://127.0.0.1:$($env:API_HOST_PORT)/api/v1/health" -TimeoutSec 1 -UseBasicParsing -ErrorAction Stop
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch {}
    Start-Sleep -Seconds 1
}
Write-Progress -Id 1 -Activity "Backend health 대기" -Completed
if ($ready) { Write-Host "  ✓ Backend ready" -ForegroundColor Green }
else        { Write-Host "  ⚠ Backend 응답 없음 — frontend 는 진행" -ForegroundColor Yellow }

# ── 5) Frontend (Windows WPF) ──────────────────
Set-Step 5 "Frontend"
Write-Host ""
Write-Host "── 5/5. Frontend (Windows WPF) ──" -ForegroundColor Cyan
$frontend = Start-Process "dotnet" -ArgumentList "run --project frontend/frontend.csproj" -PassThru
$frontend.Id | Out-File -Encoding ascii ".frontend.pid"
Write-Host "  Frontend PID: $($frontend.Id)" -ForegroundColor Cyan

Write-Progress -Id 0 -Activity "P&ID Worker 부팅" -Completed
Write-Host ""
Write-Host "==============================================="
Write-Host "  ✅ 완료" -ForegroundColor Green
Write-Host "==============================================="
Write-Host "  API:    http://localhost:$($env:API_HOST_PORT)/docs"
Write-Host "  Flower: http://localhost:$($env:FLOWER_HOST_PORT)"
Write-Host "  종료:   .\docker_exec\stop-all.ps1  (또는 run.bat 2)"
