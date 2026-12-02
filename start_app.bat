@echo off
setlocal
cd /d "%~dp0"

echo Starting the DocOCR web app (frontend and backend)...
echo.
call "%~dp0cli.cmd" web

endlocal
