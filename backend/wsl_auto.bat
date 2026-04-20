@echo off
setlocal enabledelayedexpansion

:: 1. 관리자 권한 자동 획득
>nul 2>&1 "%SYSTEMROOT%\system32\cacls.exe" "%SYSTEMROOT%\system32\config\system"
if '%errorlevel%' NEQ '0' (
    echo 관리자 권한을 요청 중...
    powershell -NoProfile -Command "Start-Process '%0' -Verb RunAs"
    exit /b
)

:: 2. WSL 내부에서 hostname -I 로 IP 주소 추출
set "WSL_IP="
for /f "tokens=1 delims= " %%a in ('wsl hostname -I 2^>nul') do (
    if not defined WSL_IP set "WSL_IP=%%a"
)
if defined WSL_IP set "WSL_IP=!WSL_IP: =!"

if "%WSL_IP%"=="" (
    echo [오류] WSL IP를 찾을 수 없습니다. WSL이 실행 중인지 확인하세요.
    pause
    exit /b
)

echo 탐색된 WSL IP: %WSL_IP%

:: 3. 사용할 포트
set "PORT=8000"

:: 4. 기존 portproxy 규칙 정리
::    - 8080 규칙 제거 (더 이상 사용하지 않음)
::    - 8000 규칙도 제거했다가 새 IP로 다시 등록 (멱등성 확보)
echo 기존 포트포워딩 규칙 정리 중...
netsh interface portproxy delete v4tov4 listenport=8080 listenaddress=0.0.0.0 >nul 2>&1
netsh interface portproxy delete v4tov4 listenport=%PORT% listenaddress=0.0.0.0 >nul 2>&1

:: 5. 8000 포트 포워딩 추가
echo 포트 %PORT% 포워딩 설정 중...
netsh interface portproxy add v4tov4 listenport=%PORT% listenaddress=0.0.0.0 connectport=%PORT% connectaddress=%WSL_IP%

:: 6. 방화벽 규칙 재생성
set "RULE_NAME=FastAPI WSL Port Local"
set "REMOTE_IP=192.168.30.0/24"

echo 방화벽 규칙 재생성 중...
powershell -NoProfile -Command "Get-NetFirewallRule -DisplayName '%RULE_NAME%' -ErrorAction SilentlyContinue | Remove-NetFirewallRule"
powershell -NoProfile -Command "New-NetFirewallRule -DisplayName '%RULE_NAME%' -Direction Inbound -LocalPort %PORT% -Protocol TCP -Action Allow -RemoteAddress '%REMOTE_IP%'"

echo.
echo [성공] 설정이 완료되었습니다.
netsh interface portproxy show all
echo.
pause