# stop.ps1 — backend 컨테이너 + named volume 까지 완전 정리.
# 데이터 보존이 필요하면 '-v' 빼고 직접 'docker compose down' 실행.

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

Set-Location (Split-Path -Parent $PSScriptRoot)

if ([string]::IsNullOrWhiteSpace($env:WSL_BACKEND_DIR)) { $env:WSL_BACKEND_DIR = "~/backend" }

if (-not (Get-Command wsl -ErrorAction SilentlyContinue)) {
    throw "wsl 미설치 — 'wsl --install' 로 설치"
}

Write-Host "Backend 종료 + 데이터 초기화 (volume 삭제)..." -ForegroundColor Yellow

$lf = (@"
set -e
if [ ! -d $($env:WSL_BACKEND_DIR) ]; then
  echo "  ⚠ $($env:WSL_BACKEND_DIR) 없음 — skip"
  exit 0
fi
cd $($env:WSL_BACKEND_DIR)
# GPU/CPU 어느 모드로 올렸든 안전하게 정리 — 두 override 다 -f 로 지정.
docker compose \
  -f docker-compose.yml \
  -f docker-compose.engines.yml \
  -f docker-compose.cpu-fallback.yml \
  down -v --remove-orphans
"@ -replace "`r`n", "`n")

wsl bash -c $lf
if ($LASTEXITCODE -ne 0) {
    throw "stop 실패 (exit $LASTEXITCODE)"
}

Write-Host "✓ Backend 컨테이너 + 볼륨 정리 완료" -ForegroundColor Green
