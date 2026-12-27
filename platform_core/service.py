import base64
from pathlib import Path
from .library import Library
from .providers import Providers
from .extensions import Extensions
from .mcp_client import MCPClient
from .web_search import search
from . import target_expand


class Platform:
    def __init__(self,root,data_dir):
        self.data_dir=Path(data_dir);self.data_dir.mkdir(parents=True,exist_ok=True)
        self.library=Library(self.data_dir/'library');self.providers=Providers(self.data_dir)
        self.extensions=Extensions(self.data_dir,Path(root)/'extensions');self.mcp=MCPClient(self.data_dir)
        from .governance import Governance
        from .research_agent import ResearchAgent
        self.governance=Governance(self);self.agent=ResearchAgent(self)
        from .templates import Templates
        self.templates=Templates(self.data_dir)
        from .feishu import FeishuClient
        self.feishu=FeishuClient(session_path=self.data_dir/'feishu_session.json')
    def handle(self,action,data):
        project=data.get('project','example')
        with self.governance.context(project):
            try:
                value=self._handle(action,data)
                if action not in ['status','agent_get','agent_list','audit']:
                    self.governance.log(project,'operation',action=action,status='success')
                return self.governance.scrub(value)
            except Exception:
                self.governance.log(project,'operation',action=action,status='error');raise
    def _handle(self,action,data):
        project=data.get('project','example')
        if action=='policy':return self.governance.save_policy(project,data)
        if action=='audit':return self.governance.audit(project)
        if action=='scenarios':
            from .governance import SCENARIOS
            return SCENARIOS
        if action=='templates':return {'templates':self.templates.list(project)}
        if action=='template_upload':return self.templates.upload(project,data['name'],base64.b64decode(data['content'],validate=True),data.get('scene',''))
        if action=='template_get':return self.templates.get(project,data['id'])
        if action=='agent_start':return self.agent.start(project,data)
        if action=='agent_message':return self.agent.message(project,data['run'],data)
        if action=='agent_message_edit':return self.agent.edit_message(project,data['run'],data)
        if action=='agent_requirements':return self.agent.requirements(project,data['run'],data)
        if action=='agent_clarify':return self.agent.clarify(project,data['run'],data)
        if action=='agent_list':return {'runs':self.agent.list(project)}
        if action=='agent_get':return self.agent.read(project,data['run'])
        if action=='agent_step':return self.agent.step(project,data['run'])
        if action=='agent_cancel':return self.agent.cancel(project,data['run'])
        if action=='agent_resume':return self.agent.resume(project,data['run'])
        if action=='agent_plan':return self.agent.plan(project,data['run'],data)
        if action=='agent_review':return self.agent.review(project,data['run'],data)
        if action=='agent_ai_review':
            with self.agent.lock:
                r=self.agent.read(project,data['run'])
                if r['status']!='complete':raise ValueError('任务结束后才能预审')
                answer=r.get('last_answer');version=r['plan_version']
            result=self.providers.review_answer(answer,requirements={'initial':self.agent.requirement_context(r),'user_messages':self.agent.message_context(r)})
            with self.agent.lock:
                latest=self.agent.read(project,data['run'])
                if latest['status']!='complete' or latest['plan_version']!=version or latest['last_answer']!=answer:raise ValueError('材料已更新，本次预审已过期，请重新预审')
                latest['ai_review']={**result,'plan_version':version};self.agent.save(latest)
            return latest
        if action in ['mcp_list','mcp_call'] and not self.governance.policy(project)['network']:raise ValueError('离线模式下不运行外部MCP工具')
        if action=='status':return {'providers':self.providers.status(),'extensions':self.extensions.entries(),'mcp':self.mcp.connections,'storage':str(self.data_dir),'capabilities':{'uploads':['pdf','docx','txt','md','html'],'ocr':False,'llm':'OpenAI-compatible chat/completions','mcp':['stdio','streamable_http'],'auto_execute_plugin_scripts':False}}
        if action=='settings':return self.providers.save(data)
        if action=='feishu_status':return self.feishu.status()
        if action=='feishu_settings':return self.feishu.save_settings(data)
        if action=='feishu_test':
            if not self.governance.policy(project)['network']:raise ValueError('离线模式下不验证飞书应用凭证')
            return self.feishu.test_credentials()
        if action=='feishu_oauth_start':return self.feishu.oauth_start(str(data.get('redirect_uri','')))
        if action=='feishu_oauth_finish':return self.feishu.oauth_finish(str(data.get('code_or_url','')),str(data.get('state','')))
        if action=='feishu_export_progress':return self.feishu.export_progress
        if action=='feishu_export_targets':
            if not self.governance.policy(project)['network']:raise ValueError('离线模式下不连接飞书')
            return self.feishu.export_targets()
        if action=='upload':return self.library.ingest(project,data.get('name',''),base64.b64decode(data.get('content',''),validate=True))
        if action=='documents':return {'documents':self.library.documents(project),'history':self.library.history(project)}
        if action=='document':return {'chunks':self.library.read(project,data.get('document',''))}
        if action=='retrieve':return {'chunks':self.library.retrieve(project,data.get('question',''))}
        if action=='ask':
            q=data.get('question','');chunks=self.library.retrieve(project,q)
            result=self.providers.grounded_answer(q,chunks,self.extensions.instructions(data.get('skill','')))
            result=self.governance.scrub(result)
            result['record_id']=self.library.save_answer(project,q,result);return result
        if action=='export':return {'markdown':self.library.export(project)}
        if action=='web':return search(data.get('query',''),self.providers)
        if action=='save_web':
            from urllib.parse import urlparse
            url=data.get('url','')
            if urlparse(url).scheme not in ['http','https']:raise ValueError('网页地址不合法')
            text='标题：'+str(data.get('title',''))+'\n来源：'+url+'\n内容类型：搜索摘要；未读取网页全文。\n'+str(data.get('snippet',''))
            return self.library.ingest(project,'网页检索摘录.txt',text.encode(),source=url)
        if action=='skill_save':return self.extensions.save_skill(data.get('id',''),data.get('text',''))
        if action=='skill_zip':return self.extensions.install_zip(data.get('id',''),base64.b64decode(data.get('content',''),validate=True),data.get('subdir',''))
        if action=='skill_github':return self.extensions.github(data.get('id',''),data.get('repo',''),data.get('ref',''),data.get('subdir',''))
        if action=='skill_toggle':return self.extensions.toggle(data.get('key',''),bool(data.get('enabled')))
        if action=='skill_rollback':return self.extensions.rollback(data.get('key',''))
        if action=='mcp_save':return self.mcp.save(data.get('name',''),data.get('config',{}))
        if action=='mcp_list':return self.mcp.request(data.get('name',''),'tools/list')
        if action=='mcp_call':return self.mcp.request(data.get('name',''),'tools/call',{'name':data.get('tool',''),'arguments':data.get('arguments',{})})
        if action=='mcp_save_result':return self.library.ingest(project,'MCP工具记录.txt',str(data.get('text','')).encode(),source='MCP:'+str(data.get('name','')))
        if action=='target_precheck':return target_expand.precheck(data.get('query',''))
        if action=='target_search':return {'candidates':target_expand.search_candidates(data.get('query',''))}
        if action=='target_create':
            symbol=str(data.get('symbol','')).strip()
            pre=target_expand.precheck(symbol)
            if pre['status']=='exists':
                payload=target_expand.card_payload(pre['key']);payload['existed']=True;return payload
            key,_=target_expand.fetch_and_add(symbol,data.get('aliases') or [],data.get('category','其他'))
            payload=target_expand.card_payload(key);payload['existed']=False;return payload
        if action=='target_card':return target_expand.card_payload(str(data.get('target','')))
        if action=='target_refresh_preview':
            import sys
            sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
            from db import refresh_targets
            syms=data.get('symbols')
            if isinstance(syms,str):syms=[s.strip() for s in syms.split(',') if s.strip()]
            return refresh_targets.refresh_preview(symbols=syms or None)
        if action=='target_refresh_apply':
            import sys
            sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
            from db import refresh_targets
            return refresh_targets.refresh_apply()
        if action in ('evidence_check','evidence_check_all','evidence_candidates',
                      'evidence_ai_review','evidence_approve','evidence_reject'):
            import sys
            sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
            from platform_core import evidence_update
            if action=='evidence_check':
                return evidence_update.check_updates(str(data.get('target','')))
            if action=='evidence_check_all':
                return evidence_update.check_all()
            if action=='evidence_candidates':
                return evidence_update.list_candidates(str(data.get('target','')),
                                                       status=data.get('status') or None)
            if action=='evidence_ai_review':
                return evidence_update.ai_review(str(data.get('target','')),self.providers,
                                                 limit=int(data.get('limit') or 10))
            if action=='evidence_approve':
                return evidence_update.approve_candidate(str(data.get('target','')),
                                                         str(data.get('cid','')),
                                                         entry=data.get('entry'),via='manual')
            if action=='evidence_reject':
                return evidence_update.reject_candidate(str(data.get('target','')),
                                                        str(data.get('cid','')),
                                                        str(data.get('reason','')))
        raise ValueError('不支持的扩展操作')
