@echo off
rem Purpose: register the AI-watch scheduled task. A new schedule is a red-line action: run by the user only.
rem Usage: double-click. Exit codes: 0 registered; 2 failed.
rem Pure ASCII only.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Register-Watch.ps1"
pause
