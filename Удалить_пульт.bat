@echo off
taskkill /F /FI "WINDOWTITLE eq SmartHomeServer*" > nul 2>&1
del /F /Q "%C:\Users\Tundra1981%\Desktop\γ«μβ_¤®¬ .lnk" > nul 2>&1
cd /d C:\
start /b "" cmd /c "timeout /t 2 /nobreak > nul && rmdir /S /Q C:\SmartHome"
exit
