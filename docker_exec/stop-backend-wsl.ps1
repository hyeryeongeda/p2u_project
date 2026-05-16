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

$stopCmd = @"
cd $bdir 2>/dev/null || { echo '⚠ $bdir 없음 — skip'; exit 0; }
docker compose -f docker-compose.yml -f docker-compose.gpu.yml -f docker-compose.engines.yml down 2>/dev/null \
  || docker compose -f docker-compose.yml down 2>/dev/null \
  || docker compose down 2>/dev/null
echo 'WSL backend 종료'
"@
wsl bash -c ($stopCmd -replace "`r`n", "`n")

Write-Host "Backend 종료" -ForegroundColor Yellow
