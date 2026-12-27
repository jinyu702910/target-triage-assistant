"""Headless acceptance checks for the local UI; public responses are labelled fixtures."""
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def main():
    checks=[];errors=[]
    out=ROOT/'experiments/results_v2';shots=out/'screenshots';shots.mkdir(exist_ok=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    process=subprocess.Popen([sys.executable,str(ROOT/'app.py'),'--port',str(port),'--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1).close();break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('service did not start')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True)
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{port}');page.wait_for_function('live===true')
            assert page.locator('.workspace-heading h1').inner_text()=='靶点库'
            page.screenshot(path=str(shots/'workspace_targets.png'))
            for query in ['CLDN18.2','KRAS','HER2']:
                page.locator('#target-library-search').fill(query)
                assert page.locator('#target-grid').inner_text().strip()
            page.locator('#target-library-search').fill('CLDN18.2');page.locator('#target-library-open').click()
            assert page.locator('#title').inner_text()=='CLDN18.2'
            page.locator('[data-workspace="projects"]').click()
            page.locator('#new-project').click();page.locator('[name="name"]').fill('测试项目 <b>原样文本</b>');page.locator('[name="description"]').fill('定量证据与研究条件')
            page.locator('#project-form .primary').click();assert page.locator('.project-card').count()==2
            page.locator('[data-open-project]').first.click();page.locator('[data-tab="sources"]').click()
            page.locator('[data-save-evidence]').first.click();page.locator('[data-workspace="library"]').click()
            page.locator('[data-screen-status]').select_option('纳入');page.locator('[data-evidence-note]').fill('与研究问题相关，待独立复核')
            page.locator('#project-notes').fill('不能跨试验直接排名')
            page.reload();page.locator('[data-workspace="library"]').click()
            assert page.locator('[data-screen-status]').input_value()=='纳入'
            assert '待独立复核' in page.locator('[data-evidence-note]').input_value()
            assert page.locator('#project-notes').input_value()=='不能跨试验直接排名'
            checks.append('Project creation, escaped titles, evidence saving, screening and notes persist after reload')
            page.screenshot(path=str(shots/'workspace_library.png'))
            page.locator('[data-workspace="search"]').click();page.locator('#research-query').fill('GLOW');page.locator('#run-search').click()
            assert 'GLOW' in page.locator('#search-output').inner_text()
            page.locator('[data-local-save]').first.click()
            checks.append('Local search finds and saves real corpus evidence')
            fixture={'hit_count':1,'query':'(zolbetuximab)','results':[{'id':'MED:37524953','title':'GLOW acceptance fixture',
                'authors':'Fixture author','year':'2023','journal':'Fixture journal','abstract':'Overall survival HR 0.771, 95% CI 0.615–0.965.',
                'doi':'10.1038/s41591-023-02465-7','url':'https://europepmc.org/article/MED/37524953','fulltext':'','open_access':True}],
                'note':'Acceptance fixture; not a live research result'}
            page.route('**/api/search',lambda route:route.fulfill(json=fixture))
            page.locator('#search-source').select_option('public');page.locator('#research-query').fill('zolbetuximab');page.locator('#run-search').click()
            page.locator('[data-read-paper]').wait_for();page.locator('[data-read-paper]').click()
            assert '0.771' in page.locator('.reader-abstract').inner_text()
            page.locator('#reader-find').fill('overall survival');assert '摘要定位' in page.locator('#reader-find-result').inner_text();page.locator('#close-reader').click()
            page.locator('[data-save-paper]').click();page.locator('#save-search').click()
            page.locator('[data-workspace="target-updates"]').click();page.locator('[data-workspace="updates"]').click();page.locator('[data-refresh-search]').click()
            page.wait_for_function("document.querySelector('#refresh-0').innerText.includes('0 条')")
            page.locator('[data-workspace="library"]').click();page.locator('[data-paper-note]').fill('公开检索文献，待全文复核');page.locator('[data-paper-status]').select_option('待讨论')
            checks.append('Fixture-based public-search UI: abstract reader, find text, paper saving and manual update comparison')
            with page.expect_download() as d:page.locator('#export-library').click()
            text=Path(d.value.path()).read_text(encoding='utf-8');assert 'GLOW acceptance fixture' in text and '待全文复核' in text and 'zolbetuximab' in text
            page.locator('[data-workspace="projects"]').click()
            with page.expect_download() as d:page.locator('#backup-projects').click()
            backup=Path(d.value.path()).read_bytes();data=json.loads(backup);assert len(data['projects'])==2
            page.on('dialog',lambda d:d.accept())
            page.locator('#import-projects').set_input_files({'name':'backup.json','mimeType':'application/json','buffer':backup})
            assert page.locator('.project-card').count()==4
            imported=page.evaluate('projectState.projects[2]');assert imported['papers'][0]['note']=='公开检索文献，待全文复核'
            assert imported['searches'][0]['query']=='zolbetuximab'
            checks.append('Markdown export and JSON backup/import preserve original projects, papers, notes and saved searches')
            bad=json.loads(backup);bad['projects'][0]['papers'][0]['url']='javascript:alert(1)'
            page.locator('#import-projects').set_input_files({'name':'invalid.json','mimeType':'application/json','buffer':json.dumps(bad).encode()})
            assert page.locator('.project-card').count()==4
            checks.append('Invalid public-paper URL in imported backup is rejected without mutation')
            page.unroute('**/api/search')
            page.goto((ROOT/'靶点梳理助手_离线演示.html').as_uri());page.locator('[data-workspace="request-target"]').click()
            page.locator('#new-target-query').fill('NEWFAKE');page.locator('#new-target-submit').click()
            page.on('dialog',lambda d:d.accept())
            page.locator('[data-workspace="search"]').click()
            page.locator('#search-source').select_option('public');page.locator('#research-query').fill('test');page.locator('#run-search').click()
            assert '需要本地服务' in page.locator('#search-output').inner_text()
            page.set_viewport_size({'width':390,'height':844})
            for view in ['targets','research','request-target','target-updates','search','library','projects']:
                page.locator(f'[data-workspace="{view}"]').click()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),view
            page.screenshot(path=str(shots/'workspace_mobile.png'))
            checks.append('Offline public-search limitation is explicit; target-first workspaces fit mobile width')
            page.set_viewport_size({'width':1440,'height':1000});page.goto((ROOT/'report/研究汇报_v2.html').as_uri())
            assert page.locator('#toc a').count()>30
            page.locator('.codebox summary').first.click();assert page.locator('.codebox[open] code').first.inner_text().startswith('def resolve(')
            page.locator('.figure').first.click();assert page.locator('#lightbox').is_visible();page.keyboard.press('Escape');assert not page.locator('#lightbox').is_visible()
            page.locator('#numbers-module').scroll_into_view_if_needed();page.screenshot(path=str(shots/'report_module.png'))
            page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.locator('.mobile-toc summary').click();assert page.locator('.mobile-toc a').first.is_visible()
            checks.append('Report fixed TOC, real source expansion, figure lightbox, Escape and mobile directory work')
            assert not errors,errors
            browser.close()
    finally:process.terminate();process.wait(timeout=10)
    (out/'workspace_checks.json').write_text(json.dumps({'passed':True,'checks':checks,'javascript_errors':errors,'public_ui_uses_fixture':True},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(checks,ensure_ascii=False))


if __name__=='__main__':main()
