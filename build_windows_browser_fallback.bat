@echo off
cd /d "%~dp0"
echo.
echo  Building the CBT Portal app. This takes a few minutes and needs internet once.
echo.
set PY=python
where python >nul 2>nul
if errorlevel 1 set PY=py -3
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail
%PY% -m PyInstaller --noconfirm --clean cbt_portal.spec
if errorlevel 1 goto fail
copy /y allow_network_access.bat dist\ASO_AS_CBT_EXAM_PREP\ >nul
copy /y README_APP.txt dist\ASO_AS_CBT_EXAM_PREP\README.txt >nul
echo.
echo  DONE.  The finished app is the folder:   dist\ASO_AS_CBT_EXAM_PREP
echo  Copy that whole folder to any Windows computer and double-click ASO_AS_CBT_EXAM_PREP.exe
echo.
pause
exit /b 0
:fail
echo.
echo  The build did not finish. Read the red messages above.
echo  If it says Python was not found, open the PyCharm Terminal and run these two lines instead:
echo      pip install -r requirements.txt pyinstaller
echo      pyinstaller --noconfirm --clean cbt_portal.spec
echo.
pause
exit /b 1
