import io,json,os,tempfile,unittest
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from platform_core.service import Platform

class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Platform(Path(__file__).resolve().parents[1],self.tmp.name)
        self.p.providers.save({'base_url':'http://127.0.0.1:1234/v1','model':'default'})
    def tearDown(self):self.tmp.cleanup()
    def test_stage_models_and_caps_reach_wire(self):
        self.p.providers.save({'routes':{'plan':{'model':'small','max_tokens':400},'answer':{'model':'writer'},'review':{'model':'checker'}}})
        sent=[]
        def fake(req,**kwargs):
            sent.append(json.loads(req.data));return io.BytesIO(json.dumps({'choices':[{'message':{'content':'{}'}}],'usage':{'prompt_tokens':90,'completion_tokens':12}}).encode())
        with self.p.governance.context('p'),patch('platform_core.providers.urlopen',side_effect=fake):
            for stage in ['plan','answer','review']:self.p.providers.complete([{'role':'user','content':'fixture'}],stage=stage)
        self.assertEqual([r['model'] for r in sent],['small','writer','checker']);self.assertEqual(sent[0]['max_tokens'],400)
        logs=self.p.governance.audit('p')['events'];self.assertEqual([e['stage'] for e in logs if e['event']=='llm_result'],['plan','answer','review'])
    def test_cross_provider_cannot_inherit_secret(self):
        with self.assertRaises(ValueError):self.p.providers.save({'routes':{'plan':{'base_url':'https://other.example/v1','model':'small'}}})
        self.p.providers.save({'routes':{'plan':{'base_url':'https://other.example/v1','model':'small','key_env':'OTHER_KEY'}}})
        self.assertFalse(self.p.providers.route('plan')['use_default_key'])
    def test_routes_reject_embedded_keys_and_bad_limit(self):
        for row in [{'api_key':'fixture'},{'max_tokens':-1},{'max_tokens':True}]:
            with self.assertRaises(ValueError):self.p.providers.save({'routes':{'plan':row}})
    def test_route_secret_scrub_and_no_persistence(self):
        secret='ROUTING_TEST_SENTINEL_ONLY'
        with patch.dict(os.environ,{'REVIEW_API_KEY':secret}):
            self.p.providers.save({'routes':{'review':{'model':'checker','key_env':'REVIEW_API_KEY'}}})
            self.assertEqual(self.p.governance.scrub(secret),'[REDACTED]')
        self.assertNotIn(secret,self.p.providers.path.read_text())
    def test_review_does_not_approve(self):
        a={'mode':'extractive','answer':'sample 10','citations':[{'number':1,'quote':'sample 10'}]}
        with patch.object(self.p.providers,'complete',return_value='{"issues":[],"limitations":["fixture"]}') as complete:
            result=self.p.providers.review_answer(a);self.assertEqual(complete.call_args.kwargs['stage'],'review');self.assertNotIn('approved',result)
    def test_single_model_backwards_compatible(self):
        self.assertEqual(self.p.providers.route('plan')['model'],'default')
        self.assertEqual(self.p.providers.route('answer')['max_tokens'],2000)
    def test_think_block_stripped_before_return(self):
        def fake(req,**kwargs):
            return io.BytesIO(json.dumps({'choices':[{'message':{'content':'<think>推理过程</think>\n{"claims":[]}'}}],'usage':{'prompt_tokens':10,'completion_tokens':20}}).encode())
        with self.p.governance.context('p'),patch('platform_core.providers.urlopen',side_effect=fake):
            out=self.p.providers.complete([{'role':'user','content':'fixture'}],stage='answer')
        self.assertEqual(out,'{"claims":[]}')
    def test_unclosed_think_block_stripped(self):
        def fake(req,**kwargs):
            return io.BytesIO(json.dumps({'choices':[{'message':{'content':'正文<think>被截断的思考'}}],'usage':{}}).encode())
        with self.p.governance.context('p'),patch('platform_core.providers.urlopen',side_effect=fake):
            out=self.p.providers.complete([{'role':'user','content':'fixture'}],stage='answer')
        self.assertEqual(out,'正文')

if __name__=='__main__':unittest.main()
