"""Headless software acceptance tests; never accesses the user's browser profile."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ["TARGET_RAG_EMBED"]="off"
from playwright.sync_api import sync_playwright
from rag.store import EvidenceStore
from rag.qa import answer


def main():
    output=ROOT/"experiments/results_v2";shots=output/"screenshots";shots.mkdir(exist_ok=True)
    data=json.loads((ROOT/"widget_data.json").read_text(encoding="utf-8"))
    checks=[];errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(viewport={"width":1440,"height":1000})
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto((ROOT/"靶点梳理助手_离线演示.html").as_uri())
        page.locator('[data-workspace="research"]').click()
        assert page.locator("#targets option").count()==143
        assert page.evaluate("lookup('KRAS G12D')")==None
        checks.append("143 targets present; offline exact resolver rejects wrong variant")
        for key,t in data["targets"].items():
            if not t["examples"]:continue
            page.select_option("#targets",key);page.locator('[data-tab="qa"]').click()
            for q in t["examples"]:
                page.locator("#question").fill(q);page.locator("#ask").click()
                assert t["cached_qa"][q]["a"] in page.locator("#answer").inner_text()
        checks.append("all 12 cached examples render their Python-generated answers")
        page.locator("#question").fill("未缓存的新问题<script>alert(1)</script>");page.locator("#ask").click()
        assert "此问题未包含在离线示例中" in page.locator("#answer").inner_text()
        checks.append("uncached offline question is not guessed or executed")
        page.select_option("#targets","cldn18_2")
        for tab in ["card","numbers","sources","evaluation","qa"]:
            page.locator(f'[data-tab="{tab}"]').click()
            assert page.locator("#view").inner_text()
        page.locator('[data-tab="numbers"]').click();page.screenshot(path=str(shots/"demo_quantitative.png"))
        page.set_viewport_size({"width":390,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        checks.append("five views render; mobile viewport has no page overflow")
        page.set_viewport_size({"width":1440,"height":1000})
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        process=subprocess.Popen([sys.executable,str(ROOT/"app.py"),"--port",str(port),"--no-browser"],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            url=f"http://127.0.0.1:{port}"
            for _ in range(50):
                try:
                    with urllib.request.urlopen(url+"/api/health",timeout=1) as r:assert json.load(r)["ok"]
                    break
                except OSError:time.sleep(.1)
            else:raise RuntimeError("local server did not start")
            cases=json.loads((ROOT/"experiments/datasets/regression.json").read_text(encoding="utf-8"))["qa"]
            stores={}
            for c in cases:
                key=c["target"];stores.setdefault(key,EvidenceStore(key,use_vector=False))
                request=urllib.request.Request(url+"/api/qa",data=json.dumps({"target":key,"question":c["question"]}).encode(),headers={"Content-Type":"application/json"})
                with urllib.request.urlopen(request,timeout=5) as r:received=json.load(r)
                assert received==json.loads(json.dumps(answer(stores[key],c["question"]))), c["id"]
            checks.append("all 50 local API answers equal direct Python answers on current product corpus")
            page.goto(url);page.wait_for_function("live===true");page.locator('[data-workspace="research"]').click();page.locator('[data-tab="qa"]').click()
            page.locator("#question").fill("SPOTLIGHT的样本量是多少");page.locator("#ask").click()
            page.wait_for_function("document.querySelector('#answer').innerText.includes('565')")
            page.screenshot(path=str(shots/"demo_live_qa.png"))
            page.locator("#question").fill("佐妥昔单抗治疗肺癌的数据");page.locator("#ask").click()
            page.wait_for_function("document.querySelector('#answer').innerText.includes('证据不足')")
            checks.append("browser live QA: sample size succeeds and wrong-cancer question is refused")
        finally:
            process.terminate();process.wait(timeout=10)
        report=ROOT/"report/研究汇报_v2.html"
        page.goto(report.as_uri());assert page.locator("img").count()==2
        assert page.evaluate("[...document.images].every(i=>i.complete&&i.naturalWidth>0)")
        page.screenshot(path=str(shots/"report_top.png"))
        page.locator("#results").scroll_into_view_if_needed();page.screenshot(path=str(shots/"report_results.png"))
        checks.append("self-contained report and both figures render")
        assert not errors,errors
        browser.close()
    (output/"ui_checks.json").write_text(json.dumps({"passed":True,"checks":checks,"javascript_errors":errors,"browser":"headless Edge; isolated profile","screenshots":str(shots.relative_to(ROOT))},ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(checks,ensure_ascii=False))


if __name__=="__main__":main()
