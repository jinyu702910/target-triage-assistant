"""Application-level execution modes, minimal audit, secret filtering and plans."""
import contextvars
import hashlib
import json
import os
import re
import threading
from contextlib import contextmanager
from urllib.parse import urlparse
from urllib.request import build_opener,HTTPRedirectHandler
from .library import identifier,now

ACTIVE=contextvars.ContextVar('research_policy',default=None)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('外部连接重定向已拒绝，请使用最终服务地址')


def network_open(request,*args,**kwargs):
    url=request if isinstance(request,str) else request.full_url
    host=urlparse(url).hostname;local=host in ['localhost','127.0.0.1','::1']
    ctx=ACTIVE.get()
    if ctx:
        g,project,policy=ctx
        if not local and not policy['network']:
            g.log(project,'network_blocked',host=host);raise ValueError('当前项目处于离线模式，外网请求已阻断')
        g.log(project,'network_attempt',host=host,external=not local)
    try:
        if host in ['open.feishu.cn']:
            response=build_opener().open(request,*args,**kwargs)
        else:
            response=build_opener(NoRedirect()).open(request,*args,**kwargs)
        if ctx:g.log(project,'network_result',host=host,status='connected',external=not local)
        return response
    except Exception as exc:
        if ctx:g.log(project,'network_result',host=host,status='error',external=not local,reason=type(exc).__name__,http_code=getattr(exc,'code',None),detail=str(getattr(exc,'reason',''))[:160])
        raise


def model_call():
    ctx=ACTIVE.get()
    if ctx:
        g,project,policy=ctx
        if not policy['llm']:
            g.log(project,'llm_blocked');raise ValueError('当前项目未允许调用大模型')
        g.log(project,'llm_attempt')


SCENARIOS={
 'target':{'name':'新人读懂肿瘤靶点','plan':['确认基因、变体、物种与目标癌种','解释生物学机制与成药逻辑','整理代表药物、试验人群与主要终点','核对数值、单位、置信区间与原始出处','形成新人简报和待核验清单'],'checks':['身份与变体无混淆','人群和线次匹配','指标单位及区间核对','每条核心结论有原文支持','缺失与不确定性清楚']},
 'pipeline':{'name':'药物管线调研','plan':['明确适应症、药物类别和截止日期','收集试验与监管资料','整理阶段、方案、人群和终点','检查跨研究不可比因素','生成管线汇报与缺失清单'],'checks':['截止日期明确','研发阶段来源可回查','监管状态独立核验','不直接跨试验排名','缺失记录保留']},
 'meeting':{'name':'组会与研发汇报','plan':['确认听众、时长和需要回答的问题','选择企业Word或PPT模板','从项目资料整理结论与证据','区分事实、解释和下一步建议','完成内容审核后导出'],'checks':['适合目标听众','数字与引用复核','模板版本正确','敏感信息已复核','建议与事实分开']}
}


class Governance:
    def __init__(self,platform):
        self.p=platform;self.root=platform.data_dir/'governance';self.root.mkdir(exist_ok=True);self.lock=threading.RLock()
    def scrub(self,value):
        secrets=list(self.p.providers.keys.values())
        for key in ['key_env','web_key_env']:
            v=os.getenv(self.p.providers.config.get(key,''),'')
            if v:secrets.append(v)
        for c in self.p.mcp.connections.values():
            v=os.getenv(c.get('token_env',''),'')
            if v:secrets.append(v)
        for route in self.p.providers.config.get('routes',{}).values():
            v=os.getenv(route.get('key_env',''),'')
            if v:secrets.append(v)
        def clean(v):
            if isinstance(v,dict):return {k:('[REDACTED]' if re.fullmatch(r'(?i)(api[_-]?key|authorization|password|secret|access_token|llm_key|web_key)',k) else clean(x)) for k,x in v.items()}
            if isinstance(v,list):return [clean(x) for x in v]
            if isinstance(v,str):
                for secret in secrets:
                    if secret:v=v.replace(secret,'[REDACTED]')
                v=re.sub(r'(?i)Bearer\s+[A-Za-z0-9._~+/=-]+','Bearer [REDACTED]',v)
                return re.sub(r'\b(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{12,}','[REDACTED]',v)
            return v
        return clean(value)
    def policy(self,project):
        identifier(project);p=self.root/(project+'.json')
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {'llm':True,'network':True}
    def save_policy(self,project,data):
        identifier(project)
        if any(type(data.get(k)) is not bool for k in ['llm','network']):raise ValueError('模式开关必须为布尔值')
        v={k:data[k] for k in ['llm','network']}
        with self.lock:(self.root/(project+'.json')).write_text(json.dumps(v),encoding='utf-8')
        self.log(project,'policy_change',**v);return v
    def log(self,project,event,**details):
        identifier(project);row=self.scrub({'time':now(),'event':event,**details})
        with self.lock:
            with (self.root/(project+'.jsonl')).open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    def audit(self,project):
        identifier(project);path=self.root/(project+'.jsonl')
        rows=[json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
        return {'policy':self.policy(project),'events':rows[-500:],'total':len(rows),'llm_attempts':sum(r['event']=='llm_attempt' for r in rows),'external_attempts':sum(r['event']=='network_attempt' and r.get('external',False) for r in rows),'scope':'应用自身入口的尝试日志，不是操作系统网络抓包；本地HTTP不计外网；已开始的请求不能被模式切换追溯撤回。'}
    @contextmanager
    def context(self,project):
        token=ACTIVE.set((self,project,self.policy(project)))
        try:yield
        finally:ACTIVE.reset(token)
