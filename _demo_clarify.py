# -*- coding: utf-8 -*-
"""真实模型演示 2：需求澄清追问（clarify 路由，deepseek-flash）。"""
import json, os, urllib.request

BASE = "http://127.0.0.1:8777/api"
KEY = os.environ["DEEPSEEK_KEY"]

def post(path, payload):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

post("/platform/settings", {"project": "demo", "base_url": "https://api.deepseek.com/v1",
                            "model": "deepseek-flash", "key_env": "DEEPSEEK_API_KEY", "llm_key": KEY})

# 1) 开一个带澄清流程的任务
s, r = post("/platform/agent_start", {"project": "demo", "scenario": "target",
                                      "goal": "给研发新人讲解 CLDN18.2，准备一次组内分享",
                                      "clarification": True})
print("== 任务创建 ==", s, r["status"], "run:", r["id"])
run = r["id"]; ver = r["requirements"]["version"]

# 2) 保存一份只答了一部分的需求草稿（其余明确“待确认”）
s, r = post("/platform/agent_requirements", {"project": "demo", "run": run, "version": ver,
    "fields": {"purpose": "给研发新人讲解 CLDN18.2，用于组内学习分享",
               "scope": "CLDN18.2，胃癌",
               "sources": "待确认", "deliverable": "待确认",
               "acceptance": "待确认", "unknowns": "待确认"}})
print("== 需求草稿 ==", s, "version:", r["requirements"]["version"], "status:", r["status"])
ver = r["requirements"]["version"]

# 3) 调用澄清模型生成追问（真实模型调用）
s, r = post("/platform/agent_clarify", {"project": "demo", "run": run, "version": ver})
print("== 模型追问 ==", s)
print(json.dumps(r["requirements"].get("suggestions"), ensure_ascii=False, indent=1))

# 4) 审计日志
_, au = post("/platform/audit", {"project": "demo"})
llm = [e for e in au["events"] if e["event"] in ("llm_dispatch", "llm_result")]
print("== 本次模型调用审计 ==")
print(json.dumps(llm[-2:], ensure_ascii=False, indent=1))
