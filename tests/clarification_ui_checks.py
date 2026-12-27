"""Real browser and local compatible provider; no paid or external requests."""
import json,sys,tempfile,threading,subprocess,socket,time,urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
class Fixture(BaseHTTPRequestHandler):
 calls=[]
 def log_message(self,*args):pass
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));self.calls.append(body)
  result={'questions':['两页材料是否先以大纲验收？'],'conflicts':['全面范围与两页篇幅需要取舍'],'prototype':'先做一页样稿'}
  raw=json.dumps({'choices':[{'message':{'content':json.dumps(result)}}],'usage':{'prompt_tokens':90,'completion_tokens':40,'total_tokens':130}}).encode()
  self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
def main():
 shots=ROOT/'experiments/results_v2/screenshots';errors=[]
 with tempfile.TemporaryDirectory() as tmp:
  fixture=ThreadingHTTPServer(('127.0.0.1',0),Fixture);threading.Thread(target=fixture.serve_forever,daemon=True).start()
  with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
  proc=subprocess.Popen([sys.executable,str(ROOT/'app.py'),'--port',str(port),'--data-dir',tmp,'--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  try:
   for _ in range(100):
    try:urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1).close();break
    except OSError:time.sleep(.1)
   with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True);page=browser.new_page(viewport={'width':1440,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{port}');page.wait_for_function('live===true');page.locator('[data-workspace="platform"]').click();page.locator('#upload-file').wait_for()
    page.evaluate("async url=>{await platformAPI('settings',{base_url:url,model:'default-fixture',routes:{clarify:{model:'clarify-fixture',max_tokens:1200}}})}",f'http://127.0.0.1:{fixture.server_port}/v1')
    page.locator('[data-platform-tab="agent"]').click();page.locator('#agent-goal').fill('CLDN18.2新人简报');page.locator('#agent-create').click();page.locator('#brief-next').wait_for()
    assert page.locator('#agent-go').is_disabled()
    fields={'purpose':'新人学习，面向研发同学','scope':'胃癌一线CLDN18.2，排除二线','sources':'上传资料，截至2026年8月','deliverable':'两页PPT内容大纲','acceptance':'HR、区间、单位和原文来源齐全','unknowns':'模板待确认，先看样稿'}
    for k in ['purpose','scope']:page.locator(f'[data-brief="{k}"]').fill(fields[k])
    page.locator('#brief-next').click();page.wait_for_function('currentAgentRun.requirements.round===1')
    page.locator('#brief-ask').click();page.wait_for_function('!!currentAgentRun.requirements.suggestions')
    assert Fixture.calls[-1]['model']=='clarify-fixture'
    assert len(Fixture.calls)==1
    assert page.locator('[data-brief="deliverable"]').input_value()==''
    page.locator('#requirements-panel').scroll_into_view_if_needed();page.screenshot(path=str(shots/'clarification_round.png'))
    for k,v in fields.items():page.locator(f'[data-brief="{k}"]').fill(v)
    page.locator('#brief-confirm').click();page.wait_for_function('currentAgentRun.requirements.confirmed===true')
    assert '两页PPT' in page.locator('#agent-plan').input_value()
    run=page.evaluate('currentAgentRun.id')
    page.reload();page.wait_for_function('live===true');page.locator('[data-workspace="platform"]').click();page.locator('[data-platform-tab="agent"]').click();page.locator(f'[data-agent-open="{run}"]').click();page.locator('#brief-confirm').wait_for()
    assert page.locator('[data-brief="unknowns"]').input_value()==fields['unknowns']
    await_dummy=None
    page.evaluate("async()=>{await platformAPI('policy',{llm:false,network:false})}")
    page.locator('#agent-go').click();page.wait_for_function("currentAgentRun.status==='complete'&&!agentLoop")
    assert page.locator('[data-review]').count()>0
    assert page.get_by_text('逐项核对已确认需求、交付要求与待验证问题，并说明未满足项',exact=False).count()>0
    assert page.locator('#brief-save').is_disabled()
    audit=page.evaluate("async()=>await platformAPI('audit')")
    assert any(e.get('stage')=='clarify' and e.get('event')=='llm_result' for e in audit['events'])
    page.set_viewport_size({'width':390,'height':844});page.locator('#requirements-panel').scroll_into_view_if_needed();page.screenshot(path=str(shots/'clarification_mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    browser.close()
   print(json.dumps({'browser':'passed','model_fixture_calls':len(Fixture.calls),'persistence':True,'requirements_handoff':True,'audit':True}))
  finally:proc.terminate();proc.wait(timeout=10);fixture.shutdown();fixture.server_close()
if __name__=='__main__':main()
