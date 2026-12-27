"""Public Europe PMC search; fixed upstream, no credentials or arbitrary URLs."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request
from platform_core.governance import network_open as urlopen


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts=[]

    def handle_data(self, data):
        self.parts.append(data)


def plain(value):
    p=PlainText();p.feed(str(value or ''));return ' '.join(p.parts)


def search(query, year='', open_access=False):
    if not isinstance(query,str) or not query.strip() or len(query)>500:
        raise ValueError('请输入1–500字的文献检索式。')
    if year and not re.fullmatch(r'(19|20)\d{2}',str(year)):
        raise ValueError('起始年份格式不正确。')
    query=query.strip()
    terms=['('+query+')']
    if year:terms.append(f'FIRST_PDATE:[{year}-01-01 TO 2099-12-31]')
    if open_access:terms.append('OPEN_ACCESS:Y')
    actual=' AND '.join(terms)
    url='https://www.ebi.ac.uk/europepmc/webservices/rest/search?'+urlencode({'query':actual,'format':'json','resultType':'core','pageSize':20})
    with urlopen(Request(url,headers={'User-Agent':'TargetEvidenceResearch/2.1','Accept':'application/json'}),timeout=20) as response:
        raw=json.loads(response.read(8_000_000))
    results=[]
    for r in raw.get('resultList',{}).get('result',[]):
        source=str(r.get('source',''));ident=str(r.get('id',''))
        if not re.fullmatch(r'[A-Za-z0-9_-]+',source) or not re.fullmatch(r'[A-Za-z0-9_.-]+',ident):continue
        pmcid=str(r.get('pmcid',''))
        results.append({'id':source+':'+ident,'title':plain(r.get('title')),'authors':plain(r.get('authorString')),
                        'year':str(r.get('pubYear','')),'journal':plain(r.get('journalInfo',{}).get('journal',{}).get('title')),
                        'abstract':plain(r.get('abstractText')),'doi':str(r.get('doi','')),
                        'url':f'https://europepmc.org/article/{source}/{ident}',
                        'fulltext':f'https://europepmc.org/articles/{pmcid}' if re.fullmatch(r'PMC\d+',pmcid) else '',
                        'open_access':r.get('isOpenAccess')=='Y'})
    return {'source':'Europe PMC','query':actual,'hit_count':raw.get('hitCount',0),'results':results,'limit':20,
            'note':'公开文献索引结果；未经过项目筛选或独立临床核验，不自动加入问答语料。'}
