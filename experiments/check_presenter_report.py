from pathlib import Path
import json,re
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
report=root/'report/全局实验报告_汇报讲解版.html'
raw=report.read_text(encoding='utf-8')
soup=BeautifulSoup(raw,'html.parser')
appendix=soup.select_one('#source-appendix')
assert appendix and len(appendix.select('.codebox'))>10
assert all('阅读注释' in x.get_text() for x in appendix.select('code'))
appendix.decompose()
main=soup.select_one('main').get_text()
assert not re.search(r'SHA256|[a-f0-9]{64}',main)
assert len([h for h in soup.select('h2') if h.get_text().startswith('模块 ')])==23
assert len(soup.select('h3'))==92
assert '143' in main and '85' in main and '39/50' in main and '49/50' in main
assert not re.search(r'sk-[A-Za-z0-9_-]{24,}|ghp_[A-Za-z0-9]{30,}|-----BEGIN .*PRIVATE KEY',raw)
# Compare locally stored credential fields without printing their values.
checked=0
def walk(value):
 global checked
 if isinstance(value,dict):
  for k,v in value.items():
   if re.search(r'api.?key|secret|password|access.?token',k,re.I) and isinstance(v,str) and len(v)>12:
    assert v not in raw, 'Credential found in report'
    checked+=1
   else:walk(v)
 elif isinstance(value,list):
  for v in value:walk(v)
for folder in [root/'workspace_data',root.parent/'pharma_user_data_v32']:
 if folder.exists():
  for f in folder.rglob('*.json'):
   try:value=json.loads(f.read_text(encoding='utf-8-sig'))
   except (ValueError,UnicodeError):continue
   walk(value)
screens=root/'experiments/results_v2/screenshots'
with sync_playwright() as p:
 browser=p.chromium.launch(channel='msedge',headless=True)
 page=browser.new_page(viewport={'width':1440,'height':1000})
 errors=[]
 page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(report.as_uri())
 assert page.locator('.codebox[open]').count()==0
 assert page.locator('main img').evaluate_all('(xs)=>xs.every(x=>x.complete&&x.naturalWidth>0)')
 page.screenshot(path=str(screens/'presenter_top.png'))
 page.get_by_role('heading',name=re.compile('临床量化信息怎样呈现')).scroll_into_view_if_needed()
 page.screenshot(path=str(screens/'presenter_clinical.png'))
 page.locator('main img').first.click()
 assert page.locator('dialog').evaluate('(x)=>x.open')
 page.keyboard.press('Escape')
 page.locator('#expand-source').click()
 assert page.locator('.codebox[open]').count()==page.locator('.codebox').count()
 page.locator('#collapse-source').click()
 assert page.locator('.codebox[open]').count()==0
 page.screenshot(path=str(screens/'presenter_appendix.png'))
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 page.set_viewport_size({'width':390,'height':844})
 page.evaluate('scrollTo(0,0)')
 page.screenshot(path=str(screens/'presenter_mobile.png'))
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 assert page.locator('.mobile-toc').is_visible()
 assert not errors, errors
 browser.close()
print(json.dumps({'modules':23,'subsections':92,'credential_fields_checked':checked,'browser':'passed','privacy':'passed'},ensure_ascii=False))
