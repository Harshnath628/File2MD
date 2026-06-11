@echo off
title FileToMD
cd /d "%~dp0"

echo.
echo   FileToMD - Upload any file. Get Markdown instantly.
echo   http://127.0.0.1:8080
echo.
echo   Press Ctrl+C to stop.
echo.

start "" "http://127.0.0.1:8080"
"%~dp0..\.venv\Scripts\python.exe" server.py
pause
