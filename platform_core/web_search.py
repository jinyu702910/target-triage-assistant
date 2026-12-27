import json
import os
from urllib.parse import urlencode,urlparse
from urllib.request import Request
from platform_core.governance import network_open as urlopen
from xml.etree import ElementTree as ET


def search(query,providers):
    if not isinstance(query,str) or not query.strip() or len(query)>500:raise ValueError('请输入1–500字检索式')
    config=providers.config
    if config.get('web_provider')=='tavily':
        key=providers.keys.get('web') or os.getenv(config.get('web_key_env','TAVILY_API_KEY'),'')
        if not key:raise ValueError('Tavily搜索尚未配置密钥；可改用无需密钥的Bing RSS')
        req=Request('https://api.tavily.com/search',data=json.dumps({'query':query,'max_results':8,'include_answer':False}).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+key})
        with urlopen(req,timeout=25) as r:raw=json.loads(r.read(3_000_000))
        rows=[{'title':r.get('title',''),'url':r.get('url',''),'snippet':r.get('content','')} for r in raw.get('results',[])]
        provider='Tavily'
    else:
        req=Request('https://www.bing.com/search?'+urlencode({'q':query,'format':'rss'}),headers={'User-Agent':'Mozilla/5.0 EvidenceWorkspace/3.0'})
        with urlopen(req,timeout=20) as r:root=ET.fromstring(r.read(2_000_000))
        rows=[{'title':i.findtext('title',''),'url':i.findtext('link',''),'snippet':i.findtext('description','')} for i in root.findall('.//item')][:10];provider='Bing RSS'
    rows=[r for r in rows if urlparse(r['url']).scheme in ['https','http']]
    return {'provider':provider,'query':query,'results':rows,'scope':'搜索摘要，不是已读取或核验的网页全文；结果受地区、索引和提供方可用性影响'}
