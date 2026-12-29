@echo off
rem Double-click to start the lab server and open the table screen.
cd /d "%~dp0"
start "" http://localhost:8000/table
where py >nul 2>nul && (py -3 server.py %*) || (python server.py %*)
pause
