# start-backend-wsl.ps1 — WSL mode backend 만 (frontend X).
# 동작은 start-all-wsl.ps1 의 1~5 단계와 동일, frontend 부분 생략.

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)
$RepoRoot  = (Get-Location).Path
$ScriptDir = $PSScriptRoot
$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }

$WslHome = (wsl bash -c 'echo $HOME').Trim()
if ([string]::IsNullOrWhiteSpace($WslHome)) { $WslHome = '/root' }
function Resolve-WslHome([string]$p) {
    if ($p.StartsWith('~/')) { return $WslHome + $p.Substring(1) }
    if ($p -eq '~')          { return $WslHome }
    return $p
}
$WslAiDir      = if ($env:WSL_AI_DIR)      { Resolve-WslHome $env:WSL_AI_DIR }      else { "$WslHome/AI" }
$WslBackendDir = if ($env:WSL_BACKEND_DIR) { Resolve-WslHome $env:WSL_BACKEND_DIR } else { "$WslHome/backend" }

$WorkerGpuAllGdriveId = "16JjxvyzwAThek2sITQXI6WDFaHAuZX7g"
$AiModelsV2GdriveId   = "1wY-SgmuYBbNMZrf3sx5aUHq_XayJp6EA"

$TarFileWin   = Join-Path $ScriptDir "worker-gpu-all.tar.gz"
$ModelFileWin = Join-Path $ScriptDir "ai-models-v2.tar.gz"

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
    Write-Progress -Id 0 -Activity "P&ID Backend 부팅 (WSL)" -Status "$Step/5 — $Label" -PercentComplete $pct
}

$ScriptDirWsl = ConvertTo-WslPath $ScriptDir
$RepoRootWsl  = ConvertTo-WslPath $RepoRoot
$TarFileWsl   = "$ScriptDirWsl/worker-gpu-all.tar.gz"
$ModelFileWsl = "$ScriptDirWsl/ai-models-v2.tar.gz"

function Ensure-TarFile {
    param([string]$WinPath, [string]$WslPath, [string]$GdriveId, [string]$Label)
    if (Test-Path $WinPath) { return }
    Write-Host "  ⚠ $Label 없음 — WSL gdown 다운로드..." -ForegroundColor Yellow
    Invoke-WslBash @"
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

Set-Step 1 "tar.gz 검사"
Write-Host "[1/5] tar.gz 검사..." -ForegroundColor Cyan
Ensure-TarFile $TarFileWin   $TarFileWsl   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFileWin $ModelFileWsl $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

# 각 PATTERN 을 single-quote 로 묶음 (defensive). 현재는 --exclude= 접두사 덕에
# bash 글로빙이 일치 파일을 못 찾아 literal 통과하지만, 누가 prefix 떼고 --include=*.pt
# 식으로 토큰을 추가하는 순간 wsl CWD glob 으로 깨질 수 있음. 미리 따옴표 처리.
$excludes = "--exclude='.git' --exclude='__pycache__' --exclude='*.pyc' --exclude='node_modules' " +
            "--exclude='.venv' --exclude='runs' --exclude='_eval_out' --exclude='pipeline.bak.*' " +
            "--exclude='pipeline.broken-attempt' --exclude='.idea' --exclude='.vscode' " +
            # backups: worker(root) 산출물이 호스트 root 소유로 노출돼 ssafy rsync 가 못 지움 → sync 실패.
            "--exclude='api/backups' " +
            # 옛 구조 잔존: WSL ~/AI/pipeline/*/pid_pipeline 안에 root __pycache__ → EACCES.
            "--exclude='pipeline/*/pid_pipeline' " +
            # AI/models/*.pt 는 별도 배포본(ai-models-v2.tar.gz) 을 step 3 에서 추출 → wipe 방지.
            "--exclude='models/*.pt'"

Set-Step 2 "코드 동기화 (Windows → WSL)"
Write-Host "[2/5] AI/ → ${WslAiDir}/" -ForegroundColor Cyan
wsl bash -c "mkdir -p $WslAiDir && rsync -a --delete $excludes '$RepoRootWsl/AI/' '$WslAiDir/'"

Write-Host "[2/5] backend/ → ${WslBackendDir}/" -ForegroundColor Cyan
wsl bash -c "mkdir -p $WslBackendDir && rsync -a --delete $excludes '$RepoRootWsl/backend/' '$WslBackendDir/'"

Set-Step 3 "AI 모델 풀기"
Write-Host "[3/5] 모델 풀기..." -ForegroundColor Cyan

# 파일별 sha256 manifest + 아카이브 sha256 둘 다 검증. 옛 logic 은 "디렉토리 존재" 만 봐서
# rsync --delete 가 ~/AI/models 를 비워도 디렉토리는 남아 skip 발동 → 빈 마운트로 503 재발.
# 양쪽 sentinel 다 Windows side (docker_exec/) — WSL 쪽에 두면 rsync 가 지움.
$archHashFile = Join-Path $ScriptDir "ai-models-v2.tar.gz.sha256"
$manifestFile = Join-Path $ScriptDir "ai-models-v2.manifest.sha256"
Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제 (WSL)" -Status "manifest 검증 (sha256sum *.pt)..." -PercentComplete 0

$expectedArchHash = (Get-FileHash $ModelFileWin -Algorithm SHA256).Hash.ToLower()
$savedArchHash   = if (Test-Path $archHashFile) { (Get-Content $archHashFile -Raw).Trim().ToLower() } else { "" }
$archMatch       = ($expectedArchHash -ne "") -and ($expectedArchHash -eq $savedArchHash)

# native command 출력은 PS 가 string[] 로 캡처 → "$arr" 보간 시 $OFS(" ")로 join 돼
# 줄 구조 손실 → 이후 -split "`n" 카운트가 항상 1. -join "`n" 으로 줄 보존.
$liveDigest = ((wsl bash -c "cd '$WslAiDir/models' 2>/dev/null && sha256sum *.pt 2>/dev/null | sort") -join "`n").Trim()
$savedDigest = if (Test-Path $manifestFile) {
    ((Get-Content $manifestFile -Raw) -replace "`r`n", "`n").Trim()
} else { "" }
$filesMatch  = ($savedDigest -ne "") -and ($liveDigest -eq $savedDigest)

if ($archMatch -and $filesMatch) {
    Write-Progress -Id 3 -Activity "tar 압축 해제 (WSL)" -Completed
    $count = ($liveDigest -split "`n" | Where-Object { $_.Trim() }).Count
    Write-Host "  ✓ 아카이브 sha + $count 파일 sha 모두 일치 — 추출 skip" -ForegroundColor Green
} else {
    if (-not $archMatch -and $savedArchHash) {
        Write-Host "  ⚠ 아카이브 sha 변경 감지 — 재추출" -ForegroundColor Yellow
    } elseif (-not $filesMatch -and $savedDigest) {
        Write-Host "  ⚠ .pt 파일 sha 불일치 / 누락 — 재추출" -ForegroundColor Yellow
    } else {
        Write-Host "  manifest 없음 — 최초 추출" -ForegroundColor Yellow
    }
    Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제 (WSL)" -Status "엔트리 카운트 중..." -PercentComplete 0
    $totalEntriesRaw = (wsl bash -c "tar -tzf '$ModelFileWsl' | wc -l" 2>$null)
    $totalEntries = 0
    if ($totalEntriesRaw) { [int]::TryParse("$totalEntriesRaw".Trim(), [ref]$totalEntries) | Out-Null }

    $extractJob = Start-Job -ScriptBlock {
        param($TarWsl, $DestWsl)
        wsl bash -c "tar -xzvf '$TarWsl' -C '$DestWsl/' 2>&1"
        if ($LASTEXITCODE -ne 0) { throw "wsl tar exited $LASTEXITCODE" }
    } -ArgumentList $ModelFileWsl, $WslAiDir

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
        Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제 (WSL, $totalEntries entries)" `
            -Status "${elapsed}s — $extracted / $totalEntries 파일" `
            -PercentComplete $pct
        Start-Sleep -Milliseconds 200
    }
    foreach ($line in (Receive-Job $extractJob)) {
        if ("$line".Trim()) { $extracted++ }
    }
    $extractFailed = ($extractJob.State -eq 'Failed')
    Remove-Job $extractJob -Force | Out-Null
    Write-Progress -Id 3 -Activity "tar 압축 해제 (WSL)" -Completed
    if ($extractFailed) {
        Write-Host "  ✗ tar 압축 해제 실패 (WSL)" -ForegroundColor Red
        exit 1
    }
    # 추출 직후 sha256 재계산 → manifest 갱신. 다음 부팅의 verify 가 false-positive 없이 동작.
    Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제 (WSL)" -Status "manifest 작성 (sha256sum *.pt)..." -PercentComplete 100
    $newDigest = ((wsl bash -c "cd '$WslAiDir/models' && sha256sum *.pt | sort") -join "`n").Trim()
    if (-not $newDigest) {
        Write-Host "  ✗ 추출 후 .pt 가 하나도 없음 — tar.gz 내용 확인 필요" -ForegroundColor Red
        exit 1
    }
    $newDigest        | Out-File -Encoding ascii $manifestFile
    $expectedArchHash | Out-File -Encoding ascii $archHashFile
    Write-Progress -Id 3 -Activity "tar 압축 해제 (WSL)" -Completed

    $count = ($newDigest -split "`n" | Where-Object { $_.Trim() }).Count
    Write-Host "  ✓ 추출 + manifest 작성 ($count 파일)" -ForegroundColor Green
}

Set-Step 4 "WSL docker load"
Write-Host "[4/5] docker load..." -ForegroundColor Cyan
$tarSizeGB = [Math]::Round((Get-Item $TarFileWin).Length / 1GB, 2)
$loadJob = Start-Job -ScriptBlock {
    param($TarWsl)
    wsl bash -c "gunzip -c '$TarWsl' | docker load 2>&1"
} -ArgumentList $TarFileWsl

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
    Write-Progress -Id 2 -ParentId 0 -Activity "docker load (WSL, $tarSizeGB GB)" `
        -Status "$spin ${elapsed}s — 레이어 $layerCount 로드, 이미지 $($loadedImages.Count) 완료"
    $spinIdx++
    Start-Sleep -Milliseconds 300
}
foreach ($line in (Receive-Job $loadJob)) {
    if ("$line" -match '^Loaded image:\s*(.+)$') { [void]$loadedImages.Add($matches[1].Trim()) }
}
$loadFailed = ($loadJob.State -eq 'Failed')
Remove-Job $loadJob -Force | Out-Null
Write-Progress -Id 2 -Activity "docker load (WSL)" -Completed
if ($loadFailed) {
    Write-Host "  ✗ WSL docker load 실패" -ForegroundColor Red
    exit 1
}
foreach ($img in $loadedImages) { Write-Host "    Loaded: $img" -ForegroundColor Gray }

Set-Step 5 "GPU 검출 + docker compose up"
Write-Host "[5/5] GPU 검출 + docker compose up..." -ForegroundColor Cyan

# GPU 검출 — cuda 베이스 이미지 새로 pull 안 받도록 WSL host 측만 체크
$gpuAvailable = $false
$prevPref = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$dockerInfo = (& wsl docker info 2>&1 | Out-String)
$ErrorActionPreference = $prevPref
$hasDockerNvidia = $dockerInfo -match "nvidia"
$hasWslNvidiaSmi = ((wsl bash -c "command -v nvidia-smi >/dev/null 2>&1 && echo yes || echo no") -as [string]).Trim() -eq "yes"
if ($hasDockerNvidia -and $hasWslNvidiaSmi) {
    $gpuAvailable = $true
    Write-Host "  ✓ GPU 인식 (WSL nvidia-smi + docker nvidia runtime)" -ForegroundColor Green
} else {
    Write-Host "  ⚠ GPU/runtime 미감지 → CPU fallback" -ForegroundColor Yellow
}

if ($gpuAvailable) {
    $composeFiles = "-f docker-compose.yml -f docker-compose.gpu.yml -f docker-compose.engines.yml"
} else {
    $composeFiles = "-f docker-compose.yml -f docker-compose.cpu-fallback.yml"
}
# up -d 직후 worker 만 restart — Celery 는 reload 없으므로 옛 코드를 메모리에
# 들고 도는 것 방지. running 상태의 worker* 서비스 추려서 명시 restart.
# echo 메시지는 ASCII-only (PS 5.1 here-string → wsl.exe 인자 quoting 시 한글/괄호/화살표
# 섞이면 bash 가 따옴표 매칭 깨진 채 받아서 syntax error → 스크립트 전체 abort).
Invoke-WslBash @"
cd $WslBackendDir
docker compose $composeFiles up -d 2>&1
WORKERS=`$(docker compose $composeFiles ps --services --status running 2>/dev/null | grep '^worker' | tr '\n' ' ')
# 공백 전부 제거 후 길이로 비어있는지 확인. 공백만 있을 때 [ -n " " ] true 가 되어
# docker compose restart 가 인자 없이 실행되면 ALL service restart 가 발동.
if [ -n "`${WORKERS// /}" ]; then
  printf '  worker restart (new code applied): %s\n' "`$WORKERS"
  docker compose $composeFiles restart `$WORKERS
fi
"@

Write-Progress -Id 0 -Activity "P&ID Backend 부팅 (WSL)" -Completed
Write-Host ""
Write-Host "✅ Backend ready. API: http://localhost:$($env:API_HOST_PORT)" -ForegroundColor Green
