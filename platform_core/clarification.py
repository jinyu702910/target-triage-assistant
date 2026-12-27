"""Versioned requirements before planning; inspired by AI Hero's grill-me.

This is an application workflow, not a copy or installation of that skill.
User answers remain authoritative. Model output can only suggest questions.
"""
import copy
import json
import re
from .library import now

FIELDS={'purpose':'任务目的与受众','scope':'靶点、适应症、人群与线次','sources':'资料范围与证据截止日期','deliverable':'交付形式、篇幅与模板','acceptance':'验收要求','unknowns':'待验证问题与取舍理由'}
ROUNDS=[['purpose','scope'],['sources','deliverable'],['acceptance','unknowns']]
QUESTIONS={'purpose':'用于新人学习、管线判断还是组会汇报？谁会阅读，最后需要做什么决定？','scope':'关注哪个靶点或变体、癌种、人群和治疗线次？哪些内容明确不做？','sources':'使用哪些内部或公开资料，证据截止到何时？这里的描述不会自动改变联网授权。','deliverable':'需要简报、Word内容稿还是PPT大纲？篇幅、截止时间和企业模板有什么要求？','acceptance':'怎样才算完成？请列出必须回答的问题、数值字段和来源要求。','unknowns':'还有什么不知道或需要先做样稿才能决定？写明取舍理由；没有可填“暂无”。'}
REQUIREMENT_CHECK='逐项核对已确认需求、交付要求与待验证问题，并说明未满足项'


class ClarificationMixin:
    def init_requirements(self):
        return {'version':1,'confirmed':False,'fields':{k:'' for k in FIELDS},'round':0,'history':[],'suggestions':None,'started':now()}

    def requirements(self,project,run,data):
        """Save explicit answers; stale tabs cannot overwrite a newer brief."""
        with self.lock:
            r=self.read(project,run)
            if run in self.busy or r['steps'] or r['status'] in ['planning','executing','needs_review']:
                raise ValueError('执行已经开始；如需更改需求，请新建任务，保留本次记录')
            q=r.get('requirements') or self.init_requirements()
            if data.get('version')!=q['version']:raise ValueError('需求已更新，请重新打开任务后修改')
            values=data.get('fields')
            if not isinstance(values,dict) or set(values)!=set(FIELDS) or not all(isinstance(v,str) and len(v)<=400 for v in values.values()):
                raise ValueError('请填写完整需求卡，每项不超过400字')
            q['history'].append({'version':q['version'],'fields':copy.deepcopy(q['fields']),'confirmed':q['confirmed'],'time':now()})
            q['fields']={k:v.strip() for k,v in values.items()};q['version']+=1
            q['confirmed']=data.get('confirm') is True
            if q['confirmed'] and not all(q['fields'][k] for k in FIELDS):
                raise ValueError('请补全需求卡；不确定的项目可明确填“待确认”，不能默认为已解决')
            if data.get('advance') is True:
                if not all(q['fields'][k] for k in ROUNDS[q['round']]):raise ValueError('先回答本轮问题；不知道也可以明确填写')
                q['round']=min(2,q['round']+1)
            if q.get('suggestions'):q.setdefault('suggestion_history',[]).append(q['suggestions'])
            q['suggestions']=None
            r['requirements']=q;r['status']='draft' if q['confirmed'] else 'clarifying'
            r['review']=None;r.pop('ai_review',None);r['last_answer']=None
            if q['confirmed']:
                q['confirmed_at']=now()
                r['plan_history'].append({'version':r['plan_version'],'plan':r['plan']})
                f=q['fields']
                r['plan']=['明确任务边界：'+f['purpose']+'；'+f['scope'],'收集并定位证据：'+f['sources'],'分析证据并保留人群、线次、终点、单位和缺失','组织交付材料：'+f['deliverable'],'逐项验收：'+f['acceptance'],'标注待验证与取舍：'+f['unknowns']]
                r['plan_version']+=1
            self.save(r);return r

    def clarify(self,project,run,data):
        """One optional model call; no tools or auto-confirmation."""
        with self.lock:
            r=self.read(project,run);q=r.get('requirements')
            if run in self.busy or r['steps'] or not q or q['confirmed']:raise ValueError('请先保存尚未确认的需求草稿')
            if data.get('version')!=q['version']:raise ValueError('需求已更新，请重新打开任务')
            snapshot=copy.deepcopy(q);self.busy.add(run)
        try:
            allowed=ROUNDS[snapshot['round']]
            prompt='你是药企研究需求澄清助手。只依据用户已回答的信息追问，不替用户决定、不生成执行计划、不调用工具、不索要密钥。一次最多3个问题，只问本轮允许字段或已回答字段的矛盾，不问依赖尚未回答信息的问题。允许不知道、反驳；版式体验建议先做样稿。输出严格JSON {"questions":["问题"],"conflicts":["取舍或矛盾"],"prototype":"需试做的内容，没有填空字符串"}。不得声称医学核验。'
            payload={'goal':r['goal'],'scenario':r['scenario'],'answers':snapshot['fields'],'current_fields':{k:FIELDS[k] for k in allowed},'previous_questions':[x.get('questions',[]) for x in snapshot.get('suggestion_history',[])[-2:]]}
            raw=self.p.providers.complete([{'role':'system','content':prompt},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],stage='clarify')
            try:
                result=json.loads(re.sub(r'^```(?:json)?\s*|\s*```$','',raw.strip()))
                if not isinstance(result,dict) or set(result)!={'questions','conflicts','prototype'}:raise ValueError()
                for k in ['questions','conflicts']:
                    if not isinstance(result[k],list) or len(result[k])>3 or not all(isinstance(x,str) and 0<len(x)<=600 for x in result[k]):raise ValueError()
                if not isinstance(result['prototype'],str) or len(result['prototype'])>1000:raise ValueError()
            except (TypeError,ValueError):raise ValueError('澄清模型未返回有效问题；已保存的需求保留，请重试或使用本地问题') from None
            with self.lock:
                latest=self.read(project,run)
                if latest['requirements']['version']!=snapshot['version']:raise ValueError('需求已更新，本次问题已过期')
                latest['requirements']['suggestions']={**result,'based_on_version':snapshot['version'],'model':self.p.providers.route('clarify')['model'],'time':now()}
                self.save(latest);return latest
        finally:
            with self.lock:self.busy.discard(run)

    def requirement_context(self,r):
        q=r.get('requirements',{})
        return {'version':q.get('version'),'fields':q.get('fields',{})} if q.get('confirmed') else None

    def review_checks(self,r):
        from .governance import SCENARIOS
        from .messages import MESSAGE_CHECK
        return SCENARIOS[r['scenario']]['checks']+([REQUIREMENT_CHECK] if self.requirement_context(r) else [])+([MESSAGE_CHECK] if self.message_context(r) else [])
