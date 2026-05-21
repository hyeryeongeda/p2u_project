@echo off
REM exec/ 의 start.ps1 / stop.ps1 wrapper. PowerShell 실행 정책 자동 우회.
REM
REM 사용:
REM   run.bat start    backend 부팅 (CPU/GPU 자동 분기)
REM   run.bat stop     backend 종료 + 볼륨 삭제
REM   run.bat          (인자 없으면) 메뉴

setlocal
cd /d "%~dp0"
set "PS_DIR=%~dp0exec"

if not "%~1"=="" (
    set "TARGET=%~1"
    goto :resolve
)

:menu
cls
echo ===============================================
echo   exec — P^&ID Backend 실행 메뉴
echo ===============================================
echo.
echo    1. start    backend 부팅 (CPU/GPU 자동)
echo    2. stop     backend 종료 + 볼륨 삭제
echo.
echo    Q. 종료
echo.
set /p TARGET=^>^>^> 번호 또는 이름 입력:

:resolve
if "%TARGET%"=="1" set "TARGET=start"
if "%TARGET%"=="2" set "TARGET=stop"
if /i "%TARGET%"=="q" goto :end

if not exist "%PS_DIR%\%TARGET%.ps1" (
    echo X 알 수 없는 명령: %TARGET%
    echo   사용 가능: start, stop
    echo.
    if "%~1"=="" goto :menu
    exit /b 1
)

echo.
echo [run] exec\%TARGET%.ps1
echo ---
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS_DIR%\%TARGET%.ps1" %2 %3 %4 %5

:end
echo.
if "%~1"=="" pause
endlocal
