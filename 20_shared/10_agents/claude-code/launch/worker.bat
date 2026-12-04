@echo off
rem Purpose: open a worker session for one card (thin shell; logic lives in launch.py)
rem Usage: worker.bat <card id or path> [--type builder] [more args]
rem Exit codes: 0 launched | 1 refused or no card given | 2 failed
set "CARD=%~1"
if "%CARD%"=="" set /p "CARD=Card id or path: "
if "%CARD%"=="" (
  echo No card given.
  pause
  exit /b 1
)
shift
python "%~dp0launch.py" worker --card "%CARD%" %1 %2 %3 %4 %5 %6
set "RC=%errorlevel%"
if not "%RC%"=="0" pause
exit /b %RC%
