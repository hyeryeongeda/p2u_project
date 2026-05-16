# Quick Start: backend stack + WPF frontend 한 번에 기동.
# 사용 환경: Windows PowerShell. WSL 에서는 WPF 가 동작하지 않으므로 미지원.

# 한글 출력 깨짐 방지 (PS 5.1 의 cp949 콘솔 인코딩 회피).
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Set-Location (Split-Path -Parent $PSScriptRoot)

# 발표/통합 실행 기본값. 기존 셸에 남은 mock 설정 때문에 backend 를 띄우고도
# frontend 가 mock service 로 분기되는 상황을 막는다.
if ([string]::IsNullOrWhiteSpace($env:API_HOST_PORT)) {
    $env:API_HOST_PORT = "18000"
}
if ([string]::IsNullOrWhiteSpace($env:FLOWER_HOST_PORT)) {
    $env:FLOWER_HOST_PORT = "15555"
}
$env:PID_USE_REAL_API = "true"
$env:PID_API_BASE_URL = "http://localhost:$($env:API_HOST_PORT)"

# 1) .env 자동 부트스트랩 - 신규 환경에서 docker compose 가 깨지지 않게.
if (-not (Test-Path "backend/.env")) {
    Write-Host "[setup] backend/.env 없음 - .env.example 복사" -ForegroundColor Yellow
    Copy-Item "backend/.env.example" "backend/.env"
}

# 2) Backend stack 기동
Write-Host "[1/2] Backend 시작..." -ForegroundColor Green
docker compose -f backend/docker-compose.yml up -d
if ($LASTEXITCODE -ne 0) {
    Write-Host "Backend 기동 실패. docker compose 로그 확인 필요." -ForegroundColor Red
    exit 1
}

# 3) Backend health 폴링 (최대 60초). 실패해도 frontend 는 그대로 진행.
#    - URL 은 127.0.0.1 명시: PS 의 localhost 가 IPv6(::1) 우선 해석되어 docker IPv4 포트포워딩 미스하는 케이스 회피.
#    - 60초 마진: alembic 마이그레이션 + uvicorn 시작이 30초 넘기는 케이스 대비.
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
    Write-Host "  Backend 응답 없음 - frontend 는 그대로 진행 (수동 점검 권장)" -ForegroundColor Yellow
}

# 4) Frontend 기동 - PID 저장하여 stop-all.ps1 가 정확히 종료할 수 있게.
Write-Host "[2/2] Frontend 시작..." -ForegroundColor Green
$frontend = Start-Process "dotnet" -ArgumentList "run --project frontend/frontend.csproj" -PassThru
$frontend.Id | Out-File -Encoding ascii ".frontend.pid"
Write-Host "  Frontend PID: $($frontend.Id)" -ForegroundColor Cyan

Write-Host ""
Write-Host "[done] API: http://localhost:$($env:API_HOST_PORT)  Flower: http://localhost:$($env:FLOWER_HOST_PORT)" -ForegroundColor Cyan
Write-Host "       Swagger: http://localhost:$($env:API_HOST_PORT)/docs" -ForegroundColor Cyan
Write-Host "       Frontend env: PID_USE_REAL_API=$env:PID_USE_REAL_API PID_API_BASE_URL=$env:PID_API_BASE_URL" -ForegroundColor Cyan
Write-Host "       종료: .\docker_exec\stop-all.ps1" -ForegroundColor Cyan
