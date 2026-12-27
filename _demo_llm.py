# -*- coding: utf-8 -*-
"""真实模型演示：配置 deepseek-flash → 上传资料 → 带引用回答 → 查看审计用量。
密钥只经环境变量传入服务端内存，不落盘、不入日志。"""
import base64, json, os, sys, urllib.request

BASE = "http://127.0.0.1:8777/api"
KEY = os.environ["DEEPSEEK_KEY"]

def post(path, payload):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())

# 1) 配置模型（密钥仅存服务进程内存）
st = post("/platform/settings", {"project": "demo", "base_url": "https://api.deepseek.com/v1",
                                 "model": "deepseek-flash", "key_env": "DEEPSEEK_API_KEY",
                                 "llm_key": KEY})
print("== 配置状态 ==")
print(json.dumps({k: v for k, v in st.items() if k in ["base_url", "model", "llm_key_present", "key_storage"]},
                 ensure_ascii=False, indent=1))

# 2) 上传一份靶点资料（内容来自本系统 NECTIN4 语料摘编）
doc = """NECTIN4（nectin cell adhesion molecule 4）是一种细胞黏附分子。
Open Targets 收录 NECTIN4 相关疾病/表型 292 项（证据加权关联）。
ENFORTUMAB VEDOTIN 是靶向 NECTIN4 的抗体偶联药物（ADC），最高阶段已获批，适应症包括尿路上皮癌。
Open Targets 可成药性评估显示 NECTIN4 在抗体模态下具有支持性证据。
"""
up = post("/platform/upload", {"project": "demo", "name": "NECTIN4笔记.txt",
                               "content": base64.b64encode(doc.encode("utf-8")).decode()})
print("== 上传 ==", up.get("name"), up.get("chunks", "?"), "个分块")

# 3) 带引用回答（answer 路由，真实模型调用）
ans = post("/platform/ask", {"project": "demo",
                             "question": "NECTIN4 的已获批药物是什么？属于什么药物类型？"})
print("== 回答 ==")
print(json.dumps(ans, ensure_ascii=False, indent=1))

# 4) 读取审计日志中的模型调用记录
au = post("/platform/audit", {"project": "demo"})
llm_events = [e for e in au["events"] if e["event"] in ("llm_dispatch", "llm_result", "llm_blocked")]
print("== 审计日志（模型调用） ==")
print(json.dumps(llm_events, ensure_ascii=False, indent=1))
