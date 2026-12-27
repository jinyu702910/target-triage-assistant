"""End-to-end extension UI checks against local protocol fixtures, not a paid LLM."""
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from platform_core.mcp_client import MCPClient


class Fixture(BaseHTTPRequestHandler):
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path=='/v1/chat/completions':
            context=json.loads(body['messages'][-1]['content']);c=context['evidence'][0]
            text=c['text'] if 'fabricate' not in context['question'] else 'The sample size is 999999.'
            answer={'claims':[{'text':text,'citations':[{'id':c['id'],'quote':c['text']}]}],'missing':[]}
            payload={'choices':[{'message':{'content':json.dumps(answer)}}]}
        else:
            method=body['method']
            if method=='notifications/initialized':self.send_response(204);self.end_headers();return
            if method=='initialize':result={'protocolVersion':'2025-03-26','capabilities':{'tools':{}},'serverInfo':{'name':'fixture','version':'1'}}
            elif method=='tools/list':result={'tools':[{'name':'echo','description':'Fixture echo tool','inputSchema':{'type':'object'}}]}
            else:result={'content':[{'type':'text','text':'Fixture MCP result'}]}
            payload={'jsonrpc':'2.0','id':body['id'],'result':result}
        data=json.dumps(payload).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)))
        if self.path=='/mcp':self.send_header('Mcp-Session-Id','fixture-session')
        self.end_headers();self.wfile.write(data)
    def log_message(self,*a):pass


def main():
    out=ROOT/'experiments/results_v2';shots=out/'screenshots';checks=[];errors=[]
    with tempfile.TemporaryDirectory() as tmp:
        data_dir=Path(tmp)/'data';fixture=ThreadingHTTPServer(('127.0.0.1',0),Fixture);threading.Thread(target=fixture.serve_forever,daemon=True).start()
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        proc=subprocess.Popen([sys.executable,str(ROOT/'app.py'),'--port',str(port),'--data-dir',str(data_dir),'--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1).close();break
                except OSError:time.sleep(.1)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='msedge',headless=True);page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{port}');page.wait_for_function('live===true');page.locator('[data-workspace="platform"]').click();page.locator('#upload-file').wait_for()
                page.locator('#upload-file').set_input_files({'name':'trial.md','mimeType':'text/markdown','buffer':b'Trial A sample size was 565 participants. PFS was 10.61 months.'});page.locator('#upload-submit').click()
                page.wait_for_function("document.querySelector('#document-list').innerText.includes('trial.md')")
                page.locator('#library-question').fill('sample size');page.locator('#library-retrieve').click();page.wait_for_function("document.querySelector('#library-result').innerText.includes('565')")
                page.locator('[data-platform-tab="settings"]').click();page.locator('#provider-base').fill(f'http://127.0.0.1:{fixture.server_port}/v1');page.locator('#provider-model').fill('fixture-model');page.locator('#provider-key').fill('test-only-secret');page.locator('#save-providers').click();page.wait_for_function("document.querySelector('#platform-message').innerText.includes('配置已保存')")
                self_config=(data_dir/'connections.json').read_text();assert 'test-only-secret' not in self_config
                page.locator('[data-platform-tab="library"]').click();page.locator('#library-question').fill('sample size');page.locator('#library-ask').click();page.wait_for_function("document.querySelector('#library-result').innerText.includes('llm_grounded')")
                assert '565' in page.locator('#library-result').inner_text();page.screenshot(path=str(shots/'platform_library_llm_fixture.png'))
                page.locator('#library-question').fill('sample size fabricate');page.locator('#library-ask').click();page.wait_for_function("document.querySelector('#library-result').innerText.includes('blocked')")
                checks.append('Upload, index, original retrieval, compatible-API fixture answer and fabricated number blocking')
                page.locator('#library-skill').select_option('bundled:materials-review');assert '测试温度' in page.locator('#scenario-fields').inner_text()
                page.locator('#library-skill').select_option('bundled:clinical-pipeline');assert '治疗线次' in page.locator('#scenario-fields').inner_text()
                with page.expect_download() as d:page.locator('#library-export').click()
                assert '565' in Path(d.value.path()).read_text(encoding='utf-8')
                checks.append('Scenario selection changes fields; project report export retains citations and history')
                page.locator('[data-platform-tab="skills"]').click();page.locator('#skill-id').fill('acceptance-skill');page.locator('#save-custom-skill').click();page.wait_for_function("document.querySelector('#platform-body').innerText.includes('installed:acceptance-skill')")
                page.locator('#skill-id').fill('acceptance-skill');page.locator('#skill-text').fill('---\nname: acceptance-skill\ndescription: A revised test skill\n---\nOnly cite original evidence.');page.locator('#save-custom-skill').click();page.locator('[data-rollback-extension="installed:acceptance-skill"]').wait_for();page.locator('[data-rollback-extension="installed:acceptance-skill"]').click();page.wait_for_function("document.querySelector('#platform-message').innerText.includes('恢复上一版本')")
                checks.append('Custom skill install, update and UI rollback')
                page.locator('[data-platform-tab="mcp"]').click();page.locator('#mcp-name').fill('local-library');page.locator('#mcp-command').fill(sys.executable);page.locator('#mcp-args').fill(json.dumps([str(ROOT/'mcp_library_server.py'),'--data-dir',str(data_dir)]));page.locator('#mcp-connect').click();page.wait_for_function("document.querySelector('#mcp-existing').innerText.includes('local-library')")
                page.locator('#mcp-discover').click();page.wait_for_function("document.querySelector('#mcp-tool').options.length===3")
                page.locator('#mcp-tool').select_option('search_library');page.locator('#mcp-tool-args').fill(json.dumps({'project':'example','query':'sample size'}));page.locator('#mcp-run').click();page.wait_for_function("document.querySelector('#mcp-result').innerText.includes('565')")
                page.locator('#mcp-save-result').click();page.wait_for_function("document.querySelector('#platform-message').innerText.includes('工具输出')")
                page.screenshot(path=str(shots/'platform_mcp.png'));checks.append('Real STDIO MCP discovery, local document search and explicit save result')
                client=MCPClient(data_dir);client.save('http-fixture',{'transport':'http','url':f'http://127.0.0.1:{fixture.server_port}/mcp'})
                assert client.request('http-fixture','tools/list')['tools'][0]['name']=='echo';assert 'Fixture' in client.request('http-fixture','tools/call',{'name':'echo','arguments':{}})['content'][0]['text']
                checks.append('Streamable HTTP JSON transport initialize, notification, session header and tools calls against fixture')
                page.set_viewport_size({'width':390,'height':844})
                for tab in ['library','web','skills','mcp','settings']:
                    page.locator(f'[data-platform-tab="{tab}"]').click();page.locator('#platform-body .panel').first.wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),tab
                checks.append('All platform views fit mobile viewport without document overflow')
                assert not errors,errors;browser.close()
        finally:proc.terminate();proc.wait(timeout=10);fixture.shutdown();fixture.server_close()
    result={'passed':True,'checks':checks,'javascript_errors':errors,'llm_provider_validation':'local OpenAI-compatible fixture only; no real model credentials supplied','mcp_http_validation':'local JSON transport fixture; OAuth and all third-party servers not certified'}
    (out/'platform_ui_checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
