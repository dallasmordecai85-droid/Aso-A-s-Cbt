@echo off
cd /d "%~dp0"
echo Building native Windows desktop app. Internet is needed for the initial build.
set PY=python
where python >nul 2>nul
if errorlevel 1 set PY=py -3
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail
%PY% -m PyInstaller --noconfirm --clean cbt_desktop.spec
if errorlevel 1 goto fail
copy /y allow_network_access.bat dist\CBT_Portal\ >nul 2>nul
copy /y README_APP.txt dist\CBT_Portal\README.txt >nul
 echo.
echo BUILD COMPLETE: dist\CBT_Portal
echo Run CBT_Portal.exe inside that folder. Copy the entire folder when moving computers.
pause
exit /b 0
:fail
echo Build failed. See error above and try again.
pause
exit /b 1
