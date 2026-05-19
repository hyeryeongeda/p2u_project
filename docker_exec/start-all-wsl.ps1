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
# 127.0.0.1 명시 — Windows 'localhost' 는 IPv6 ::1 우선 해석, Docker Desktop 포트포워딩은
# IPv4 만 바인딩이라 ::1 시도가 timeout 으로 hang (frontend 로그인 15s 후 "요청 시간 초과").
$env:PID_API_BASE_URL = "http://127.0.0.1:$($env:API_HOST_PORT)"

# WSL 의 $HOME 을 PowerShell 단에서 미리 detect — single-quote 안에서도 동작하도록 절대경로화
$WslHome = (wsl bash -c 'echo $HOME').Trim()
if ([string]::IsNullOrWhiteSpace($WslHome)) { $WslHome = '/root' }
function Resolve-WslHome([string]$p) {
    if ($p.StartsWith('~/')) { return $WslHome + $p.Substring(1) }
    if ($p -eq '~')          { return $WslHome }
    return $p
}
$WslAiDir      = if ($env:WSL_AI_DIR)      { Resolve-WslHome $env:WSL_AI_DIR }      else { "$WslHome/AI" }
$WslBackendDir = if ($env:WSL_BACKEND_DIR) { Resolve-WslHome $env:WSL_BACKEND_DIR } else { "$WslHome/backend" }

# Google Drive IDs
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

# bash 에 넘길 multi-line script 는 LF 로 정규화 (CRLF 그대로 넘기면 then\r/fi\r 로 syntax error)
function Invoke-WslBash([string]$script) {
    $lf = $script -replace "`r`n", "`n"
    wsl bash -c $lf
}

function Set-Step {
    param([int]$Step, [string]$Label)
    $pct = [int]((($Step - 1) / 6) * 100)
    Write-Progress -Id 0 -Activity "P&ID Worker 부팅 (WSL)" -Status "$Step/6 — $Label" -PercentComplete $pct
}

$ScriptDirWsl = ConvertTo-WslPath $ScriptDir
$RepoRootWsl  = ConvertTo-WslPath $RepoRoot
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
    Invoke-WslBash @"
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

Set-Step 1 "tar.gz 검사"
Write-Host ""
Write-Host "── 1/6. tar.gz 검사 ──" -ForegroundColor Cyan
Ensure-TarFile $TarFileWin   $TarFileWsl   $WorkerGpuAllGdriveId "worker-gpu-all.tar.gz"
Ensure-TarFile $ModelFileWin $ModelFileWsl $AiModelsV2GdriveId   "ai-models-v2.tar.gz"

# ─────────────────────────────────────────────────
# 2) Windows AI/, backend/ → WSL rsync 동기화
# ─────────────────────────────────────────────────
Set-Step 2 "코드 동기화 (Windows → WSL)"
Write-Host ""
Write-Host "── 2/6. 코드 동기화 (Windows → WSL) ──" -ForegroundColor Cyan

# 각 PATTERN 을 single-quote 로 묶음 (defensive). 현재는 --exclude= 접두사가 붙어 있어
# bash 글로빙이 일치 파일을 못 찾아 literal 통과하지만, 누가 prefix 떼고 --include=*.pt
# 식으로 토큰을 추가하는 순간 wsl CWD glob 으로 깨질 수 있음. 미리 따옴표 처리.
$excludes = "--exclude='.git' --exclude='__pycache__' --exclude='*.pyc' --exclude='node_modules' " +
            "--exclude='.venv' --exclude='runs' --exclude='_eval_out' --exclude='pipeline.bak.*' " +
            "--exclude='pipeline.broken-attempt' --exclude='.idea' --exclude='.vscode' " +
            # backups: worker 컨테이너가 root 로 만든 산출물이 호스트에 root 소유로 노출됨.
            # 이걸 ssafy rsync 가 --delete 로 지우려 들면 EACCES → sync 실패.
            # 호스트에서 sync 대상 아님 (컨테이너 내부 mount 만으로 충분).
            "--exclude='api/backups' " +
            # 옛 구조 잔존 폴더: Windows AI/pipeline/strict 엔 없는데 WSL 엔 root 소유 __pycache__ 들어있어
            # rsync --delete 가 EACCES. 한번 cleanup 전까지 보호.
            "--exclude='pipeline/*/pid_pipeline' " +
            # AI/models/*.pt 는 별도 배포본(ai-models-v2.tar.gz) 을 step 3 에서 추출.
            # rsync --delete 가 wipe 못 하게 제외 → 부팅 사이에 추출본 보존, step 3 가 빠르게 skip 가능.
            "--exclude='models/*.pt'"

Write-Host "  AI/ → ${WslAiDir}/" -ForegroundColor Gray
wsl bash -c "mkdir -p $WslAiDir && rsync -a --delete $excludes '$RepoRootWsl/AI/' '$WslAiDir/'"
if ($LASTEXITCODE -ne 0) { Write-Host "  ✗ AI 동기화 실패"; exit 1 }

Write-Host "  backend/ → ${WslBackendDir}/" -ForegroundColor Gray
wsl bash -c "mkdir -p $WslBackendDir && rsync -a --delete $excludes '$RepoRootWsl/backend/' '$WslBackendDir/'"
if ($LASTEXITCODE -ne 0) { Write-Host "  ✗ backend 동기화 실패"; exit 1 }

# ─────────────────────────────────────────────────
# 3) 모델 풀기 (WSL ~/AI 안에)
# ─────────────────────────────────────────────────
Set-Step 3 "AI 모델 풀기"
Write-Host ""
Write-Host "── 3/6. 모델 풀기 → ${WslAiDir}/models/ ──" -ForegroundColor Cyan

# 파일별 sha256 manifest + 아카이브 sha256 둘 다 검증. 옛 logic 은 "디렉토리 존재" 만 봐서
# rsync --delete 가 ~/AI/models 를 비워도 디렉토리는 남아 skip 발동 → 빈 마운트로 503 재발.
# 양쪽 sentinel 다 Windows side (docker_exec/) — WSL 쪽에 두면 rsync 가 지움.
$archHashFile = Join-Path $ScriptDir "ai-models-v2.tar.gz.sha256"
$manifestFile = Join-Path $ScriptDir "ai-models-v2.manifest.sha256"
Write-Progress -Id 3 -ParentId 0 -Activity "tar 압축 해제 (WSL)" -Status "manifest 검증 (sha256sum *.pt)..." -PercentComplete 0

$expectedArchHash = (Get-FileHash $ModelFileWin -Algorithm SHA256).Hash.ToLower()
$savedArchHash   = if (Test-Path $archHashFile) { (Get-Content $archHashFile -Raw).Trim().ToLower() } else { "" }
$archMatch       = ($expectedArchHash -ne "") -and ($expectedArchHash -eq $savedArchHash)

# 현재 ~/AI/models 안 .pt 들의 sha256 — sort 로 순서 정규화. 디렉토리 없거나 비면 빈 문자열.
# native command 출력은 PS 가 string[] 로 캡처 → "$arr" 보간하면 $OFS(" ")로 join 돼
# 줄 구조 손실 → 이후 -split "`n" 으로 카운트하면 항상 1. -join "`n" 으로 줄 보존.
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
        Write-Host "  ⚠ 아카이브 sha 변경 감지 (saved=$($savedArchHash.Substring(0,8))… expected=$($expectedArchHash.Substring(0,8))…) — 재추출" -ForegroundColor Yellow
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
    # 추출 직후 sha256 재계산 → manifest 갱신. 추출본의 실제 sha 를 그대로 저장하므로
    # 다음 부팅의 verify 가 false-positive 없이 작동한다.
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

# ─────────────────────────────────────────────────
# 4) WSL docker load
# ─────────────────────────────────────────────────
Set-Step 4 "WSL docker load"
Write-Host ""
Write-Host "── 4/6. WSL docker load (worker-gpu-all.tar.gz) ──" -ForegroundColor Cyan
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
    Write-Host "  ✗ WSL docker load 실패 — WSL Docker 데몬 상태 확인" -ForegroundColor Red
    exit 1
}
foreach ($img in $loadedImages) { Write-Host "    Loaded: $img" -ForegroundColor Gray }

# ─────────────────────────────────────────────────
# 5) GPU 검출 + WSL ~/backend 에서 compose up
# ─────────────────────────────────────────────────
Set-Step 5 "GPU 검출 + docker compose up"
Write-Host ""
Write-Host "── 5/6. GPU 검출 + docker compose up ──" -ForegroundColor Cyan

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
} elseif ($hasDockerNvidia) {
    Write-Host "  ⚠ docker nvidia runtime 있으나 WSL nvidia-smi 없음 → CPU fallback" -ForegroundColor Yellow
} elseif ($hasWslNvidiaSmi) {
    Write-Host "  ⚠ WSL GPU 있으나 docker nvidia runtime 미설정 → CPU fallback" -ForegroundColor Yellow
} else {
    Write-Host "  ⚠ NVIDIA GPU/runtime 미감지 → CPU fallback" -ForegroundColor Yellow
}

if ($gpuAvailable) {
    Write-Host "  → GPU mode: engines.yml + 5 worker" -ForegroundColor Green
    $composeFiles = "-f docker-compose.yml -f docker-compose.engines.yml"
} else {
    Write-Host "  ⚠ GPU 미인식 → CPU fallback 모드 (느림, 옛 worker 가 모든 engine 큐 처리)" -ForegroundColor Yellow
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
# `${var// /}` : 공백 전부 제거 후 길이로 비어있는지 확인.
# (공백만 있을 때 [ -n " " ] 가 true 가 돼 \`docker compose restart \` 가 인자 없이 실행되면
#  ALL service restart 가 발동해 db/redis/rabbitmq 까지 bounce 됨.)
if [ -n "`${WORKERS// /}" ]; then
  printf '  worker restart (new code applied): %s\n' "`$WORKERS"
  docker compose $composeFiles restart `$WORKERS
fi
"@

# Health 폴링 (60초)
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

# ─────────────────────────────────────────────────
# 6) Frontend (Windows WPF)
# ─────────────────────────────────────────────────
Set-Step 6 "Frontend"
Write-Host ""
Write-Host "── 6/6. Frontend (Windows WPF) ──" -ForegroundColor Cyan
$frontend = Start-Process "dotnet" -ArgumentList "run --project frontend/frontend.csproj" -PassThru
$frontend.Id | Out-File -Encoding ascii ".frontend.pid"
Write-Host "  Frontend PID: $($frontend.Id)" -ForegroundColor Cyan

# WSL keep-alive — PS 종료 후 wsl.exe 호출이 끊기면 .wslconfig 의 vmIdleTimeout
# (기본 60s) 에 걸려 WSL2 VM 이 자동 shutdown 됨. 그러면 systemd 가 모든 컨테이너에
# SIGTERM 을 뿌리고 dockerd 도 같이 죽어서 backend 전체가 사라짐.
# Start-Process 로 띄운 wsl.exe 는 PS 부모와 독립적이므로 PS 종료 후에도 살아남아
# 'WSL 활동 중' 상태를 유지 → VM idle timeout 발동 안 함.
# stop-all-wsl.ps1 가 .wsl-keepalive.pid 를 읽어 종료시킨다.
$keepAlive = Start-Process -FilePath "wsl" `
    -ArgumentList "bash","-c","sleep infinity" `
    -WindowStyle Hidden -PassThru
$keepAlive.Id | Out-File -Encoding ascii ".wsl-keepalive.pid"
Write-Host "  WSL keep-alive PID: $($keepAlive.Id) (VM idle shutdown 방지)" -ForegroundColor Cyan

Write-Progress -Id 0 -Activity "P&ID Worker 부팅 (WSL)" -Completed
Write-Host ""
Write-Host "==============================================="
Write-Host "  ✅ 완료" -ForegroundColor Green
Write-Host "==============================================="
Write-Host "  API:    http://localhost:$($env:API_HOST_PORT)/docs"
Write-Host "  Flower: http://localhost:$($env:FLOWER_HOST_PORT)"
Write-Host "  종료:   .\docker_exec\stop-all-wsl.ps1  (또는 run.bat 6)"
