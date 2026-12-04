@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  PDF가리기.exe 를 만듭니다. 1~3분쯤 걸립니다...
echo.
python -m pip install --quiet --upgrade pyinstaller pymupdf
if errorlevel 1 goto fail
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "PDF가리기" ^
  --icon "%~dp0아이콘.ico" ^
  --version-file "%~dp0version_info.txt" ^
  --add-data "%~dp0아이콘.ico;." ^
  --exclude-module PIL --exclude-module numpy --exclude-module matplotlib ^
  --distpath "%~dp0exe" --workpath "%~dp0build" --specpath "%~dp0build" ^
  "%~dp0app.py"
if errorlevel 1 goto fail
rmdir /s /q "%~dp0build" 2>nul
echo.
echo  완료: exe 폴더 안에 PDF가리기.exe 가 만들어졌습니다.
echo  이 파일 하나만 다른 컴퓨터에 복사해 쓰면 됩니다(파이썬 설치 필요 없음).
echo.
start "" "%~dp0exe"
pause
exit /b 0
:fail
echo.
echo  exe를 만들지 못했습니다. 위의 오류 글을 확인해 주세요.
pause
exit /b 1
