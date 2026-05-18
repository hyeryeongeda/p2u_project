# Backend 만 정리 (WSL mode, 볼륨 유지).
# 데이터 초기화는 'wsl bash -c "cd ~/backend && docker compose down -v"' 직접 사용.
#
# 환경 변수:
#   WSL_BACKEND_DIR — WSL 안 backend 디렉토리 (기본: ~/backend)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location (Split-Path -Parent $PSScriptRoot)

$WslHome = (wsl bash -c 'echo $HOME').Trim()
if ([string]::IsNullOrWhiteSpace($WslHome)) { $WslHome = '/root' }
$bdir = $env:WSL_BACKEND_DIR
if (-not $bdir) { $bdir = "$WslHome/backend" }
elseif ($bdir.StartsWith('~/')) { $bdir = $WslHome + $bdir.Substring(1) }
elseif ($bdir -eq '~') { $bdir = $WslHome }
Write-Host "[wsl] backend down ($bdir)..." -ForegroundColor Cyan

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
