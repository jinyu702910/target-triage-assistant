import base64,json,socket,subprocess,sys,tempfile,threading,time,urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
R=Path(__file__).resolve().parents[1]
class Fixture(BaseHTTPRequestHandler):
 gate=threading.Event();plans=[]
 def log_message(self,*a):pass
 def do_POST(self):
  b=json.loads(self.rfile.read(int(self.headers['Content-Length'])));c=json.loads(b['messages'][-1]['content'])
  if 'evidence' in c:
   e=c['evidence'][0];v={'claims':[{'text':e['text'],'citations':[{'id':e['id'],'quote':e['text']}]}],'missing':[]}
  else:
   self.plans.append(c);n=len(self.plans)
   if n==1:self.gate.wait(15)
   v={'tool':'finish' if n in [3,5] else 'answer','arguments':{'question':'trial sample'},'summary':'本地消息边界测试'}
  raw=json.dumps({'choices':[{'message':{'content':json.dumps(v)}}]}).encode();self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
def main():
 errors=[]
 with tempfile.TemporaryDirectory() as tmp:
  server=ThreadingHTTPServer(('127.0.0.1',0),Fixture);threading.Thread(target=server.serve_forever,daemon=True).start()
  with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
  proc=subprocess.Popen([sys.executable,str(R/'app.py'),'--port',str(port),'--data-dir',tmp,'--no-browser'],cwd=R,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  try:
   for _ in range(100):
    try:urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1).close();break
    except OSError:time.sleep(.1)
   with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True);page=browser.new_page(viewport={'width':1440,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{port}');page.wait_for_function('live===true');page.locator('[data-workspace="platform"]').click();page.locator('#upload-file').wait_for()
    page.evaluate("async a=>{await platformAPI('settings',{model:'fixture',base_url:a.url});await platformAPI('upload',{name:'trial.txt',content:a.text})}",{'url':f'http://127.0.0.1:{server.server_port}/v1','text':base64.b64encode(b'Trial sample size 565.').decode()})
    page.locator('[data-platform-tab="agent"]').click();page.locator('#agent-goal').fill('trial sample');page.locator('#agent-clarification').uncheck();page.locator('#agent-create').click();page.locator('#agent-go').click();page.wait_for_function('agentLoop===true')
    page.locator('#agent-message').fill('保留原文单位');page.locator('#message-steer').click();page.wait_for_function('currentAgentRun.messages?.length===1')
    page.locator('#agent-message').fill('完成后再准备问答材料');page.locator('#message-queue').click();page.wait_for_function('currentAgentRun.messages?.length===2')
    page.locator('#message-panel').scroll_into_view_if_needed();page.screenshot(path=str(R/'experiments/results_v2/screenshots/messages_pending.png'))
    page.locator('#agent-message').fill('尚未发送的草稿')
    Fixture.gate.set();page.wait_for_function("currentAgentRun.status==='complete'&&!agentLoop",timeout=30000)
    assert page.locator('#agent-message').input_value()=='尚未发送的草稿'
    r=page.evaluate('currentAgentRun');assert [m['status'] for m in r['messages']]==['applied','applied']
    assert r['messages'][0]['before_step']<r['messages'][1]['before_step']
    assert '完成后再准备问答材料' not in json.dumps(Fixture.plans[0],ensure_ascii=False)
    assert len(r['answer_history'])==2
    assert page.locator('[data-review="messages"]').count()==1
    page.set_viewport_size({'width':390,'height':844});page.locator('#message-panel').scroll_into_view_if_needed();page.screenshot(path=str(R/'experiments/results_v2/screenshots/messages_mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');assert not errors,errors
    browser.close()
   print(json.dumps({'messages_browser':'passed','plan_calls':len(Fixture.plans),'draft_retained':True,'steer_before_queue':True}))
  finally:Fixture.gate.set();proc.terminate();proc.wait(timeout=10);server.shutdown();server.server_close()
if __name__=='__main__':main()
