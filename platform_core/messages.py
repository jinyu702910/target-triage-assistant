"""Durable user messages applied only at agent step/turn boundaries."""
from .library import identifier,now

MESSAGE_CHECK='新增Steer与Queue要求已逐项核对，未满足内容明确说明'

class MessagesMixin:
    def message(self,project,run,data):
        with self.lock:
            r=self.read(project,run);rows=r.setdefault('messages',[])
            mid=identifier(data.get('id'));kind=data.get('kind');body=data.get('text')
            if kind not in ['steer','queue'] or not isinstance(body,str) or not 0<len(body.strip())<=1000:
                raise ValueError('请选择Steer或Queue，消息需为1–1000字')
            body=body.strip()
            existing=next((m for m in rows if m['id']==mid),None)
            if existing:
                if existing['kind']!=kind or existing['text']!=body:raise ValueError('消息编号已使用，请刷新消息记录')
                return r
            if len(rows)>=40 or sum(len(m['text']) for m in rows if m['status']!='cancelled')+len(body)>8000:
                raise ValueError('本任务消息达到上限，请新建任务以保留清晰上下文')
            rows.append({'id':mid,'kind':kind,'text':body,'status':'pending','created':now()})
            # An idle completed turn can accept a follow-up; draft/stopped tasks
            # still require their normal plan confirmation or explicit resume.
            if r['status']=='complete' and run not in self.busy:
                if kind=='steer':self.apply_steers(r);r['status']='ready'
                else:self.promote_queue(r)
            self.save(r,inbox_update=True);return r

    def edit_message(self,project,run,data):
        with self.lock:
            r=self.read(project,run)
            m=next((x for x in r.get('messages',[]) if x['id']==data.get('id')),None)
            if not m or m['status']!='pending':raise ValueError('消息已生效或已撤回，不能再编辑')
            if data.get('cancel') is True:m['status']='cancelled';m['cancelled_at']=now()
            else:
                body=data.get('text');kind=data.get('kind',m['kind'])
                if kind not in ['steer','queue'] or not isinstance(body,str) or not 0<len(body.strip())<=1000:raise ValueError('消息需为1–1000字')
                if sum(len(x['text']) for x in r['messages'] if x['status']!='cancelled' and x['id']!=m['id'])+len(body.strip())>8000:raise ValueError('消息总长度超过上限')
                m.setdefault('edits',[]).append({'text':m['text'],'kind':m['kind'],'time':now()})
                m['text']=body.strip();m['kind']=kind
            self.save(r,inbox_update=True);return r

    def apply_messages(self,r,rows):
        if not rows:return
        if r.get('last_answer'):
            r.setdefault('answer_history',[]).append({'answer':r['last_answer'],'plan_version':r['plan_version'],'review':r.get('review'),'time':now()})
        r['last_answer']=None;r['review']=None;r.pop('ai_review',None);r.pop('outcome',None)
        r['plan_history'].append({'version':r['plan_version'],'plan':r['plan'],'reason':'用户新消息补充要求'})
        r['plan_version']+=1
        for m in rows:m.update(status='applied',applied_at=now(),before_step=r['steps']+1,plan_version=r['plan_version'])
        r['limit']=min(100,max(r['limit'],r['steps']+12))

    def apply_steers(self,r):
        self.apply_messages(r,[m for m in r.get('messages',[]) if m['kind']=='steer' and m['status']=='pending'])

    def promote_queue(self,r):
        pending=next((m for m in r.get('messages',[]) if m['kind']=='queue' and m['status']=='pending'),None)
        if pending:
            self.apply_messages(r,[pending]);r['status']='ready'

    def message_context(self,r):
        return [{'kind':m['kind'],'text':m['text'],'plan_version':m['plan_version']} for m in r.get('messages',[]) if m['status']=='applied']
