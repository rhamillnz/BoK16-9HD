@echo off
rem Opens the party model comparison page. It needs the dev server, so start it if it is not already running.
cd /d C:\BoK16-9HD
curl -s -o nul http://localhost:5180/compare.html && goto open
start "Model compare server (close to stop)" /min cmd /c "npx vite --port 5180 --strictPort"
:wait
timeout /t 2 /nobreak >nul
curl -s -o nul http://localhost:5180/compare.html || goto wait
:open
start "" http://localhost:5180/compare.html
