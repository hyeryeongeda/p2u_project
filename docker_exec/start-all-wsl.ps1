# Quick Start (WSL mode): backend (tar/all/load.sh 통해 WSL 안) + frontend WPF.
# 옛 start-all.ps1 와 차이: backend 가 WSL 컨테이너에서 부팅됨.
#
# 사용:
#   .\start-all-wsl.ps1
#
# 환경 변수:
#   TAR_DIR   — tar/all/ 위치 (기본: ..\..\..\tar\all = git306\tar\all)
#
# 사전 요구:
#   - Docker Desktop with WSL2 backend
#   - tar/all/ 안에 load.sh + worker-gpu-all.tar.gz + ai-models-v2.tar.gz
#     (load.sh 가 없으면 Google Drive 에서 자동 다운로드)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
# docker_exec/ 안에 있으므로 repo_root 는 한 단계 위
Set-Location (Split-Path -Parent $PSScriptRoot)

# 발표/통합 실행 기본값 — frontend 가 mock 분기 안 타게.
if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "http://localhost:$($env:API_HOST_PORT)"

# ── tar/all 위치 검출 ───────────────────────────
# docker_exec/ 기준 ..\..\..\tar\all = git306\tar\all
$tarAllDirWin = $env:TAR_DIR
if (-not $tarAllDirWin) {
    $candidate = Join-Path $PSScriptRoot "..\..\..\tar\all"
    if (Test-Path $candidate) { $tarAllDirWin = (Resolve-Path $candidate).Path }
}
if (-not $tarAllDirWin -or -not (Test-Path $tarAllDirWin)) {
    Write-Host "X tar/all 디렉토리 없음." -ForegroundColor Red
    Write-Host "  기본 위치: $PSScriptRoot\..\..\..\tar\all (git306\tar\all)"
    Write-Host "  override: `$env:TAR_DIR = 'C:\path\to\tar\all'"
    exit 1
}
$loadShWin = Join-Path $tarAllDirWin "load.sh"
if (-not (Test-Path $loadShWin)) {
    Write-Host "X load.sh 없음 in $tarAllDirWin" -ForegroundColor Red
    exit 1
}

# Windows path → WSL path 변환
$tarAllDirWsl = (wsl wslpath -u "$tarAllDirWin").Trim()
$loadShWsl    = "$tarAllDirWsl/load.sh"
Write-Host "[wsl] tar/all = $tarAllDirWsl" -ForegroundColor Cyan

# ── 1) Backend (WSL 안에서 load.sh) ────────────
Write-Host "[1/2] WSL backend 시작 (tar/all/load.sh)..." -ForegroundColor Green
# CRLF 라인엔딩 방어 — git 체크아웃에서 변환됐을 수 있음
wsl bash -c "sed -i 's/\r`$//' '$loadShWsl' 2>/dev/null; bash '$loadShWsl'"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Backend 기동 실패. WSL 안에서 'bash $loadShWsl' 직접 실행해 로그 확인." -ForegroundColor Red
    exit 1
}

# ── 2) Backend health 폴링 (최대 60초) ─────────
Write-Host "[wait] Backend health 대기 (최대 60초)..." -ForegroundColor Yellow
$ready = $false
for ($i = 1; $i -le 60; $i++) {
    try {
        $r = Invoke-WebRequest "http://127.0.0.1:$($env:API_HOST_PORT)/api/v1/health" -TimeoutSec 1 -ErrorAction Stop
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch {}
    Start-Sleep -Seconds 1
}
if ($ready) {
    Write-Host "  Backend ready" -ForegroundColor Green
} else {
    Write-Host "  Backend 응답 없음 - frontend 는 진행 (수동 점검 권장)" -ForegroundColor Yellow
}

# ── 3) Frontend (Windows native WPF) ───────────
# .frontend.pid 는 repo_root (Set-Location 한 곳) 에 저장 — stop 도 같은 위치
Write-Host "[2/2] Frontend (Windows WPF) 시작..." -ForegroundColor Green
$frontend = Start-Process "dotnet" -ArgumentList "run --project frontend/frontend.csproj" -PassThru
$frontend.Id | Out-File -Encoding ascii ".frontend.pid"
Write-Host "  Frontend PID: $($frontend.Id)" -ForegroundColor Cyan

Write-Host ""
Write-Host "[done] API: http://localhost:$($env:API_HOST_PORT)  Flower: http://localhost:$($env:FLOWER_HOST_PORT)" -ForegroundColor Cyan
Write-Host "       Swagger: http://localhost:$($env:API_HOST_PORT)/docs" -ForegroundColor Cyan
Write-Host "       종료: .\docker_exec\stop-all-wsl.ps1" -ForegroundColor Cyan
