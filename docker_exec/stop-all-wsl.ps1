# Stop (WSL mode): backend (WSL docker compose down) + frontend WPF stop.
#
# 사용:
#   .\stop-all-wsl.ps1
#
# 환경 변수:
#   WSL_BACKEND_DIR — WSL 안 backend 디렉토리 (기본: ~/backend)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)

# ── 1) Frontend (WPF) ────────────────────────
if (Test-Path ".frontend.pid") {
    $frontendPid = [int](Get-Content ".frontend.pid")
    Get-CimInstance Win32_Process -Filter "ParentProcessId = $frontendPid" |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Stop-Process -Id $frontendPid -Force -ErrorAction SilentlyContinue
    Remove-Item ".frontend.pid"
    Write-Host "Frontend 종료 (pid $frontendPid)" -ForegroundColor Yellow
} else {
    Write-Host "Frontend PID 파일 없음 - skip" -ForegroundColor DarkGray
}

# ── 1.5) WSL keep-alive 종료 ──────────────────
# 종료 안 하면 sleep infinity 가 계속 떠 있어 WSL VM 도 종료 안 됨.
# backend 내림 → keep-alive 끄기 → 60s 후 VM 자연 종료, 메모리 회수.
if (Test-Path ".wsl-keepalive.pid") {
    $kaPid = [int](Get-Content ".wsl-keepalive.pid")
    Stop-Process -Id $kaPid -Force -ErrorAction SilentlyContinue
    Remove-Item ".wsl-keepalive.pid"
    Write-Host "WSL keep-alive 종료 (pid $kaPid)" -ForegroundColor Yellow
}

# ── 2) Backend (WSL) ─────────────────────────
$WslHome = (wsl bash -c 'echo $HOME').Trim()
if ([string]::IsNullOrWhiteSpace($WslHome)) { $WslHome = '/root' }
$bdir = $env:WSL_BACKEND_DIR
if (-not $bdir) { $bdir = "$WslHome/backend" }
elseif ($bdir.StartsWith('~/')) { $bdir = $WslHome + $bdir.Substring(1) }
elseif ($bdir -eq '~') { $bdir = $WslHome }
Write-Host "[wsl] backend down ($bdir)..." -ForegroundColor Cyan

# 두 compose 조합 모두 시도 (옛 단일 worker / 새 5엔진 둘 다 대응)
# 한 줄 || 체인 — 백슬래시 line continuation 쓰면 CRLF 끼었을 때
# bash가 `\\r\n` 으로 해석해 syntax error ('ash: ... near `||`).
$composeDown = "docker compose -f docker-compose.yml -f docker-compose.engines.yml down 2>/dev/null || docker compose -f docker-compose.yml -f docker-compose.cpu-fallback.yml down 2>/dev/null || docker compose -f docker-compose.yml down 2>/dev/null || docker compose down 2>/dev/null"
$stopCmd = @"
cd $bdir 2>/dev/null || { echo '⚠ $bdir 없음 — skip'; exit 0; }
$composeDown
echo 'WSL backend 종료'
"@
wsl bash -c ($stopCmd -replace "`r`n", "`n")

Write-Host "Backend 종료" -ForegroundColor Yellow
