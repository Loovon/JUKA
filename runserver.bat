@echo off
echo Starting JUKA development server...
echo Using: %~dp0venv\Scripts\python.exe
echo.
"%~dp0venv\Scripts\python.exe" "%~dp0manage.py" runserver %*
