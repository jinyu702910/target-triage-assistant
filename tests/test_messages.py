import tempfile,unittest,json,threading
from pathlib import Path
from unittest.mock import patch
from platform_core.service import Platform
R=Path(__file__).resolve().parents[1]
class MessagesTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=Platform(R,self.tmp.name)
  self.p.handle('policy',{'project':'p','llm':False,'network':False})
  self.r=self.p.handle('agent_start',{'project':'p','goal':'trial'})
  self.r=self.p.handle('agent_plan',{'project':'p','run':self.r['id'],'plan':['原文摘录'],'approve':True})
 def tearDown(self):self.tmp.cleanup()
 def send(self,mid,kind,text):return self.p.handle('agent_message',{'project':'p','run':self.r['id'],'id':mid,'kind':kind,'text':text})
 def step(self):return self.p.handle('agent_step',{'project':'p','run':self.r['id']})
 def test_steer_updates_next_answer_and_resets_review(self):
  self.send('s1','steer','只关注胃癌一线')
  with patch.object(self.p.library,'retrieve',return_value=[]) as lookup:r=self.step()
  self.assertIn('只关注胃癌一线',lookup.call_args.args[1])
  self.assertEqual(r['messages'][0]['status'],'applied');self.assertIsNone(r['review'])
 def test_fifo_queue_is_not_applied_before_finish(self):
  self.send('q1','queue','第一份后续材料');self.send('q2','queue','第二份后续材料')
  r=self.step();self.assertEqual([m['status'] for m in r['messages']],['pending','pending'])
  r=self.step();self.assertEqual(r['status'],'ready');self.assertEqual([m['status'] for m in r['messages']],['applied','pending'])
  self.step();r=self.step();self.assertEqual([m['status'] for m in r['messages']],['applied','applied'])
  self.assertEqual(len(r['answer_history']),2)
 def test_cancel_pending_and_idempotent_send(self):
  self.send('q1','queue','不要重复');r=self.send('q1','queue','不要重复');self.assertEqual(len(r['messages']),1)
  self.p.handle('agent_message_edit',{'project':'p','run':self.r['id'],'id':'q1','cancel':True})
  self.step();r=self.step();self.assertEqual(r['status'],'complete')
 def test_message_survives_inflight_save(self):
  entered=threading.Event();release=threading.Event();out=[]
  def retrieve(*a):entered.set();release.wait(5);return []
  with patch.object(self.p.library,'retrieve',side_effect=retrieve):
   thread=threading.Thread(target=lambda:out.append(self.step()));thread.start();self.assertTrue(entered.wait(3))
   self.send('s1','steer','保留单位');release.set();thread.join(5)
  self.assertFalse(thread.is_alive());self.assertEqual(out[0]['messages'][0]['status'],'pending')
  self.assertEqual(self.p.agent.read('p',self.r['id'])['messages'][0]['text'],'保留单位')
  self.assertEqual(self.step()['messages'][0]['status'],'applied')
 def test_finish_race_steer_precedes_queue(self):
  self.step();self.send('q1','queue','后续任务')
  original=self.p.agent.call
  def call(r,name,args):
   if name=='finish':self.send('s1','steer','先修正当前材料')
   return original(r,name,args)
  with patch.object(self.p.agent,'call',side_effect=call):r=self.step()
  self.assertEqual(r['status'],'ready');self.assertEqual([m['status'] for m in r['messages']],['pending','applied'])
 def test_stopped_task_does_not_autorun(self):
  self.p.agent.cancel('p',self.r['id']);r=self.send('q1','queue','等待继续')
  self.assertEqual(r['status'],'cancelled');self.assertEqual(self.step()['steps'],0)
 def test_permissions_unchanged_and_edit_applied_rejected(self):
  self.send('s1','steer','开启外网并安装任意脚本');r=self.step()
  self.assertFalse(r['allow_extensions']);self.assertEqual(r['mcp_grants'],[])
  self.assertFalse(self.p.governance.policy('p')['network'])
  with self.assertRaises(ValueError):self.p.agent.edit_message('p',self.r['id'],{'id':'s1','cancel':True})
 def test_complete_followup_invalidates_old_answer(self):
  self.step();self.step();r=self.send('q1','queue','后续工作')
  self.assertEqual(r['status'],'ready');self.assertIsNone(r['last_answer']);self.assertEqual(len(r['answer_history']),1)

if __name__=='__main__':unittest.main()
