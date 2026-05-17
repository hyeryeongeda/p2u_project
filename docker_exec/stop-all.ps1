# Backend + frontend 통합 정리.
# $PID 가 PowerShell 예약 자동 변수(현재 셸의 PID)라 frontend pid 는 $frontendPid 로 받는다.

# 한글 출력 깨짐 방지 (PS 5.1 의 cp949 콘솔 인코딩 회피).
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Set-Location (Split-Path -Parent $PSScriptRoot)

if (Test-Path ".frontend.pid") {
    $frontendPid = [int](Get-Content ".frontend.pid")

    # WPF 앱 자식 프로세스(App.exe)부터 정리. dotnet 부모만 죽이면 자식이 좀비로 남는 케이스 회피.
    Get-CimInstance Win32_Process -Filter "ParentProcessId = $frontendPid" |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

    Stop-Process -Id $frontendPid -Force -ErrorAction SilentlyContinue
    Remove-Item ".frontend.pid"
    Write-Host "Frontend 종료 (pid $frontendPid)" -ForegroundColor Yellow
} else {
    Write-Host "Frontend PID 파일 없음 - skip" -ForegroundColor DarkGray
}

docker compose -f backend/docker-compose.yml down
Write-Host "Backend 종료" -ForegroundColor Yellow
