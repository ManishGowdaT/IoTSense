@echo off
"%~dp0backend\.venv\Scripts\python.exe" "%~dp0tools\run_integrated_workspace.py" --all
exit /b %errorlevel%
