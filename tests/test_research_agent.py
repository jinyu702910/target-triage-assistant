import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from platform_core.service import Platform
from platform_core.governance import network_open

ROOT=Path(__file__).resolve().parents[1]
SKILL='---\nname: trial-review\ndescription: Review trial evidence\n---\nKeep citations, units and missing data.'


class ResearchAgentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.p=Platform(ROOT,self.temp.name)
        self.p.providers.save({'model':'fixture-model','base_url':'http://127.0.0.1:1'})
        self.p.library.ingest('p','trial.txt',b'Trial sample size 565. PFS 10.61 months.')
    def tearDown(self):self.temp.cleanup()
    def start(self,**kwargs):
        r=self.p.handle('agent_start',{'project':'p','goal':'Trial sample size',**kwargs})
        self.assertEqual(r['status'],'draft')
        return self.p.handle('agent_plan',{'project':'p','run':r['id'],'plan':r['plan'],'approve':True})
    def step(self,r,tool,args={}):
        with patch.object(self.p.providers,'complete',return_value=json.dumps({'tool':tool,'arguments':args,'summary':'fixture step'})):
            return self.p.handle('agent_step',{'project':'p','run':r['id']})
    def test_plan_required_and_edit_history(self):
        r=self.p.handle('agent_start',{'project':'p','goal':'trial'})
        self.assertEqual(self.p.handle('agent_step',{'project':'p','run':r['id']})['steps'],0)
        r=self.p.handle('agent_plan',{'project':'p','run':r['id'],'plan':['确认样本量'],'approve':True})
        self.assertEqual(r['plan_version'],2);self.assertEqual(len(r['plan_history']),1)
    def test_create_and_invoke_skill(self):
        r=self.start(allow_extensions=True)
        r=self.step(r,'create_skill',{'id':'trial-review','text':SKILL})
        self.assertEqual(r['events'][-1]['status'],'success')
        r=self.step(r,'use_skill',{'key':'installed:trial-review'})
        self.assertEqual(r['skill'],'installed:trial-review')
    def test_plugin_executes_registered_tool(self):
        r=self.start(allow_extensions=True)
        r=self.step(r,'create_plugin',{'id':'trial-review','text':SKILL,'name':'trial','fields':['sample size'],'workflow':[{'tool':'retrieve','arguments':{'question':'$question'}}]})
        r=self.step(r,'run_plugin',{'key':'installed:trial-review','question':'sample size'})
        self.assertTrue(any(e.get('parent')=='run_plugin' and e['status']=='success' for e in r['events']))
        self.assertIn('565',json.dumps(r['events']))
    def test_forbidden_plugin_tool_rejected(self):
        with self.assertRaises(ValueError):self.p.extensions.install_files('trial-review',{'SKILL.md':SKILL.encode(),'plugin.json':json.dumps({'schema':'research-workspace.plugin.v1','id':'trial-review','fields':[],'workflow':[{'tool':'shell','arguments':{}}]}).encode()},{})
    def test_extension_grant_required(self):
        r=self.step(self.start(),'create_skill',{'id':'trial-review','text':SKILL})
        self.assertEqual(r['events'][-1]['status'],'error');self.assertFalse((self.p.data_dir/'extensions/trial-review').exists())
    def test_mcp_exact_grant_and_connection_change(self):
        r=self.start(mcp_grants=[{'name':'local','tool':'read'}])
        with self.assertRaises(ValueError):self.p.agent.call(r,'mcp_call',{'name':'local','tool':'write'})
        self.p.mcp.connections['local']={'transport':'stdio','command':'changed'}
        with self.assertRaises(ValueError):self.p.agent.call(r,'mcp_call',{'name':'local','tool':'read'})
    def test_offline_and_llm_guards(self):
        self.p.handle('policy',{'project':'p','llm':False,'network':False})
        with self.p.governance.context('p'):
            with self.assertRaises(ValueError):network_open('https://example.com')
            with self.assertRaises(ValueError):self.p.providers.complete([])
        a=self.p.handle('audit',{'project':'p'})
        self.assertEqual(a['llm_attempts'],0);self.assertEqual(a['external_attempts'],0)
        self.assertTrue(any(e['event']=='network_blocked' for e in a['events']))
    def test_no_model_extracts_and_review_binds_result(self):
        self.p.handle('policy',{'project':'p','llm':False,'network':False});r=self.start()
        for _ in range(2):r=self.p.handle('agent_step',{'project':'p','run':r['id']})
        self.assertEqual(r['status'],'complete');self.assertEqual(r['last_answer']['mode'],'extractive')
        r=self.p.handle('agent_review',{'project':'p','run':r['id'],'decision':'approved','checks':[True]*5})
        self.assertEqual(len(r['review']['answer_sha256']),64)
        r=self.p.handle('agent_start',{'project':'p','goal':'CLDN18.2 样本量','target':'CLDN18.2'})
        r=self.p.handle('agent_plan',{'project':'p','run':r['id'],'plan':r['plan'],'approve':True})
        for _ in range(3):r=self.p.handle('agent_step',{'project':'p','run':r['id']})
        self.assertEqual(r['status'],'complete');self.assertEqual(r['events'][0]['status'],'success')
        self.assertIn('内置证据摘编',r['last_answer']['answer'])
    def test_crash_does_not_replay(self):
        r=self.start();r['status']='executing';self.p.agent.save(r)
        with self.assertRaises(ValueError):self.p.agent.resume('p',r['id'])
        self.assertEqual(self.p.agent.read('p',r['id'])['status'],'needs_review')
    def test_secrets_removed_from_persisted_trace(self):
        secret='TEST_SECRET_FOR_REDACTION_ONLY';self.p.providers.keys['llm']=secret
        r=self.start();r['events']=[{'tool':'fixture','result':{'authorization':'Bearer '+secret,'text':secret}}];self.p.agent.save(r)
        self.assertNotIn(secret,self.p.agent.path('p',r['id']).read_text(encoding='utf-8'))
    def test_project_scope(self):
        r=self.start()
        with self.assertRaises(FileNotFoundError):self.p.agent.read('other',r['id'])
        with self.assertRaises(ValueError):self.p.agent.read('../p',r['id'])
    def test_step_budget_and_cancel(self):
        r=self.start(limit=1);r=self.step(r,'documents');r=self.p.handle('agent_step',{'project':'p','run':r['id']})
        self.assertEqual(r['status'],'paused');r=self.p.agent.cancel('p',r['id']);self.assertEqual(r['status'],'cancelled')
    def test_github_candidate_fixed_and_install(self):
        r=self.start(allow_extensions=True)
        with patch('platform_core.research_agent.github_json',return_value={'sha':'a'*40,'tree':[{'path':'skills/trial/SKILL.md'}]}):v=self.p.agent.call(r,'github_tree',{'repo':'https://github.com/example/repo','ref':'main'})
        key=v['candidates'][0]['candidate_id']
        with patch.object(self.p.extensions,'github',return_value={'installed':True}) as install:
            self.p.agent.call(r,'install',{'candidate_id':key,'id':'trial-review'})
            self.assertEqual(install.call_args.args[2],'a'*40)
    def test_all_four_modes_enforced(self):
        from platform_core.governance import model_call
        for llm in [False,True]:
            for network in [False,True]:
                self.p.handle('policy',{'project':'p','llm':llm,'network':network})
                with self.p.governance.context('p'):
                    if llm:model_call()
                    else:
                        with self.assertRaises(ValueError):model_call()
                    with patch('platform_core.governance.build_opener') as opener:
                        if network:network_open('https://example.com');self.assertTrue(opener.called)
                        else:
                            with self.assertRaises(ValueError):network_open('https://example.com')
                            self.assertFalse(opener.called)
    def test_template_preserves_original_bytes(self):
        import io,zipfile,base64
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:
            z.writestr('[Content_Types].xml','<Types/>');z.writestr('word/document.xml','<document><oMath>fixture</oMath></document>')
        data=b.getvalue();row=self.p.templates.upload('p','approved.docx',data,'meeting')
        self.assertEqual(base64.b64decode(self.p.templates.get('p',row['id'])['content']),data)
        self.assertEqual(self.p.templates.list('other'),[])
    def test_template_macro_rejected(self):
        import io,zipfile
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:
            z.writestr('[Content_Types].xml','<Types/>');z.writestr('ppt/presentation.xml','<presentation/>');z.writestr('ppt/vbaProject.bin',b'test')
        with self.assertRaises(ValueError):self.p.templates.upload('p','macro.pptx',b.getvalue(),'meeting')

if __name__=='__main__':unittest.main()
