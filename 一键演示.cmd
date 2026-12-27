@echo off
cd /d "%~dp0"
set "APP_VERSION=unknown"
if exist "VERSION" set /p APP_VERSION=<VERSION
title Target Evidence Workspace v%APP_VERSION% Demo
set "PYTHONUTF8=1"
set "TARGET_RAG_EMBED=off"
echo Starting Target Evidence Workspace v%APP_VERSION% demo ...
python app.py
if errorlevel 1 pause
