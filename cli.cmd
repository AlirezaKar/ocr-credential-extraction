@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=src"

if /I "%~1"=="web" goto web
if /I "%~1"=="cli" goto cli
if /I "%~1"=="help" goto help
if /I "%~1"=="/?" goto help
if "%~1"=="" goto cli

echo Unknown option: %~1
goto help

:cli
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m dococr.cli
) else (
  python -m dococr.cli
)
goto done

:web
where npm >nul 2>nul
if errorlevel 1 (
  echo Node.js and npm are required to build the browser UI.
  echo Install Node.js, then run: npm install
  goto failed
)
if not exist "node_modules\.bin\esbuild.cmd" (
  echo Installing the browser build tools...
  call npm install
  if errorlevel 1 goto failed
)
echo Building the browser UI...
call npm run build:web
if errorlevel 1 goto failed

if exist ".venv\Scripts\python.exe" (
  set "DOC_OCR_PYTHON=.venv\Scripts\python.exe"
) else (
  set "DOC_OCR_PYTHON=python"
)
"%DOC_OCR_PYTHON%" -c "import flask, easyocr, paddleocr, cv2" >nul 2>nul
if errorlevel 1 (
  echo The Python OCR/web dependencies are missing.
  echo Activate your environment and run:
  echo   python -m pip install -e ".[web]"
  goto failed
)
echo Starting DocOCR at http://localhost:8000
"%DOC_OCR_PYTHON%" -m dococr.webapp
if errorlevel 1 goto failed
goto done

:help
echo Usage:
echo   cli.cmd       Open the existing terminal CLI
echo   cli.cmd cli   Open the existing terminal CLI
echo   cli.cmd web   Build and start the browser UI and OCR pipeline
echo.
echo Before the first web run, install Python dependencies with:
echo   python -m pip install -e ".[web]"
echo The web option installs npm packages and builds the UI automatically.
goto done

:failed
echo.
echo Startup failed. Review the messages above and install any missing dependencies.
pause
:done
endlocal
