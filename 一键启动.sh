#!/usr/bin/env sh
cd "$(dirname "$0")" || exit 1
APP_VERSION=unknown
if [ -r VERSION ]; then IFS= read -r APP_VERSION < VERSION; fi
export TARGET_RAG_EMBED=off
printf '正在启动 靶点梳理助手 v%s ...\n' "$APP_VERSION"
python3 app.py
