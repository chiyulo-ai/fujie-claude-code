@echo off
rem Purpose: register the AI-watch scheduled task with PowerShell 7 (pwsh), like the rest of the package. A new schedule is a red-line action: run by the user only.
rem Usage: double-click. Exit codes: 0 registered; 1 pwsh not found, nothing registered; 2 failed.
rem Pure ASCII only.
where pwsh >nul 2>nul
if errorlevel 1 (
  echo [register-watch] FAIL pwsh ^(PowerShell 7^) not found on PATH; nothing registered.
  echo [register-watch] FAIL Fix: install PowerShell 7, e.g. winget install --id Microsoft.PowerShell, then open a new window and run this again.
  pause
  exit /b 1
)
pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0Register-Watch.ps1"
set "RC=%errorlevel%"
pause
exit /b %RC%
