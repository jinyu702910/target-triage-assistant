/* User-owned requirements, persisted independently of model suggestions. */
const briefFields={purpose:'任务目的与受众',scope:'靶点、适应症、人群与线次',sources:'资料范围与证据截止日期',deliverable:'交付形式、篇幅与模板',acceptance:'验收要求',unknowns:'待验证问题与取舍理由'};
const briefRounds=[['purpose','scope'],['sources','deliverable'],['acceptance','unknowns']];
const briefQuestions={purpose:'谁会阅读？用于新人学习、管线判断还是组会汇报？需要做什么决定？',scope:'关注哪个靶点或变体、癌种、人群和治疗线次？哪些内容明确不做？',sources:'内部或公开资料？证据截止到何时？填写这里不会自动改变联网权限。',deliverable:'简报、Word内容稿或PPT大纲？篇幅、截止时间及企业模板要求？',acceptance:'必须回答哪些问题？要核对哪些数值、单位与来源？',unknowns:'不知道、需要先看样稿的地方，以及取舍理由；没有可填“暂无”。'};
const paintBeforeClarification=paintAgent;
paintAgent=function(r){
 paintBeforeClarification(r);
 const host=$('#agent-run'),q=r.requirements;if(!host||!q)return;
 if(!q.confirmed){for(const id of ['agent-plan','agent-plan-save','agent-go']){const el=$('#'+id);if(el)el.disabled=true}}
 const locked=!!r.steps||agentLoop,round=briefRounds[q.round];
 host.insertAdjacentHTML('afterbegin',`<section class="panel" id="requirements-panel"><div class="eyebrow">需求澄清 → 用户确认 → 可编辑计划 → 执行 → 审核</div><h3>需求确认卡 · v${q.version}</h3><p class="muted">${q.confirmed?'需求已确认；修改并保存后需重新确认。':'第 '+(q.round+1)+' / 3 轮：先回答本轮问题，后续可根据回答调用模型追问。'} 可以反驳、缩小范围或填写“待确认”。版式不确定时，先要求制作样稿。</p>${q.confirmed?'':`<div class="notice">本轮关注：${round.map(k=>esc(briefFields[k])).join('、')}</div>`}${Object.entries(briefFields).map(([k,label])=>`<label class="platform-label">${esc(label)}${round.includes(k)&&!q.confirmed?' · 本轮':''}<textarea data-brief="${k}" rows="2" maxlength="400" ${locked?'disabled':''} placeholder="${esc(briefQuestions[k])}">${esc(q.fields[k]||'')}</textarea></label>`).join('')}<div class="platform-row"><button id="brief-save" ${locked?'disabled':''}>保存需求草稿</button><button id="brief-next" ${locked||q.round===2?'disabled':''}>保存并进入下一轮</button><button id="brief-ask" ${locked?'disabled':''}>保存并调用模型追问</button><button id="brief-confirm" class="primary" ${locked?'disabled':''}>确认当前需求并生成计划</button></div><p class="muted">本地填写不调用模型；“模型追问”每次调用一次澄清模型，继承当前模型与联网开关。资料范围是任务要求，尚非自动检索过滤器；来源仍需核对。执行开始后需求锁定，变更请新建任务。</p>${q.suggestions?`<section class="notice"><b>模型建议 · 基于需求 v${q.suggestions.based_on_version}</b>${q.suggestions.questions.map(x=>`<p>追问：${esc(x)}</p>`).join('')}${q.suggestions.conflicts.map(x=>`<p>待取舍：${esc(x)}</p>`).join('')}${q.suggestions.prototype?`<p>建议试做：${esc(q.suggestions.prototype)}</p>`:''}<p>请将自己的决定填入上方需求卡；建议不会自动成为需求。</p></section>`:''}<details><summary>查看需求修改记录（${q.history.length}次）</summary>${q.history.map(x=>`<article><b>v${x.version} · ${esc(x.time)}</b>${Object.entries(x.fields).filter(([k,v])=>v).map(([k,v])=>`<p>${esc(briefFields[k])}：${esc(v)}</p>`).join('')}</article>`).join('')||'<p>暂无历史版本</p>'}</details></section>`);
 const collect=()=>Object.fromEntries([...document.querySelectorAll('[data-brief]')].map(x=>[x.dataset.brief,x.value]));
 for(const [id,extra] of [['brief-save',{}],['brief-next',{advance:true}],['brief-confirm',{confirm:true}],['brief-ask',{}]])$('#'+id).onclick=e=>platformAction(e.target,async()=>{
  currentAgentRun=await platformAPI('agent_requirements',{run:r.id,version:q.version,fields:collect(),...extra});paintAgent(currentAgentRun);
  if(id==='brief-ask'){
   const b=$('#brief-ask');b.disabled=true;
   try{currentAgentRun=await platformAPI('agent_clarify',{run:r.id,version:currentAgentRun.requirements.version});paintAgent(currentAgentRun)}finally{if($('#brief-ask'))$('#brief-ask').disabled=false}
  }
 });
};
