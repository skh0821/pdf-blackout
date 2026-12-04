@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  마이크로소프트 스토어용 MSIX 꾸러미를 만듭니다.
echo  (exe가 없거나 코드를 고쳤다면 exe_만들기.bat 를 먼저 실행하세요)
echo.
python "%~dp0msix\build_msix.py"
if errorlevel 1 goto fail
start "" "%~dp0msix\out"
pause
exit /b 0
:fail
echo.
echo  꾸러미를 만들지 못했습니다. 위의 글을 확인해 주세요.
pause
exit /b 1
