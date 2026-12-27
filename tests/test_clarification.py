import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from platform_core.service import Platform
from platform_core.clarification import FIELDS,REQUIREMENT_CHECK

ROOT=Path(__file__).resolve().parents[1]
class ClarificationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=Platform(ROOT,self.tmp.name)
  self.r=self.p.handle('agent_start',{'project':'p','goal':'CLDN18.2新人简报','clarification':True})
  self.fields=dict(purpose='新人学习，听众为研发同学',scope='CLDN18.2胃癌一线，排除二线',sources='上传资料，截止2026年8月',deliverable='两页PPT内容大纲，先做一页样稿',acceptance='包含HR、区间、单位与原文来源',unknowns='模板待确认，不能自行推定')
 def tearDown(self):self.tmp.cleanup()
 def save(self,**kw):
  self.r=self.p.handle('agent_requirements',{'project':'p','run':self.r['id'],'version':self.r['requirements']['version'],'fields':self.fields,**kw});return self.r
 def test_confirmation_gates_execution_and_preserves_unknowns(self):
  with self.assertRaises(ValueError):self.p.handle('agent_plan',{'project':'p','run':self.r['id'],'plan':['run'],'approve':True})
  self.assertEqual(self.p.handle('agent_step',{'project':'p','run':self.r['id']})['steps'],0)
  self.save(confirm=True)
  self.assertIn('模板待确认',self.r['plan'][-1]);self.assertIn(REQUIREMENT_CHECK,self.p.agent.review_checks(self.r))
  self.assertEqual(self.p.agent.requirement_context(self.r)['fields'],self.fields)
 def test_revision_invalidates_confirmation_and_stale_save(self):
  self.save(confirm=True);old=self.r['requirements']['version'];self.save()
  self.assertFalse(self.r['requirements']['confirmed']);self.assertEqual(self.r['status'],'clarifying')
  with self.assertRaises(ValueError):self.save(version=old)
 def test_missing_and_oversize_do_not_modify_saved_brief(self):
  self.fields['scope']=''
  with self.assertRaises(ValueError):self.save(confirm=True)
  self.fields['scope']='x'*401
  with self.assertRaises(ValueError):self.save()
  self.assertEqual(self.p.agent.read('p',self.r['id'])['requirements']['version'],1)
 def test_model_questions_do_not_become_user_answers(self):
  self.save(advance=True)
  result={'questions':['是否先制作一页样稿？'],'conflicts':['范围与两页篇幅需取舍'],'prototype':'一页带引用大纲'}
  with patch.object(self.p.providers,'complete',return_value=json.dumps(result)) as call:
   r=self.p.handle('agent_clarify',{'project':'p','run':self.r['id'],'version':self.r['requirements']['version']})
  self.assertEqual(call.call_args.kwargs['stage'],'clarify')
  payload=json.loads(call.call_args.args[0][1]['content'])
  self.assertEqual(set(payload['current_fields']),{'sources','deliverable'})
  self.assertEqual(r['requirements']['fields'],self.fields);self.assertFalse(r['requirements']['confirmed'])
 def test_invalid_model_result_preserves_brief_and_unlocks(self):
  with patch.object(self.p.providers,'complete',return_value='{"questions": "bad"}'):
   with self.assertRaises(ValueError):self.p.handle('agent_clarify',{'project':'p','run':self.r['id'],'version':1})
  self.assertNotIn(self.r['id'],self.p.agent.busy);self.assertEqual(self.p.agent.read('p',self.r['id'])['requirements']['version'],1)
 def test_no_model_mode_blocks_question_call(self):
  self.p.handle('policy',{'project':'p','llm':False,'network':False})
  with self.assertRaises(ValueError):self.p.handle('agent_clarify',{'project':'p','run':self.r['id'],'version':1})
  self.save(confirm=True)
 def test_execution_lock_and_answer_handoff(self):
  self.save(confirm=True)
  with patch.object(self.p,'handle',return_value={'mode':'llm_grounded'}) as call:
   self.p.agent.call(self.r,'answer',{'question':'临床证据'})
  self.assertIn('两页PPT',call.call_args.args[1]['question'])
  self.r['steps']=1;self.p.agent.save(self.r)
  with self.assertRaises(ValueError):self.save()
 def test_requirement_checks_cannot_be_omitted(self):
  self.save(confirm=True);self.r['status']='complete';self.r['last_answer']={'mode':'extractive','answer':'test'};self.p.agent.save(self.r)
  checks=self.p.agent.review_checks(self.r)
  with self.assertRaises(ValueError):self.p.agent.review('p',self.r['id'],{'decision':'approved','checks':[True]*(len(checks)-1)})
  with self.assertRaises(ValueError):self.p.agent.review('p',self.r['id'],{'decision':'approved','checks':[True]*(len(checks)-1)+[False]})

if __name__=='__main__':unittest.main()
