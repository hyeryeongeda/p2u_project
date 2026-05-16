# Backend stack 만 기동 (WSL mode, frontend 미실행).
#
# 사용:
#   .\start-backend-wsl.ps1
#
# 환경 변수:
#   TAR_DIR — tar/all/ 위치 (기본: ..\..\..\tar\all = git306\tar\all)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT))    { $env:API_HOST_PORT = "18000" }
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) { $env:FLOWER_HOST_PORT = "15555" }

# tar/all 검출 — docker_exec/ 기준 한 단계 더 깊음
$tarAllDirWin = $env:TAR_DIR
if (-not $tarAllDirWin) {
    $candidate = Join-Path $PSScriptRoot "..\..\..\tar\all"
    if (Test-Path $candidate) { $tarAllDirWin = (Resolve-Path $candidate).Path }
}
if (-not $tarAllDirWin -or -not (Test-Path "$tarAllDirWin\load.sh")) {
    Write-Host "X tar/all/load.sh 없음." -ForegroundColor Red
    Write-Host "  override: `$env:TAR_DIR = 'C:\path\to\tar\all'"
    exit 1
}

$tarAllDirWsl = (wsl wslpath -u "$tarAllDirWin").Trim()
$loadShWsl    = "$tarAllDirWsl/load.sh"

Write-Host "[wsl] tar/all = $tarAllDirWsl" -ForegroundColor Cyan
Write-Host "Backend 시작 (WSL 안 load.sh)..." -ForegroundColor Green

wsl bash -c "sed -i 's/\r`$//' '$loadShWsl' 2>/dev/null; bash '$loadShWsl'"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Backend 기동 실패." -ForegroundColor Red
    exit 1
}

Write-Host "Backend ready. API: http://localhost:$($env:API_HOST_PORT)  Flower: http://localhost:$($env:FLOWER_HOST_PORT)" -ForegroundColor Cyan
