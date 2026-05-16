# Backend stack 만 기동 (frontend 단독 작업 시 사용).

# 한글 출력 깨짐 방지 (PS 5.1 의 cp949 콘솔 인코딩 회피).
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Set-Location (Split-Path -Parent $PSScriptRoot)

if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT)) {
    $env:API_HOST_PORT = "18000"
}
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) {
    $env:FLOWER_HOST_PORT = "15555"
}

if (-not (Test-Path "backend/.env")) {
    Write-Host "[setup] backend/.env 없음 - .env.example 복사" -ForegroundColor Yellow
    Copy-Item "backend/.env.example" "backend/.env"
}

docker compose -f backend/docker-compose.yml up -d
if ($LASTEXITCODE -ne 0) {
    Write-Host "Backend 기동 실패. docker compose 로그 확인 필요." -ForegroundColor Red
    exit 1
}

Write-Host "Backend ready. API: http://localhost:$($env:API_HOST_PORT)  Flower: http://localhost:$($env:FLOWER_HOST_PORT)" -ForegroundColor Cyan
