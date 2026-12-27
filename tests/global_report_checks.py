"""Read-only artifact checks: no algorithm re-evaluation or user browser access."""
import hashlib
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
report=ROOT/'report/靶点梳理助手_全局实验报告_v3.2.html'
manifest=json.loads((ROOT/'report/teaching_source_manifest.json').read_text(encoding='utf-8'))
for path,digest in manifest['sources'].items():
    assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==digest,path
shots=ROOT/'experiments/results_v2/screenshots';shots.mkdir(exist_ok=True)
errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1000})
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(report.as_uri())
    assert '可迁移性与跨场景产品验证' in page.locator('#discussion').inner_text()
    assert '迁移量化评估计划' in page.locator('#discussion').inner_text()
    assert page.title()=='靶点梳理助手 · 全局实验报告 v3.2'
    assert page.locator('math').count()==9
    assert page.locator('merror').count()==0
    assert page.evaluate('[...document.querySelectorAll("math")].every(m=>m.getBoundingClientRect().height>10)')
    assert page.evaluate('[...document.querySelectorAll("#toc a")].every(a=>document.querySelector(a.getAttribute("href")))')
    assert page.evaluate('[...document.images].every(i=>i.complete&&i.naturalWidth>0)')
    page.screenshot(path=str(shots/'global_report_top.png'))
    page.locator('#experiment-design').scroll_into_view_if_needed();page.locator('math').nth(3).scroll_into_view_if_needed()
    page.screenshot(path=str(shots/'global_report_math.png'))
    page.locator('#quantitative-results').scroll_into_view_if_needed();page.screenshot(path=str(shots/'global_report_results.png'))
    assert '39/50' in page.locator('#quantitative-results').inner_text()
    assert '49/50' in page.locator('#quantitative-results').inner_text()
    assert page.locator('#code-appendix .codebox').count()>25
    page.locator('#collapse-code').click();assert page.locator('.codebox[open]').count()==0
    page.locator('#expand-code').click();assert page.locator('.codebox[open]').count()==page.locator('.codebox').count()
    page.locator('#collapse-code').click()
    page.locator('figure img').first.click();assert page.locator('#figure-dialog').is_visible();page.keyboard.press('Escape');assert not page.locator('#figure-dialog').is_visible()
    page.set_viewport_size({'width':390,'height':844});page.goto(report.as_uri())
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.locator('.mobile-toc summary').click();assert page.locator('.mobile-toc a').first.is_visible()
    page.locator('.mobile-toc summary').click();page.locator('math').nth(2).scroll_into_view_if_needed()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.screenshot(path=str(shots/'global_report_mobile.png'))
    assert not errors,errors
    browser.close()
data={'passed':True,'scope':'global report artifact only','source_hashes_checked':len(manifest['sources']),
      'native_mathml_formulas':9,'checks':['all TOC anchors resolve','all images render','global result denominators retained','code expansion and collapse','lightbox and Escape','desktop/mobile layout'],'javascript_errors':errors}
(ROOT/'experiments/results_v2/global_report_checks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(data,ensure_ascii=False))
