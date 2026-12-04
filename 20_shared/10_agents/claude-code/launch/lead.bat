@echo off
rem Purpose: open the lead session (thin shell; logic lives in launch.py)
rem Usage: lead.bat [--card <id or path>] [--name <session>] [--dry-run]   (no argument: resume the lead card owner's session, else open a new lead)
rem Exit codes: 0 launched | 1 refused | 2 failed
if "%~1"=="" (
  python "%~dp0launch.py" lead --resume-owner --show
) else (
  python "%~dp0launch.py" lead --show %*
)
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%
