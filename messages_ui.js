/* Messages survive repaint while tool requests are pending. */
const messageDrafts=new Map();
async function continueMessageRun(project,run){
 if(agentLoop||currentAgentRun?.id!==run||currentAgentRun?.project!==project)return;
 agentLoop=true;
 try{while(currentAgentRun.status==='ready'&&currentAgentRun.project===activeProject().id&&currentAgentRun.id===run){paintAgent(currentAgentRun);currentAgentRun=await platformAPI('agent_step',{project,run});paintAgent(currentAgentRun)}}
 finally{agentLoop=false;if(currentAgentRun?.id===run)paintAgent(currentAgentRun)}
}
const paintBeforeMessages=paintAgent;
paintAgent=function(r){
 paintBeforeMessages(r);const host=$('#agent-run');if(!host||r.project!==activeProject().id)return;
 const key=r.project+'/'+r.id,rows=r.messages||[],draft=messageDrafts.get(key)||'',states={pending:'等待处理',applied:'已纳入后续要求',cancelled:'已撤回'};
 host.insertAdjacentHTML('afterbegin',`<section class="panel" id="message-panel"><h3>补充消息 · Steer / Queue</h3><textarea id="agent-message" rows="3" maxlength="1000" placeholder="Steer：请优先核对胃癌一线人群。Queue：本轮完成后，再整理一份汇报问答。">${esc(draft)}</textarea><div class="platform-row"><button id="message-steer" class="primary">Steer · 调整当前任务</button><button id="message-queue">Queue · 当前结束后处理</button>${['cancelled','paused','error'].includes(r.status)?'<button id="message-resume">继续任务与待处理消息</button>':''}</div><p class="muted">Steer在下一步决策前生效，正在进行的调用会先结束。Queue按顺序接续执行；不会改变联网或工具授权。任务停止或页面关闭后不后台续跑，重新打开可继续。每段结果保留；“已纳入”不等于要求已完成。</p>${rows.map(m=>`<article class="agent-event"><b>${esc(m.kind.toUpperCase())}</b> <span class="badge">${esc(states[m.status]||m.status)}</span><p>${esc(m.text)}</p>${m.status==='pending'?`<button data-message-cancel="${esc(m.id)}">撤回</button>${m.kind==='queue'?` <button data-message-steer="${esc(m.id)}">改为Steer</button>`:''}`:`<small>${m.before_step?'在第 '+m.before_step+' 步前接入':''}</small>`}</article>`).join('')}${(r.answer_history||[]).length?`<details><summary>查看前面各段的回答（${r.answer_history.length}）</summary>${r.answer_history.map(a=>`<article><h4>Plan v${a.plan_version}</h4>${answerHTML(a.answer)}</article>`).join('')}</details>`:''}</section>`);
 $('#agent-message').oninput=e=>messageDrafts.set(key,e.target.value);
 for(const kind of ['steer','queue'])$('#message-'+kind).onclick=e=>platformAction(e.target,async()=>{
  const text=$('#agent-message').value.trim();if(!text)throw Error('请先填写补充要求');
  const id=crypto.randomUUID();
  const next=await platformAPI('agent_message',{project:r.project,run:r.id,id,kind,text});
  messageDrafts.delete(key);
  if(currentAgentRun?.id===r.id&&activeProject().id===r.project){currentAgentRun=next;paintAgent(next);await continueMessageRun(r.project,r.id)}
 });
 for(const [selector,mode] of [['[data-message-cancel]','cancel'],['[data-message-steer]','steer']])host.querySelectorAll(selector).forEach(b=>b.onclick=()=>platformAction(b,async()=>{
  const id=mode==='cancel'?b.dataset.messageCancel:b.dataset.messageSteer,m=rows.find(x=>x.id===id);
  const next=await platformAPI('agent_message_edit',{project:r.project,run:r.id,id,...(mode==='cancel'?{cancel:true}:{kind:'steer',text:m.text})});
  if(currentAgentRun?.id===r.id){currentAgentRun=next;paintAgent(next)}
 }));
 if($('#message-resume'))$('#message-resume').onclick=e=>platformAction(e.target,async()=>{currentAgentRun=await platformAPI('agent_resume',{project:r.project,run:r.id});paintAgent(currentAgentRun);await continueMessageRun(r.project,r.id)});
 if(r.status==='complete'&&rows.some(m=>m.status==='applied')){
  const comment=$('#review-comment');if(comment)comment.insertAdjacentHTML('beforebegin',`<label class="review-line"><input type="checkbox" data-review="messages" ${r.review?.checks?.['新增Steer与Queue要求已逐项核对，未满足内容明确说明']?'checked':''}> 新增Steer与Queue要求已逐项核对，未满足内容明确说明</label>`);
 }
};
