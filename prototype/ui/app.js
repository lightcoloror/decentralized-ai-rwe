'use strict';
const main=document.querySelector('#main'),notice=document.querySelector('#notice');
let me,csrf,directory,studies=[],draft=null,activePage='',busy=false;
let renderQueue=Promise.resolve();
const commandKeys=new Map();
const errors={TEMPLATE_UNSUPPORTED_OR_QUESTION_INVALID:'不支持此模板，或问题内容无效。第一版不能进行因果分析或因素筛选。',TASK_NOT_AUTHORIZED_OR_NOT_READY:'任务权限或前置条件未满足，请核对授权、资源、版本与复核状态。',RELEASE_NOT_AUTHORIZED_OR_NOT_READY:'放行条件未满足、单次许可已到期或查询组合受限；没有交付新结果。',AUTHENTICATION_REQUIRED_OR_UNAVAILABLE:'登录已到期或身份服务不可用，请重新登录。',REVISION_OR_IDEMPOTENCY_CONFLICT:'版本或重复请求内容冲突，请刷新并核对已有回执。'};
const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels={WAITING:'等待授权或资源',READY:'已冻结，可执行',RUNNING:'计算中',QUARANTINED:'结果隔离，未交付',COMPLETED:'交付访问权已提交',FAILED:'执行失败',UNKNOWN:'执行状态未知',CANCELLED:'已取消 / 隔离',PENDING:'待回应',EXPIRED_NO_RESPONSE:'到期未回应',DECLINED:'已拒绝',COUNTERPROPOSED:'已反提案',APPROVED:'已授权',ACTIVE:'有效',REVOKED:'已撤回',EXPIRED:'已到期',ACCEPT:'已复核接受',REJECT:'复核未通过',NOT_REVIEWED:'尚未复核',DELIVERED:'已确认收件',ACCESS_COMMITTED_PENDING_ACK:'可收件，尚未确认',CONFIRMED:'已确认方案'};
const state=s=>`${labels[s]||s} (${s})`;
const displayMean=v=>v.length>18?v.slice(0,v.indexOf('.')+11)+'…':v;
const button=(text,action,id='',extra='',cls='')=>`<button class="${cls}" data-action="${action}" data-id="${e(id)}" ${extra}>${text}</button>`;
const json=v=>`<pre>${e(JSON.stringify(v,null,2))}</pre>`;
const personName=s=>directory?.principals.find(p=>p.subject===s)?.name||s||'不指定';
const selected=(id)=>document.getElementById(id)?.value;
const key=()=>crypto.randomUUID();
function message(text,error=false){notice.textContent=text;notice.className=error?'error':'';}
async function api(path,body,commandKey){const signature=path+'\n'+JSON.stringify(body);if(body!==undefined&&!commandKeys.has(signature))commandKeys.set(signature,key());const opts=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf,'Idempotency-Key':commandKey||commandKeys.get(signature)},body:JSON.stringify(body)};const response=await fetch(path,opts);const data=await response.json();if(!response.ok)throw new Error(errors[data.reason_code]||data.reason_code||`HTTP_${response.status}`);return data;}
function people(text){const list=text.split(/[，,\s]+/).filter(Boolean).map(Number);if(!list.length||list.some(p=>!Number.isInteger(p)||p<1||p>24))throw new Error('请填写 1—24 的合成节点编号，用逗号分隔。');return [...new Set(list)];}
function header(title,lead){return `<div class="split"><h1>${title}</h1>${button('刷新','refresh')}</div><p class="lead">${lead}</p>`;}
function table(head,rows){return `<div class="table-wrap"><table><thead><tr>${head.map(t=>`<th>${t}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;}
function revocationView(view){
  if(!view)return '';
  let html='<section id="revocation-status"><h2>撤回进度与交付记录</h2><p class="muted">节点、放行账本和执行进程分别核对。历史事件保留原样，下方显示本次查询到的状态。</p>';
  const barrierLabels={CONFIRMED:'已确认阻止旧许可的新交付',PENDING:'尚未确认，请继续核对',OUTDATED:'屏障版本落后，尚未确认本次撤回'};
  const orderLabels={BEFORE_BARRIER:'在撤回屏障之前提交',NO_CONFIRMED_BARRIER:'尚无屏障记录可比较顺序',AFTER_BARRIER_REQUIRES_REVIEW:'在屏障之后提交，需要复核'};
  for(const r of view.entries){
    html+=`<section class="panel" data-revocation="${e(r.grant_id)}"><h3 class="code">${e(r.grant_id)}</h3><p>节点许可：${e(state(r.node_state))} · r${e(r.node_revision)}${r.revoked_at?'；撤回时间 '+e(new Date(r.revoked_at*1000).toLocaleString()):''}</p><p>放行屏障：${e(barrierLabels[r.barrier.state]||'状态未知')}${r.barrier.seq!==null?'；账本序号 '+e(r.barrier.seq):''}</p><p>执行停止：${r.stop_state==='STOPPED'?'已确认停止':'尚未确认停止（UNKNOWN_STOP）'}</p>`;
    if(r.node_state!=='REVOKED')html+='<p class="note">放行账本已有屏障，但个人节点尚未确认撤回。不能把屏障记录视为节点已撤回。</p>';
    if(r.deliveries.length){
      html+='<p>以下交付访问权已经提交，撤回不会召回已有副本。</p>'+table(['交付','提交顺序','收件事实'],r.deliveries.map(d=>`<tr><td class="code">${e(d.delivery_id)}</td><td>${e(orderLabels[d.order]||'顺序未知')} · #${e(d.commit_seq)}</td><td>${d.receipt_state==='RECEIPT_RECORDED'?'已有受众确认收件（不代表全部受众）':'可收件，尚无确认回执'}</td></tr>`));
    }else html+='<p>截至本次账本快照，没有查到使用此许可且已提交的交付访问权。</p>';
    html+='</section>';
  }
  if(!view.entries.length)html+='<p class="empty">暂无撤回记录。</p>';
  return html+`<p class="muted">查询完成于 ${e(new Date(view.checked_at*1000).toLocaleString())}；放行账本快照 #${e(view.release_ledger_seq)}。不同来源不是同时读取，点击“刷新”可重新核对。</p></section>`;
}
function materials(id='materials'){return `<label for="${id}">约定受众</label><select id="${id}"><option value="SIMULATED_PUBLIC">模拟公开：本演示空间的账户</option><option value="INTERNAL">内部：研究者与模拟收件账户</option></select>`;}
function studyOptions(){return studies.filter(s=>s.owner_ref===me.subject).map(s=>`<option value="${s.study_id}">${e(s.protocol.question)} · v${s.revision}</option>`).join('');}
function requireRole(role){if(me.roles.includes(role))return true;main.innerHTML+=`<p class="empty">当前账户没有 ${e(role)} 角色。可查看自己被指定参与的研究；没有管理员全读入口。</p>`;return false;}
function render(){
  // Initial login, hash navigation and refresh may overlap. Each view appends
  // several awaited sections; serialize complete renders to prevent mixed or
  // duplicated panels. Recover the queue after a failed request.
  renderQueue=renderQueue.catch(()=>{}).then(renderCurrentPage);
  return renderQueue;
}
async function renderCurrentPage(){
  activePage=location.hash.slice(1)||'questions';if(!['questions','data','resources','tasks','results'].includes(activePage))activePage='questions';
  main.setAttribute('aria-busy','true');document.querySelectorAll('nav a').forEach(a=>a.setAttribute('aria-current',a.hash==='#'+activePage?'page':'false'));
  try{studies=(await api('/rwe/v1/studies')).studies;await views[activePage]();}finally{main.setAttribute('aria-busy','false');}
}
const views={
async questions(){
  main.innerHTML=header('问题与方案','从一个问题开始。AI 替身只草拟固定统计模板；你明确确认后才创建方案，授权和资源仍需分别落实。');
  if(me.roles.includes('RESEARCHER'))main.innerHTML+=`<section class="form"><label for="question">我的研究问题（原文保留）</label><textarea id="question" maxlength="1000" placeholder="例如：获准合成主体的六次 AST 个人均值，总体是多少？"></textarea>
    <div class="row"><div><label for="template">分析模板</label><select id="template"><option value="subject-mean/1">固定描述性统计：个人均值 → 总体均值</option><option value="unsupported">其他：因果分析 / 因素筛选（不支持）</option></select></div><div>${materials()}</div></div>
    <label><input id="with-review" type="checkbox" checked>约定由 reviewer 账户复核汇总结果</label><p class="muted">固定数据窗口：2026-10-01 至 2026-10-07，不含末日；制备时遵守确认的 AS_KNOWN 截止。资源方：resource。</p>
    <div class="actions">${button('AI 替身草拟','draft','','','primary')}${button('确认并创建方案','confirm','','disabled')}</div><div id="draft"></div></section>`;
  main.innerHTML+='<h2>我参与的方案</h2>'+(studies.length?'':'<p class="empty">尚无可见方案。</p>');
  for(const s of studies){main.innerHTML+=`<details data-study="${s.study_id}"><summary>${e(s.protocol.question)} · v${s.revision}</summary><p>${state(s.state)}；复核：${e(personName(s.reviewer_ref))}；受众：${e(s.agreement.materials)}</p><p>方案摘要：<small>${e(s.protocol_hash)}</small></p>${json(s.protocol)}
    ${s.owner_ref===me.subject?`<label for="invite-${s.study_id}">邀请节点编号（只限预设合成目录）</label><input id="invite-${s.study_id}" value="1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24"><div class="actions">${button('发送授权申请','invite',s.study_id)}${button('查看回应','requests',s.study_id)}${button('按内部条款确认新版本','revise',s.study_id)}</div><div id="requests-${s.study_id}"></div>`:''}</details>`;}
  draft=null;
},
async data(){
  main.innerHTML=header('我的数据与授权','你只管理自己的节点。拒绝和未回应分别记录；拒绝理由可留空。关闭自动规则不会自动撤回已签发的许可。');
  if(me.person===null){main.innerHTML+='<p class="empty">当前账户没有个人数据节点。</p>';return;}
  const own=await api('/rwe/v1/my-node'),fixtures=await api('/lab/v1/fixtures');
  window.rweOwn=own;window.rweFixtures=fixtures.fixtures;
  main.innerHTML+=`<h2>${e(own.node_id)} · ${own.native_count} 条原生观测</h2><p class="muted">仅支持登记的合成 CSV，不接受任意文件或真实资料。</p><label for="fixture">合成夹具</label><select id="fixture">${fixtures.fixtures.map(f=>`<option value="${f.id}">${e(f.id)}</option>`).join('')}</select><div class="actions">${button('确认导入合成夹具','import','','','primary')}${button('查看自己的观测与来源','observations')}</div><div id="observations"></div>
    <h2>自动授权条件</h2>${materials('rule-materials')}<label><input id="rule-review" type="checkbox" checked>必须指定 reviewer 汇总复核</label><p>当前规则：${own.rule?.enabled?'启用':'关闭 / 未配置'}</p><div class="actions">${button('启用此规则','rule-on')}${button('关闭自动规则','rule-off')}</div><h2>收到的申请</h2>`;
  for(const r of own.requests){main.innerHTML+=`<section class="panel" data-request="${r.request_id}"><h3>${e(r.protocol.question)}</h3><p class="state">${e(state(r.state))}</p><p>受众 ${e(r.agreement.materials)} · 复核 ${e(personName(r.agreement.reviewer_ref))} · 截止 ${e(new Date(r.deadline*1000).toLocaleString())}</p><details><summary>查看精确条款</summary>${json(r.agreement)}</details>${r.state==='PENDING'?`<label for="reason-${r.request_id}">反馈理由（可空）</label><input id="reason-${r.request_id}" maxlength="300"><div class="actions">${button('接受','approve',r.request_id,'','primary')}${button('拒绝','decline',r.request_id,'','danger')}${button('反提案：仅内部','counter',r.request_id)}</div><small>不操作即保持未回应，不会自动视为拒绝。</small>`:''}</section>`;}
  if(!own.requests.length)main.innerHTML+='<p class="empty">尚未收到申请。</p>';
  main.innerHTML+='<h2>我的研究许可</h2>'+table(['许可','状态 / 版本','操作'],own.grants.map(g=>`<tr><td class="code">${e(g.grant_id)}</td><td>${e(state(g.state))} · r${g.revision}</td><td>${g.state==='ACTIVE'?button('撤回此许可','revoke',g.grant_id,'','danger'):'保留历史记录'}</td></tr>`));
  main.innerHTML+='<p class="muted">撤回阻止后续未提交使用；不能召回已经交付的副本。屏障、节点状态和停止状态分别显示。</p>';
  const audit=await api('/rwe/v1/audit');main.innerHTML+=revocationView(audit.revocations);
},
async resources(){
  main.innerHTML=header('资源承诺','资源方决定是否接受已经确认的条件。承诺只提供执行额度，不代替任何人的数据授权。');
  const assigned=studies.filter(s=>s.resource_ref===me.subject);
  if(!assigned.length){main.innerHTML+='<p class="empty">没有指定给当前账户的资源申请。</p>';return;}
  for(const s of assigned){const detail=await api('/rwe/v1/studies/'+s.study_id);main.innerHTML+=`<section class="panel"><h2>${e(s.protocol.question)} · v${s.revision}</h2><p>两执行域、最多两项计算、每项最多 30 秒、不使用 GPU。</p><p>受众 ${e(s.agreement.materials)}；复核 ${e(personName(s.reviewer_ref))}。</p>${detail.resource?`<p class="state">${e(state(detail.resource.state))}</p>`:button('接受资源条件','resource',s.study_id,'','primary')}</section>`;}
},
async tasks(){
  main.innerHTML=header('研究进度','等待、运行、隔离和交付分开显示。未放行产物不出现在研究者状态页。每个执行域至少三位获准主体。');
  if(studyOptions())main.innerHTML+=`<label for="task-study">选择自己的已确认方案</label><select id="task-study">${studyOptions()}</select><label for="task-people">本执行版本纳入的节点编号</label><input id="task-people" value="1,2,3,4,9,10,11,12,21,22,23,24"><div class="actions">${button('创建受控任务','task-create','','','primary')}</div>`;
  const tasks=(await api('/rwe/v1/tasks')).tasks;window.rweTasks=tasks;
  for(const t of tasks){main.innerHTML+=`<section class="panel" data-task="${t.task_id}"><h3>${e(t.task_id)}</h3><p class="state">${e(state(t.state))}</p><p>复核：${e(state(t.review_state))}；任务版本 r${t.revision}${t.stop_state?'；停止状态：'+e(t.stop_state):''}</p><div class="actions">
    ${t.requester_ref===me.subject?`${t.state==='WAITING'?button('重新校验并冻结','freeze',t.task_id):''}${t.state==='READY'?button('启动计算','run',t.task_id,'','primary'):''}${['WAITING','READY','RUNNING','UNKNOWN','QUARANTINED'].includes(t.state)?button('取消任务','cancel',t.task_id):''}${t.state==='QUARANTINED'?button('准备放行','prepare',t.task_id):''}${t.release?.state==='PREPARED'?button('提交放行','commit',t.task_id,'','primary'):''}`:''}
    ${t.reviewer_ref===me.subject&&t.state==='QUARANTINED'?button('读取授权汇总进行复核','summary',t.task_id):''}</div><div id="review-${t.task_id}"></div></section>`;}
  if(!tasks.length)main.innerHTML+='<p class="empty">尚无当前账户可见的任务。</p>';
},
async results(){
  main.innerHTML=header('结果与审计','只展示已经提交的交付。查看内容与确认收件是两步；本演示不是互联网公开发布。');
  const deliveries=(await api('/rwe/v1/deliveries')).deliveries;
  for(const d of deliveries)main.innerHTML+=`<section class="panel"><h3>${e(d.delivery_id)}</h3>${button('读取已获准交付','delivery',d.delivery_id)}<div id="delivery-${d.delivery_id}"></div></section>`;
  if(!deliveries.length)main.innerHTML+='<p class="empty">没有可收件的交付；隔离结果不会提前显示。</p>';
  const audit=await api('/rwe/v1/audit');main.innerHTML+=revocationView(audit.revocations)+'<h2>当前账户的审计范围</h2><p>'+e(audit.scope)+'</p><details><summary>原始审计记录（保留历史状态）</summary>'+json(audit)+'</details>';
}}
const actions={
async draft(){draft=await api('/rwe/v1/ai/drafts',{question:selected('question'),template_id:selected('template')});document.querySelector('#draft').innerHTML=`<div class="note"><strong>AI 固定替身 · 未确认</strong><p>${e(draft.suggestion)}</p><small>${e(draft.limitation)}</small></div>`;document.querySelector('[data-action=confirm]').disabled=false;},
async confirm(){if(!draft||selected('question')!==draft.original_question||selected('template')!==draft.template_id)throw new Error('问题或模板已变化，请重新草拟并确认。');const d=await api('/rwe/v1/directory');const s=await api('/rwe/v1/protocols',{question:draft.original_question,confirmed:true,as_of:d.server_time,materials:selected('materials'),reviewer_ref:document.querySelector('#with-review').checked?directory.principals.find(p=>p.name==='reviewer').subject:null,resource_ref:directory.principals.find(p=>p.name==='resource').subject,condition_known:true,expected_revision:0});await render();message('方案已明确确认：'+s.study_id+'。尚未申请或获取他人的数据。');},
async invite(id){const s=studies.find(s=>s.study_id===id);const list=people(selected('invite-'+id));for(const person of list)await api('/rwe/v1/access-requests',{study_id:id,person,expected_revision:s.revision});message(`已提交 ${list.length} 份申请；是否授权由对应节点决定。`);},
async requests(id){const d=await api('/rwe/v1/studies/'+id);document.getElementById('requests-'+id).innerHTML=table(['节点','申请状态','许可'],d.requests.map(r=>`<tr><td>p${String(r.person).padStart(2,'0')}</td><td>${e(state(r.state))}</td><td>${e(r.grant_ref?state(r.grant_ref.state):'未签发有效许可')}</td></tr>`));},
async revise(id){if(!confirm('确认按内部条款建立新版本？旧授权和资源承诺不会自动覆盖新版本。'))return;const s=studies.find(s=>s.study_id===id);await api('/rwe/v1/protocols/'+id+'/revisions',{expected_revision:s.revision,confirmed:true,question:s.protocol.question,materials:'INTERNAL',reviewer_ref:s.reviewer_ref,condition_known:true});await render();message('新版本已确认；请重新申请授权并取得资源承诺。');},
async import(){const f=window.rweFixtures.find(f=>f.id===selected('fixture'));await api('/lab/v1/imports',{fixture_id:f.id,sha256:f.sha256,confirmed:true,expected_revision:0});await render();message('合成夹具已通过原生 PTDS 入口导入。');},
async observations(){const v=await api('/rwe/v1/my-observations');document.querySelector('#observations').innerHTML=table(['原值','单位','版本','来源','可用时点'],v.rows.map(r=>`<tr><td>${e(r.value)}</td><td>${e(r.unit)}</td><td>${e(r.revision)}</td><td class="code">${e(r.source_ref)}</td><td>${e(r.available_at)}</td></tr>`));},
async 'rule-on'(){await setRule(true);},async 'rule-off'(){await setRule(false);},
async approve(id){await decide(id,'APPROVE');},async decline(id){await decide(id,'DECLINE');},async counter(id){await decide(id,'COUNTERPROPOSE');},
async revoke(id){if(!confirm('确认撤回？后续未提交使用将被阻止，已交付副本不能召回。'))return;const g=window.rweOwn.grants.find(g=>g.grant_id===id);const r=await api('/rwe/v1/grants/'+id+'/revoke',{expected_revision:g.revision});await render();message(`节点已撤回：${r.local_revoked?'是':'尚未确认'}；放行屏障已记录：${r.release_barrier_ack?'是':'尚未确认'}；停止状态：${r.stop_state}。不召回已交付副本。`);},
async resource(id){const s=studies.find(s=>s.study_id===id);await api('/rwe/v1/resource-commitments',{study_id:id,expected_revision:s.revision,agreement_hash:s.agreement_hash});await render();message('资源条件已接受；尚不代表任何数据授权。');},
async 'task-create'(){const s=studies.find(s=>s.study_id===selected('task-study'));await api('/rwe/v1/tasks',{study_id:s.study_id,expected_revision:s.revision,people:people(selected('task-people'))});await render();message('任务已登记，请核对当前状态。');},
async freeze(id){await taskOp(id,'freeze');},async run(id){await taskOp(id,'run');},async cancel(id){await taskOp(id,'cancel');},
async summary(id){const r=await api('/rwe/v1/tasks/'+id+'/review-summary');window.rweReview=r;document.getElementById('review-'+id).innerHTML=`<div class="note"><p>仅汇总复核权限，不含任何个人明细。</p><p class="metric">${e(displayMean(r.artifact.mean))} ${e(r.artifact.unit)}</p><p>主体数 ${r.artifact.subject_count}，个人均值之和 ${e(r.artifact.subject_sum)}</p><details><summary>精确数值（上方长小数省略显示）</summary>${json(r.artifact)}</details><div class="actions">${button('复核接受','review-accept',id,'','primary')}${button('复核拒绝','review-reject',id)}</div></div>`;},
async 'review-accept'(id){await review(id,'ACCEPT');},async 'review-reject'(id){await review(id,'REJECT');},
async prepare(id){const t=window.rweTasks.find(t=>t.task_id===id);await api('/rwe/v1/releases/prepare',{task_id:id,expected_revision:t.revision},key());await render();message('单次许可已准备，尚未交付。请尽快核对后提交；到期可点击准备放行重新取得许可。');},
async commit(id){const t=window.rweTasks.find(t=>t.task_id===id);await api('/rwe/v1/releases/commit',{release_id:t.release.release_id,expected_revision:t.release.revision});await render();message('交付访问权已提交，仍需受众核对收件。');},
async delivery(id){const d=await api('/rwe/v1/deliveries/'+id);window.rweDelivery=d;document.getElementById('delivery-'+id).innerHTML=`<p class="state">${e(state(d.state))}</p><p class="metric">${e(displayMean(d.artifact.mean))} ${e(d.artifact.unit)}</p><p>主体数 ${d.artifact.subject_count} · 个人均值之和 ${e(d.artifact.subject_sum)}</p><p>结果摘要：<small>${e(d.result_hash)}</small></p><details><summary>精确数值（上方长小数省略显示）</summary>${json(d.artifact)}</details>${d.materials?`<details><summary>约定交付材料</summary>${json(d.materials)}</details>`:''}${button('核对并确认收件','ack',id,'','primary')}`;},
async ack(id){const d=window.rweDelivery;if(d.delivery_id!==id)throw new Error('请重新读取此交付。');await api('/rwe/v1/deliveries/'+id+'/ack',{result_hash:d.result_hash,materials_hash:d.materials_hash});await actions.delivery(id);message('已确认收件；账本保留结果与约定材料的摘要及收件事实。');},
async refresh(){await render();},async logout(){await api('/auth/logout',{});location.reload();}
};
async function setRule(enabled){await api('/rwe/v1/rules',{enabled,materials:selected('rule-materials'),reviewer_ref:document.querySelector('#rule-review').checked?directory.principals.find(p=>p.name==='reviewer').subject:null,expected_revision:window.rweOwn.rule?.revision||0});await render();message('规则已更新；已有许可保持各自状态。');}
async function decide(id,decision){const r=window.rweOwn.requests.find(r=>r.request_id===id);await api('/rwe/v1/requests/'+id+'/decisions',{decision,expected_revision:r.revision,reason:selected('reason-'+id)||null,counter:decision==='COUNTERPROPOSE'?{...r.agreement,materials:'INTERNAL',audience_refs:['local-simulated-internal']}:null});await render();message('决定已由自己的节点记录。');}
async function taskOp(id,op){const t=window.rweTasks.find(t=>t.task_id===id);await api('/rwe/v1/tasks/'+id+'/'+op,{expected_revision:t.revision});await render();message('已提交操作，请以任务状态为准；未知状态不视为已停止。');}
async function review(id,decision){const r=window.rweReview;if(!r||r.task_id!==id)throw new Error('请先读取当前授权汇总。');await api('/rwe/v1/reviews',{task_id:id,task_revision:r.task_revision,result_hash:r.result_hash,decision,expected_revision:0});await render();message('汇总复核意见已记录，不代表医学有效性验证。');}
document.addEventListener('click',async event=>{const b=event.target.closest('button[data-action]');if(!b||busy)return;busy=true;b.disabled=true;message('正在处理…');try{await actions[b.dataset.action](b.dataset.id);if(notice.textContent==='正在处理…')message('操作完成。');}catch(error){message(error.message,true);}finally{busy=false;if(b.isConnected)b.disabled=false;}});
window.addEventListener('hashchange',()=>{if(me)render().catch(error=>message(error.message,true));});
(async()=>{try{const session=await api('/rwe/v1/me');me=session.principal;csrf=session.csrf_token;directory=await api('/rwe/v1/directory');document.querySelector('#identity').innerHTML=`${e(me.name)} · ${e(me.roles.join(' / '))}${button('退出','logout')}`;await render();}catch(error){main.innerHTML='<h1>登录合成研究工作台</h1><p class="lead">使用本次独立合成空间的账户。每次登录由本地 Keycloak 验证，不提供管理员绕过入口。</p><a class="login" href="/auth/login">使用独立账户登录</a><p>账户凭据仅保存在本项目运行目录；不要输入真实服务的密码。</p>';document.querySelector('#identity').textContent='未登录或身份服务不可用';main.setAttribute('aria-busy','false');}})();
