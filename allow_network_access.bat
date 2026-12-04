@echo off
net session >nul 2>&1
if errorlevel 1 goto notadmin
set EXE=%~dp0CBT_Portal.exe
netsh advfirewall firewall delete rule name="CBT Portal" >nul 2>&1
netsh advfirewall firewall add rule name="CBT Portal" dir=in action=allow program="%EXE%" enable=yes profile=private,public
echo.
echo  Done. Students' phones and computers can now reach the portal on this network.
echo.
pause
goto :eof
:notadmin
echo.
echo  Please right-click this file and choose "Run as administrator".
echo.
pause
