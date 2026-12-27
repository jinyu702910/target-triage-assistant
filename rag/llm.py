# -*- coding: utf-8 -*-
"""可插拔 LLM 后端（演示版默认不使用）。
设置环境变量 TARGET_RAG_LLM=openai 且提供 OPENAI_BASE_URL / OPENAI_API_KEY / TARGET_RAG_MODEL 后，
pipeline 可将「模板组装」替换为「检索证据 → LLM 仅基于证据成文」的完整 RAG。
默认模式（无 key）：模板组装——claim 原文直接拼接，减少改写错误；并不证明外部事实正确。
"""
import os


def llm_available() -> bool:
    return os.environ.get("TARGET_RAG_LLM") == "openai" and bool(os.environ.get("OPENAI_API_KEY"))


def complete(prompt: str) -> str:  # pragma: no cover - 演示默认不走这里
    import json
    import urllib.request

    base = os.environ["OPENAI_BASE_URL"].rstrip("/")
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps({
            "model": os.environ.get("TARGET_RAG_MODEL", "gpt-4o-mini"),
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
        }).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]
