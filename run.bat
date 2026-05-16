@echo off
REM 통합 wrapper — docker_exec 의 8개 ps1 중 하나를 메뉴 또는 인자로 실행.
REM
REM 사용 1) 더블클릭 → 메뉴
REM 사용 2) 인자:
REM   run.bat start-all-wsl
REM   run.bat stop-all
REM   run.bat 1            (메뉴 번호 직접)

setlocal
cd /d "%~dp0"
set "PS_DIR=%~dp0docker_exec"

REM ── 인자 받았으면 곧장 실행 ───────────────
if not "%~1"=="" (
    set "TARGET=%~1"
    goto :resolve
)

REM ── 메뉴 ────────────────────────────────
:menu
cls
echo ===============================================
echo   docker_exec — P^&ID Worker 실행 메뉴
echo ===============================================
echo.
echo  [Windows-native Docker Desktop]
echo    1. start-all       backend + frontend WPF
echo    2. stop-all
echo    3. start-backend   backend only
echo    4. stop-backend
echo.
echo  [WSL mode (tar/all/load.sh 사용)]
echo    5. start-all-wsl   backend(WSL) + frontend WPF
echo    6. stop-all-wsl
echo    7. start-backend-wsl
echo    8. stop-backend-wsl
echo.
echo    Q. 종료
echo.
set /p TARGET=^>^>^> 번호 또는 이름 입력:

:resolve
REM 번호 → 이름 매핑
if "%TARGET%"=="1" set "TARGET=start-all"
if "%TARGET%"=="2" set "TARGET=stop-all"
if "%TARGET%"=="3" set "TARGET=start-backend"
if "%TARGET%"=="4" set "TARGET=stop-backend"
if "%TARGET%"=="5" set "TARGET=start-all-wsl"
if "%TARGET%"=="6" set "TARGET=stop-all-wsl"
if "%TARGET%"=="7" set "TARGET=start-backend-wsl"
if "%TARGET%"=="8" set "TARGET=stop-backend-wsl"
if /i "%TARGET%"=="q" goto :end

REM .ps1 파일 존재 확인
if not exist "%PS_DIR%\%TARGET%.ps1" (
    echo X 알 수 없는 명령: %TARGET%
    echo   사용 가능: start-all stop-all start-backend stop-backend
    echo             start-all-wsl stop-all-wsl start-backend-wsl stop-backend-wsl
    echo.
    if "%~1"=="" goto :menu
    exit /b 1
)

echo.
echo [run] docker_exec\%TARGET%.ps1
echo ---
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS_DIR%\%TARGET%.ps1" %2 %3 %4 %5

:end
echo.
if "%~1"=="" pause
endlocal
