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

function Set-Step {
    param([int]$Step, [string]$Label)
    $pct = [int]((($Step - 1) / 4) * 100)
    Write-Progress -Id 0 -Activity "P&ID Backend 부팅" -Status "$Step/4 — $Label" -PercentComplete $pct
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

Set-Step 1 "tar.gz 검사"
Write-Host "[1/4] tar.gz 검사..." -ForegroundColor Cyan
Ensure-TarFile $TarFile   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFile $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

Set-Step 2 "AI 모델 풀기"
Write-Host "[2/4] AI 모델 풀기 → $AiDir" -ForegroundColor Cyan
if (-not (Test-Path $AiDir)) { New-Item -ItemType Directory -Path $AiDir | Out-Null }

# Hash sentinel — tar.gz SHA256 + models/ 존재면 추출 skip.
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
    $expectedHash | Out-File -Encoding ascii $sentinelFile
}

Set-Step 3 "docker load"
Write-Host "[3/4] docker load..." -ForegroundColor Cyan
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
    Write-Host "  ✗ docker load 실패" -ForegroundColor Red
    exit 1
}
foreach ($img in $loadedImages) { Write-Host "    Loaded: $img" -ForegroundColor Gray }

Set-Step 4 "GPU 검출 + docker compose up"
Write-Host "[4/4] GPU 검출 + docker compose up..." -ForegroundColor Cyan
if (-not (Test-Path "backend/.env")) { Copy-Item "backend/.env.example" "backend/.env" }

# GPU 검출 — cuda 베이스 이미지 새로 pull 안 받도록 host 측만 체크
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
} else {
    Write-Host "  ⚠ GPU/runtime 미감지 → CPU fallback" -ForegroundColor Yellow
}

if ($gpuAvailable) {
    $composeArgs = @(
        "-f", "backend/docker-compose.yml",
        "-f", "backend/docker-compose.gpu.yml",
        "-f", "backend/docker-compose.engines.yml"
    )
} else {
    $composeArgs = @(
        "-f", "backend/docker-compose.yml",
        "-f", "backend/docker-compose.cpu-fallback.yml"
    )
}
& docker compose @composeArgs up -d

# 코드 새 버전 적용 — Celery worker 가 import 한 모듈을 메모리에 들고 도니까
# bind mount 만으로는 새 코드가 안 잡힘 → 명시적 restart.
$runningWorkers = (& docker compose @composeArgs ps --services --filter "status=running" 2>$null) |
    Where-Object { $_ -match "^worker" }
if ($runningWorkers) {
    Write-Host "  → worker restart (새 코드 적용): $($runningWorkers -join ', ')" -ForegroundColor Cyan
    & docker compose @composeArgs restart @runningWorkers
}

Write-Progress -Id 0 -Activity "P&ID Backend 부팅" -Completed
Write-Host ""
Write-Host "✅ Backend ready. API: http://localhost:$($env:API_HOST_PORT)" -ForegroundColor Green
