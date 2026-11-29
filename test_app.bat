@echo off
setlocal DisableDelayedExpansion

rem Always use the directory containing this file, even when double-clicked.
pushd "%~dp0" >nul 2>&1
if errorlevel 1 (
    echo Could not open the application directory.
    pause
    exit /b 1
)

rem Use the project's virtual environment when available, without activating it.
if exist ".venv\Scripts\python.exe" goto local_python
where python >nul 2>&1
if not errorlevel 1 goto path_python
where py >nul 2>&1
if not errorlevel 1 goto python_launcher

echo Python was not found. Install Python 3.10 or newer and follow README.md.
popd
pause
exit /b 1

:local_python
".venv\Scripts\python.exe" -m document_ocr.menu
goto finished

:path_python
python -m document_ocr.menu
goto finished

:python_launcher
py -3 -m document_ocr.menu
goto finished

:finished
set "menu_exit=%errorlevel%"
popd
if not "%menu_exit%"=="0" (
    echo.
    echo The menu exited with code %menu_exit%. Check the message above.
    echo If dependencies are missing, run:
    echo   py -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
)
exit /b %menu_exit%
