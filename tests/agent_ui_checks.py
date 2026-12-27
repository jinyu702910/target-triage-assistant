"""Agent UI and full HTTP model/tool loop against a deterministic local fixture."""
import base64,json,socket,subprocess,sys,tempfile,threading,time,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]

class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        c=json.loads(body['messages'][-1]['content'])
        if '预审员' in body['messages'][0]['content']:
            v={'issues':[],'limitations':['本地兼容接口夹具，不代表医学审核']}
        elif 'evidence' in c:
            e=c['evidence'][0];v={'claims':[{'text':e['text'],'citations':[{'id':e['id'],'quote':e['text']}]}],'missing':[]}
        else:
            steps=[e['tool'] for e in c['recent_activity']]
            if 'create_plugin' not in steps:
                v={'tool':'create_plugin','summary':'创建样本量核验流程（本地测试接口）','arguments':{'id':'trial-agent','name':'试验核验','fields':['样本量','原文'],'text':'---\nname: trial-agent\ndescription: Preserve trial evidence\n---\nPreserve units and source quotations.','workflow':[{'tool':'retrieve','arguments':{'question':'$question'}},{'tool':'answer','arguments':{'question':'$question'}}]}}
            elif 'run_plugin' not in steps:v={'tool':'run_plugin','summary':'调用刚创建的工作流，检索并生成引用回答','arguments':{'key':'installed:trial-agent','question':'sample size'}}
            else:v={'tool':'finish','summary':'保存研究结果','arguments':{}}
        raw=json.dumps({'choices':[{'message':{'content':json.dumps(v)}}],'usage':{'prompt_tokens':80,'completion_tokens':20,'total_tokens':100}}).encode()
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)

def main():
    out=ROOT/'experiments/results_v2';shots=out/'screenshots';errors=[]
    with tempfile.TemporaryDirectory() as tmp:
        fixture=ThreadingHTTPServer(('127.0.0.1',0),Fixture);threading.Thread(target=fixture.serve_forever,daemon=True).start()
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        proc=subprocess.Popen([sys.executable,str(ROOT/'app.py'),'--port',str(port),'--data-dir',tmp,'--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1).close();break
                except OSError:time.sleep(.1)
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel='msedge',headless=True);page=b.new_page(viewport={'width':1440,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{port}');page.wait_for_function('live===true');page.locator('[data-workspace="platform"]').click();page.locator('#upload-file').wait_for()
                page.evaluate("async args=>{await platformAPI('settings',{base_url:args.url,model:'agent-fixture'});await platformAPI('upload',{name:'trial.txt',content:args.text})}",{'url':f'http://127.0.0.1:{fixture.server_port}/v1','text':base64.b64encode(b'Trial sample size 565. PFS 10.61 months.').decode()})
                page.locator('[data-platform-tab="settings"]').click();page.locator('#save-routes').wait_for()
                for stage,model in [('plan','planner-fixture'),('answer','writer-fixture'),('review','reviewer-fixture')]:page.locator(f'[data-route="{stage}"][data-field="model"]').fill(model)
                page.locator('#save-routes').click();page.wait_for_function("document.querySelector('#platform-message').innerText.includes('分工已保存')")
                page.locator('#save-routes').scroll_into_view_if_needed();page.screenshot(path=str(shots/'model_routing.png'))
                page.locator('[data-platform-tab="agent"]').click();page.locator('#agent-goal').fill('Review trial sample size');page.locator('#agent-create').click();page.locator('#agent-plan').wait_for();page.locator('#agent-plan').fill('检索试验样本量\n保留原文与单位\n生成有引用的回答并审核')
                page.locator('#agent-go').click();page.wait_for_function("currentAgentRun?.status==='complete' && !agentLoop",timeout=30000)
                assert '565' in page.locator('#agent-run').inner_text();assert 'run_plugin' in page.locator('#agent-run').inner_text()
                assert page.evaluate("currentAgentRun.last_answer.model==='writer-fixture'")
                page.locator('#agent-ai-review').click();page.wait_for_function("currentAgentRun.ai_review?.model==='reviewer-fixture'")
                audit=page.evaluate("async()=>await platformAPI('audit')")
                assert {e.get('stage') for e in audit['events'] if e['event']=='llm_result'}=={'plan','answer','review'}
                for x in page.locator('[data-review]').all():x.check()
                page.locator('#review-pass').click();page.wait_for_function("currentAgentRun?.review?.decision==='approved'")
                page.screenshot(path=str(shots/'agent_plan_review.png'))
                run=page.evaluate('currentAgentRun');assert len(run['events'])>=5
                page.locator('[data-platform-tab="governance"]').click();page.locator('#audit-llm').uncheck();page.locator('#audit-network').uncheck();page.locator('#audit-save').click();page.wait_for_function("document.querySelector('#audit-llm')?.checked===false")
                blocked=page.evaluate("async()=>{try{await platformAPI('web',{query:'trial'});return false}catch(e){return true}}")
                assert blocked
                page.screenshot(path=str(shots/'agent_audit.png'))
                page.locator('[data-platform-tab="agent"]').click();page.locator('#agent-goal').fill('sample size');page.locator('#agent-create').click();page.locator('#agent-plan').wait_for();page.locator('#agent-go').click();page.wait_for_function("currentAgentRun?.status==='complete'&&!agentLoop")
                assert page.evaluate("currentAgentRun.last_answer.mode==='extractive'")
                page.set_viewport_size({'width':390,'height':844})
                for tab in ['agent','governance','templates','settings']:
                    page.locator(f'[data-platform-tab="{tab}"]').click();page.locator('#platform-body .panel').first.wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),tab
                assert not errors,errors;b.close()
        finally:proc.terminate();proc.wait(timeout=10);fixture.shutdown();fixture.server_close()
    result={'passed':True,'checks':['editable plan approval and history','local HTTP model decisions create and invoke workflow plugin','registered retrieval and cited answer execute','stage routing UI, writer model, reviewer model and per-stage token audit','result-linked manual review','offline network blocking','no-model original excerpt flow','agent/audit/template/routing mobile layout'],'llm_validation':'deterministic local compatibility fixture; not a live model capability benchmark','javascript_errors':errors}
    (out/'agent_ui_checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
