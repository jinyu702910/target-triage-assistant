@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "APP_VERSION=unknown"
if exist "VERSION" set /p APP_VERSION=<VERSION
title 靶点梳理助手 v%APP_VERSION% 一键评测
set PYTHONUTF8=1
set TARGET_RAG_EMBED=off
echo 正在检查 v%APP_VERSION% 的版本入口一致性 ...
python experiments\check_version_consistency.py
if errorlevel 1 (
    pause
    exit /b 1
)
echo 正在运行 v%APP_VERSION% 当前程序的冻结评测与完整测试 ...
python experiments\evaluate_v2.py
python -m unittest discover -s tests -v
pause
