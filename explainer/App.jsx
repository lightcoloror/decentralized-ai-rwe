import React,{useState,useMemo,useEffect,useRef,useCallback} from 'react';
import {createRoot} from 'react-dom/client';
import {createPortal} from 'react-dom';
import {ReactFlow,Background,Controls,Handle,Position,MarkerType,useNodesState,getBezierPath} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import {META,CATEGORIES,NODES,EDGES,VIEWS,WIDTH as W,HEIGHT as H} from './model.mjs';
import './style.css';

// Reuses the local PTDS atlas interaction pattern and installed React Flow runtime.
const KEY='rwe-explainer:layout:v1', dict=Object.fromEntries(NODES.map(n=>[n.id,n]));
const blank=()=>({version:1,global:{},views:{},hidden:{}});
const read=()=>{try{const s=JSON.parse(localStorage.getItem(KEY));return s?.version===1?{...blank(),...s}:blank()}catch{return blank()}};
const overlap=(a,b)=>Math.abs(a.x-b.x)<W+14&&Math.abs(a.y-b.y)<H+14;
const sides={l:Position.Left,r:Position.Right,t:Position.Top,b:Position.Bottom};
const port=(a,b)=>Math.abs(b.x-a.x)>Math.abs(b.y-a.y)*1.15?(b.x>a.x?['r','l']:['l','r']):(b.y>a.y?['b','t']:['t','b']);
const anchor=(p,s)=>s==='l'?{x:p.x,y:p.y+H/2}:s==='r'?{x:p.x+W,y:p.y+H/2}:s==='t'?{x:p.x+W/2,y:p.y}:{x:p.x+W/2,y:p.y+H};
const escape=s=>String(s).replace(/[<>&"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&apos;'}[c]));
const save=(blob,name)=>{const a=document.createElement('a'),u=URL.createObjectURL(blob);a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),3000)};
const ALLOWED=new Set(['auto','accepted']);
const STATUS={auto:'符合预设规则',accepted:'本人同意',rejected:'本人拒绝',pending:'尚未回应',counter:'提出新条件',expired:'许可已到期',revoked:'已撤回'};
function Card({data}){const n=data.info,c=CATEGORIES[n.cat];return <div className={'map-card '+n.kind+(data.active?' active':'')+(data.dim?' dim':'')+(data.blocked?' blocked':'')} style={{'--node-color':c.color,'--dark-category':c.dark}}>
 {Object.entries(sides).map(([s,p])=><React.Fragment key={s}><Handle type="source" id={s+'-out'} position={p} isConnectable={false}/><Handle type="target" id={s+'-in'} position={p} isConnectable={false}/></React.Fragment>)}
 <div className="node-top"><span>{c.name}</span><span className="node-mark">{n.kind==='store'?'▤':n.kind==='gate'?'◇':n.kind==='person'?'○':'↗'}</span></div><strong>{n.title}</strong><span className="node-summary">{data.subtitle||n.short}</span><span className="node-status">{data.badge||'点击查看'}</span>
 </div>}
const nodeTypes={card:Card};

function App(){
 const [viewId,setViewId]=useState('overview'),[selected,setSelected]=useState('question'),[edgeSelected,setEdgeSelected]=useState(null),[scope,setScope]=useState('view'),[store,setStore]=useState(read),[focus,setFocus]=useState(false),[tip,setTip]=useState(null),[search,setSearch]=useState(''),[notice,setNotice]=useState(''),[dark,setDark]=useState(false);
 const [nodes,setNodes,onNodesChange]=useNodesState([]),[rf,setRf]=useState(null);
 const [checked,setChecked]=useState(false),[located,setLocated]=useState(false);
 const [grants,setGrants]=useState({a:'auto',b:'pending',c:'accepted'}),[resource,setResource]=useState(true),[job,setJob]=useState(null),[reviewed,setReviewed]=useState(false),[delivered,setDelivered]=useState([]),[audit,setAudit]=useState([]),[demoMessage,setDemoMessage]=useState('试着把乙改成“本人同意”，再进行计算。');
 const view=VIEWS.find(v=>v.id===viewId), chosen=dict[selected];
 const storeRef=useRef(store),dragStart=useRef(null),seq=useRef(0);storeRef.current=store;
 const hidden=store.hidden[viewId]||[],allowed=Object.keys(grants).filter(id=>ALLOWED.has(grants[id]));
 const fingerprint=JSON.stringify({grants,resource});
 const current=job&&job.fingerprint===fingerprint;
 const log=message=>setAudit(a=>[{id:++seq.current,message},...a].slice(0,12));
 function invalidate(message){setJob(null);setReviewed(false);setDemoMessage(message);log(message)}
 function changeGrant(id,value){setGrants(g=>({...g,[id]:value}));invalidate(`${{a:'甲',b:'乙',c:'丙'}[id]}：${STATUS[value]}。原待交付计算失效，后续执行需重新检查。`)}
 function changeResource(value){setResource(value);invalidate(value?'资源方接受条件，可重新检查执行条件。':'资源方未承诺资源，不能开始新的计算。')}
 function run(){
  if(!resource){setDemoMessage('未计算：资源条件尚未满足。');log('执行检查未通过：缺资源承诺。');return}
  if(allowed.length<3){setJob(null);setReviewed(false);setDemoMessage(`未计算：只有 ${allowed.length} 人获准，本例要求至少 3 人。拒绝、未回应等节点不会读取。`);log(`输出门槛未满足：获准 ${allowed.length} 人，未读取个人记录。`);return}
  const mean=allowed.reduce((s,id)=>s+({a:10,b:20,c:30})[id],0)/allowed.length;
  const id='演示执行-'+String(seq.current+1).padStart(2,'0');setJob({id,fingerprint,mean,count:allowed.length,status:'quarantined'});setReviewed(false);setDemoMessage('计算完成，统计值隔离等待复核；此时尚未交付。');log(`${id}：3 个获准节点完成贡献，产物等待复核。`);
 }
 function release(){
  if(!current||!resource||allowed.length<3||!reviewed||job.status==='released'){setDemoMessage('不能交付：需要有效计算、仍有效的许可和已完成的约定复核。');return}
  setJob({...job,status:'released'});setDelivered(d=>[...d,{id:job.id,mean:job.mean,count:job.count}]);setDemoMessage('已向约定受众交付本次模拟结果，交付事实已记录。');log(`${job.id}：复核完成，结果向约定受众交付一次。`);
 }
 function resetDemo(){setGrants({a:'auto',b:'pending',c:'accepted'});setResource(true);setJob(null);setReviewed(false);setDelivered([]);setAudit([]);seq.current=0;setDemoMessage('演示已重置。把乙改成“本人同意”，再进行计算。')}
 const commit=useCallback(s=>{storeRef.current=s;setStore(s);try{localStorage.setItem(KEY,JSON.stringify(s))}catch{setNotice('此浏览器未允许保存；当前交互仍可用。')}},[]);
 const fit=useCallback(()=>{if(!rf)return;if(innerWidth<700)rf.setViewport({x:20,y:28,zoom:.85});else rf.fitView({padding:.12,duration:180,maxZoom:1.04})},[rf]);
 const rebuild=useCallback(()=>{const s=storeRef.current,p=scope==='global'?s.global:{...s.global,...s.views[viewId]};setNodes(view.nodes.filter(id=>!(s.hidden[viewId]||[]).includes(id)).map(id=>({id,type:'card',width:W,height:H,position:p[id]||{x:view.positions[id][0],y:view.positions[id][1]},data:{info:dict[id]}})))},[viewId,scope,setNodes]);
 useEffect(()=>{rebuild();setTip(null);const timer=setTimeout(fit,100);return()=>clearTimeout(timer)},[rebuild,fit]);
 useEffect(()=>{if(hidden.includes(selected)){const first=view.nodes.find(id=>!hidden.includes(id));if(first)select(first)}},[viewId,hidden.join('|')]);
 useEffect(()=>{document.documentElement.dataset.theme=dark?'dark':'light'},[dark]);
 function select(id){setSelected(id);setEdgeSelected(null);setTip(null)}
 function switchView(id,nodeId){const v=VIEWS.find(v=>v.id===id);setViewId(id);select(nodeId||v.selected);setSearch('');setNotice('')}
 const relations=useMemo(()=>{
  const by=Object.fromEntries(nodes.map(n=>[n.id,n]));
  return EDGES.filter(e=>view.edges.includes(e.id)&&by[e.from]&&by[e.to]).map(e=>{
    const [s,t]=port(by[e.from].position,by[e.to].position),linked=e.from===selected||e.to===selected;
    let blocked=false,label=e.label;
    if(viewId==='authorization'){
     if(/^a-[abc]$/.test(e.id)){const id=e.id.slice(-1);blocked=!ALLOWED.has(grants[id])||!resource;label=!ALLOWED.has(grants[id])?STATUS[grants[id]]+' · 不读取':!resource?'资源未满足':'许可有效 · 节点内计算'}
     if(/^c-[abc]$/.test(e.id)){blocked=!ALLOWED.has(grants[e.id.slice(-1)])||!resource;label=blocked?'不参与本次汇总':'只汇总允许的贡献'}
     if(e.id==='a-resource'){blocked=!resource;label=resource?'接受资源条件':'资源未满足'}
     if(e.id==='a-release'){blocked=!current||!reviewed;label=current&&job.status==='released'?'已交付':current&&reviewed?'可以放行':'等待检查与复核'}
    }
    const stroke=blocked?'#a99279':e.type==='control'?'#9b743e':e.type==='evidence'?'#88708f':dark?'#93b6bf':'#628b92';
    return {id:e.id,source:e.from,target:e.to,sourceHandle:s+'-out',targetHandle:t+'-in',type:'default',label:focus&&!linked?undefined:label,markerEnd:{type:MarkerType.ArrowClosed,width:16,height:16,color:stroke},style:{stroke,strokeWidth:linked?2:1.5,strokeDasharray:blocked?'3 5':e.type==='control'?'7 4':e.type==='evidence'?'2 4':undefined,opacity:focus&&!linked?.3:blocked?.65:1},labelStyle:{fill:dark?'#e8e7de':'#38505a',fontSize:11,fontWeight:500},labelBgStyle:{fill:dark?'#202c31':'#f6f5ef',fillOpacity:1},labelBgPadding:[4,4],data:{model:e,blocked},zIndex:0};
  })
 },[nodes,viewId,selected,focus,dark,grants,resource,current,reviewed,job]);
 const neighbors=new Set([selected,...relations.filter(e=>e.source===selected||e.target===selected).flatMap(e=>[e.source,e.target])]);
 function nodeState(id){
   if(viewId==='quality'&&id==='quality')return {badge:checked?'示例字段：已人工核对':'示例字段：待核对'};
   if(id==='certainty')return {badge:'证据等级：待评定'};
   if(viewId!=='authorization')return {};
   if(id.startsWith('owner-'))return {badge:STATUS[grants[id.slice(-1)]],blocked:!ALLOWED.has(grants[id.slice(-1)])};
   if(id.startsWith('local-')){const okay=ALLOWED.has(grants[id.slice(-1)])&&resource;return {badge:okay?'许可与资源有效':'关闭 · 不读取',blocked:!okay}}
   if(id==='support')return {badge:resource?'已接受条件':'资源未满足',blocked:!resource};
   if(id==='aggregate')return {badge:current?(job.status==='released'?'此版本已交付':'计算完成 · 等待复核'):`${allowed.length} 人获准 · 尚未计算`};
   if(id==='release')return {badge:current&&job.status==='released'?'已交付模拟结果':'统计值尚未展示'};
   return {};
 }
 const rendered=nodes.map(n=>({...n,data:{...n.data,...nodeState(n.id),active:n.id===selected,dim:focus&&!neighbors.has(n.id)}}));
 function hide(){if(nodes.length<=1||!nodes.some(n=>n.id===selected))return;commit({...storeRef.current,hidden:{...storeRef.current.hidden,[viewId]:[...hidden,selected]}});select(nodes.find(n=>n.id!==selected).id);setTimeout(rebuild,0)}
 function restore(){commit({...storeRef.current,hidden:{...storeRef.current.hidden,[viewId]:[]}});setTimeout(()=>{rebuild();setTimeout(fit,40)},0)}
 function resetLayout(){const s=storeRef.current;commit(scope==='global'?{...s,global:{}}:{...s,views:{...s.views,[viewId]:{}}});setTimeout(()=>{rebuild();setTimeout(fit,40)},0);setNotice('已重置'+(scope==='global'?'共享位置。':'本视图布局。'))}
 function dragged(_,n){if(nodes.some(other=>other.id!==n.id&&overlap(n.position,other.position))){setNodes(all=>all.map(x=>x.id===n.id?{...x,position:dragStart.current.position}:x));setNotice('此位置与其他节点重叠，已退回。');return}const s=storeRef.current;commit(scope==='global'?{...s,global:{...s.global,[n.id]:n.position}}:{...s,views:{...s.views,[viewId]:{...s.views[viewId],[n.id]:n.position}}});setNotice('已自动保存布局，刷新后仍保留。')}
 const hits=search.trim()?NODES.filter(n=>(n.title+n.meaning+n.short).includes(search.trim())).slice(0,7):[];
 function jump(id){const target=VIEWS.find(v=>v.id===viewId&&v.nodes.includes(id))||VIEWS.find(v=>v.nodes.includes(id));const s=storeRef.current;if((s.hidden[target.id]||[]).includes(id)){commit({...s,hidden:{...s.hidden,[target.id]:s.hidden[target.id].filter(x=>x!==id)}});if(target.id===viewId)setTimeout(()=>{rebuild();setTimeout(fit,40)},0)}switchView(target.id,id)}
 async function exportPng(){
  const by=Object.fromEntries(nodes.map(n=>[n.id,n]));if(!nodes.length)return;
  const minX=Math.min(...nodes.map(n=>n.position.x))-36,minY=Math.min(...nodes.map(n=>n.position.y))-90,maxX=Math.max(...nodes.map(n=>n.position.x+W))+36,maxY=Math.max(...nodes.map(n=>n.position.y+H))+64,cw=maxX-minX,ch=maxY-minY;
  const bg=dark?'#202c31':'#f6f5ef',fg=dark?'#efeee5':'#243b43';
  const lines=relations.map(e=>{const a=anchor(by[e.source].position,e.sourceHandle[0]),b=anchor(by[e.target].position,e.targetHandle[0]);const [d,x,y]=getBezierPath({sourceX:a.x,sourceY:a.y,targetX:b.x,targetY:b.y,sourcePosition:sides[e.sourceHandle[0]],targetPosition:sides[e.targetHandle[0]]});return `<g opacity="${e.style.opacity}"><path d="${d}" fill="none" stroke="${e.style.stroke}" stroke-width="${e.style.strokeWidth}" ${e.style.strokeDasharray?`stroke-dasharray="${e.style.strokeDasharray}"`:''} marker-end="url(#arrow-${e.id})"/><defs><marker id="arrow-${e.id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10" fill="${e.style.stroke}"/></marker></defs>${e.label?`<text x="${x}" y="${y+4}" text-anchor="middle" fill="${fg}" stroke="${bg}" stroke-width="5" paint-order="stroke" font-size="11">${escape(e.label)}</text>`:''}</g>`}).join('');
  const cards=rendered.map(n=>{const c=CATEGORIES[n.data.info.cat],tone=dark?c.dark:c.color;return `<g transform="translate(${n.position.x},${n.position.y})" opacity="${n.data.dim?.4:1}"><rect width="${W}" height="${H}" rx="${n.data.info.kind==='person'?20:10}" fill="${dark?'#29383e':'#fffefa'}" stroke="${n.data.active?tone:'#bcc9c7'}" stroke-width="${n.data.active?2:1}"/><rect width="4" height="${H-24}" x="0" y="12" rx="2" fill="${tone}"/><text x="14" y="21" fill="${tone}" font-size="10">${escape(c.name)}</text><text x="14" y="45" fill="${fg}" font-size="16" font-weight="bold">${escape(n.data.info.title)}</text><text x="14" y="67" fill="${fg}" font-size="11">${escape(n.data.subtitle||n.data.info.short)}</text><text x="14" y="91" fill="${fg}" font-size="10">${escape(n.data.badge||'点击查看')}</text></g>`}).join('');
  const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${cw}" height="${ch}" viewBox="${minX} ${minY} ${cw} ${ch}"><rect x="${minX}" y="${minY}" width="${cw}" height="${ch}" fill="${bg}"/><g font-family="Microsoft YaHei, sans-serif"><text x="${minX+24}" y="${minY+32}" fill="${fg}" font-size="22" font-weight="bold">${escape(view.name)}</text><text x="${minX+24}" y="${minY+58}" fill="${fg}" font-size="12">设计示意 · 模拟数据 · 个人决定授权，按约定交付</text>${lines}${cards}<text x="${minX+24}" y="${maxY-22}" fill="${fg}" font-size="11">实线：数据/结果　虚线：条件/授权　点线：证据参考　关闭路径另附原因</text></g></svg>`;
  let u;try{u=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml'}));const img=new Image();img.src=u;await img.decode();const canvas=document.createElement('canvas');canvas.width=cw*2;canvas.height=ch*2;canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);const b=await new Promise(r=>canvas.toBlob(r));if(!b)throw Error('No blob');save(b,'研究网络-'+view.name+'.png');setNotice('已导出当前可见图谱，包含本次布局与模拟状态。')}catch{setNotice('导出未成功，可保留页面并使用截图。')}finally{if(u)URL.revokeObjectURL(u)}
 }
 useEffect(()=>{window.__atlas={nodes:()=>nodes.map(n=>({id:n.id,position:n.position})),edges:()=>relations,view:()=>viewId,store:()=>storeRef.current,model:{NODES,EDGES,VIEWS},simulation:()=>({grants,resource,jobStatus:job?.status||null,reviewed,delivered:delivered.length,checked})}},[nodes,relations,viewId,grants,resource,job,reviewed,delivered,checked]);
 return <div className="app">
  <header className="masthead"><div><div className="eyebrow"><span className="identity">○—○</span> 去中心化 AI 辅助真实世界研究 · 互动图解</div><h1>从一个疑问，<em>到一份可复核的答案。</em></h1><p>{META.question}</p></div><div className="head-side"><span className="design-tag">设计示意 · 模拟数据</span><button onClick={()=>setDark(d=>!d)} aria-label="切换明暗主题">{dark?'浅色':'深色'}模式</button></div></header>
  <div className="navigation"><nav aria-label="图解视图">{VIEWS.map(v=><button key={v.id} aria-pressed={viewId===v.id} onClick={()=>switchView(v.id)}><span>{v.number}</span>{v.name}</button>)}</nav><div className="search"><input aria-label="搜索图中内容" placeholder="搜索节点或关键词" value={search} onChange={e=>setSearch(e.target.value)}/>{search&&<div className="search-results">{hits.length?hits.map(n=><button key={n.id} onClick={()=>jump(n.id)}>{n.title}<small>{CATEGORIES[n.cat].name}</small></button>):<p>没有匹配内容</p>}</div>}</div></div>
  <section className="view-heading"><div><span className="chapter">图解 {view.number}</span><h2>{view.headline}</h2></div><p>{view.intro}</p></section>
  <div className="workbench"><section className="graph-area" aria-label="互动关系图">
    <div className="tools"><label><input type="checkbox" checked={focus} onChange={e=>setFocus(e.target.checked)}/>突出当前关系</label><button onClick={fit}>适应画布</button><button onClick={exportPng}>保存 PNG</button><details><summary>布局选项</summary><div className="layout-menu"><label>位置保存<select aria-label="布局保存范围" value={scope} onChange={e=>setScope(e.target.value)}><option value="view">独立视图</option><option value="global">跨视图共享</option></select></label><button onClick={hide} disabled={nodes.length<=1}>隐藏选中节点</button><button onClick={restore}>恢复隐藏（{hidden.length}）</button><button onClick={resetLayout}>重置布局</button></div></details></div>
    <div className="canvas"><ReactFlow nodes={rendered} edges={relations} nodeTypes={nodeTypes} onNodesChange={changes=>onNodesChange(changes.filter(c=>['position','dimensions','select'].includes(c.type)))} onInit={setRf} onNodeClick={(_,n)=>select(n.id)} onEdgeClick={(_,e)=>{setEdgeSelected(e.data.model);setTip(null)}} onNodeDragStart={(_,n)=>{dragStart.current={id:n.id,position:{...n.position}};setTip(null)}} onNodeDragStop={dragged} onNodeMouseEnter={(e,n)=>setTip({id:n.id,x:e.clientX,y:e.clientY})} onNodeMouseLeave={()=>setTip(null)} onPaneClick={()=>setTip(null)} nodesConnectable={false} edgesReconnectable={false} deleteKeyCode={null} minZoom={.35} maxZoom={1.8} colorMode={dark?'dark':'light'}><Background gap={24} color={dark?'#405055':'#d4dcd7'}/><Controls showInteractive={false}/></ReactFlow></div>
    <div className="graph-footer"><span>拖动自动保存 · 点击节点或连线查看解释</span><span>{nodes.length} 个节点 / {relations.length} 条关系</span></div><div className="legend"><span><i/>数据 / 结果</span><span><i className="dash"/>条件 / 授权</span><span><i className="dots"/>证据参考</span><span>关闭的路径另附原因</span></div>
   </section>
   <aside className="inspector" aria-label="节点说明"><label className="picker">查看节点<select aria-label="选择当前视图节点" value={selected} onChange={e=>select(e.target.value)}>{view.nodes.filter(id=>!hidden.includes(id)).map(id=><option key={id} value={id}>{dict[id].title}</option>)}</select></label>
   {edgeSelected?<><div className="eyebrow">这条关系说明什么</div><h2>{dict[edgeSelected.from].title}<span className="edge-verb">{edgeSelected.label} ↓</span>{dict[edgeSelected.to].title}</h2><p>{edgeSelected.explain}</p><div className="source-note">关系依据：当前会话的项目设计；不是运行状态证明。</div><button onClick={()=>setEdgeSelected(null)}>返回节点说明</button></>:<>
    <div className="eyebrow" style={{color:CATEGORIES[chosen.cat].color}}>{CATEGORIES[chosen.cat].name}</div><h2>{chosen.title}</h2><p className="meaning">{chosen.meaning}</p>
    <div className="io">{chosen.io.map(line=><p key={line}>{line}</p>)}</div><h3>设计里怎么处理</h3><ul>{chosen.checks.map(line=><li key={line}>{line}</li>)}</ul>
    <div className="example"><span>举个例子</span><p>{chosen.example}</p></div>
    <div className="next-nodes"><h3>沿关系继续看</h3>{EDGES.filter(e=>view.edges.includes(e.id)&&(e.from===selected||e.to===selected)).map(e=>{const other=e.from===selected?e.to:e.from;return <button key={e.id} onClick={()=>jump(other)}>{dict[other].title}<span>{e.label} ↗</span></button>})}</div>
    <details className="provenance"><summary>依据与状态</summary><p>{chosen.source}</p><p>{chosen.status} · {META.date}</p></details></>}
   </aside></div>
  <div className="takeaway"><span>这一张图的重点</span><p>{view.takeaway}</p></div>
  {viewId==='overview'&&<section className="overview-bottom"><div><span className="eyebrow">从哪里进一步看</span><h2>把最容易说虚的两件事，拆开看。</h2></div><button onClick={()=>switchView('quality')}>数据怎样变得可用<span>原始位置、核对过程、证据评价 →</span></button><button onClick={()=>switchView('authorization')}>多人怎样一起研究<span>分别授权、节点计算、复核交付 →</span></button></section>}
  {viewId==='quality'&&<section className="quality-demo" aria-label="数据核对模拟"><div className="demo-title"><span className="eyebrow">动手试一下 / 模拟资料</span><h2>核对一个数值，看看什么变了。</h2><p>这里只演示来源与质量标记，不评价任何疾病。</p></div><div className="quality-grid"><div className="report"><div className="report-head">模拟检查记录 <small>第 1 页</small></div><div className="report-meta">记录日期：2026-10-01<br/>来源编号：示例-001</div><div className="report-row report-tablehead"><span>项目</span><span>结果</span><span>单位</span></div><div className={'report-row '+(located?'located':'')}><span>模拟指标 A</span><strong>126</strong><span>示例单位</span></div><div className="location-note">{located?'已定位：第 1 页，中部表格第 1 行':'点击右侧按钮，定位需要核对的区域'}</div><div className="report-watermark">模拟资料 · 无医学含义</div></div><div className="quality-state"><div className="state-label">整理后的记录 <span className={checked?'badge okay':'badge waiting'}>{checked?'已人工核对':'待人工核对'}</span></div><div className="field-value">{checked?'126':'12?'}<small>模拟指标 A</small></div><p>观察日期：2026-10-01<br/>入库日期：2026-10-03<br/>单位：已保留　来源：可定位</p><div className="actions"><button onClick={()=>setLocated(true)}>定位原始位置</button><button className="primary" disabled={!located||checked} onClick={()=>{setChecked(true);setNotice('已核对模拟字段；证据等级未因此升级。')}}>确认原图为 126</button></div><div className="revision">{checked?'修订：12? → 126；核对方式：人工对照模拟原图。':'候选字段尚未确认，不静默视为有效数值。'}</div></div><div className="evidence-state"><span className="eyebrow">研究结论这一层</span><h3>证据等级</h3><div className="evidence-grade">待评定</div><p>{checked?'字段核对已完成，但还没有形成或评价研究结论。':'研究尚未完成，不能仅凭提取结果判定证据等级。'}</p><ul><li>评价哪个具体结论？</li><li>采用什么标准，依据是什么？</li><li>谁来复核，仍有哪些不确定性？</li></ul><button onClick={()=>select('certainty')}>查看图中的证据评价</button></div></div><button className="reset-link" onClick={()=>{setLocated(false);setChecked(false)}}>重置这次核对示例</button></section>}
  {viewId==='authorization'&&<section className="auth-demo" aria-label="多人授权模拟"><div className="demo-title"><span className="eyebrow">动手试一下 / 页面内模拟</span><h2>改变一个人的决定，计算会怎样变化？</h2><p>固定任务：汇总获准主体的模拟指标均值。三人门槛仅用于解释输出检查，不是隐私安全标准。</p></div><div className="grant-grid">{['a','b','c'].map(id=><div className="grant-person" key={id}><span>数据提供者</span><h3>{{a:'甲',b:'乙',c:'丙'}[id]}</h3><label>本次决定<select aria-label={`${{a:'甲',b:'乙',c:'丙'}[id]}的授权状态`} value={grants[id]} onChange={e=>changeGrant(id,e.target.value)}>{Object.entries(STATUS).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label><p>{ALLOWED.has(grants[id])?'本人的许可有效，仍需检查其他条件。':'本人的资料不进入后续读取与计算。'}</p></div>)}</div><div className="execution"><div className="execution-controls"><label><input type="checkbox" checked={resource} onChange={e=>changeResource(e.target.checked)}/>资源方接受约定条件</label><div className="execution-actions"><button className="primary" onClick={run}>1. 运行受控计算</button><label><input type="checkbox" checked={reviewed} disabled={!current||job.status==='released'} onChange={e=>{setReviewed(e.target.checked);log(e.target.checked?'指定复核者完成本次模拟复核。':'复核标记取消，暂不能交付。')}}/>指定复核完成</label><button onClick={release} disabled={!current||!reviewed||job.status==='released'}>2. 放行并交付</button></div><p className="demo-message" role="status">{demoMessage}</p></div><div className="delivery-result" aria-live="polite"><span>约定受众看到的结果</span>{current&&job.status==='released'?<><strong>{job.mean.toFixed(2)}</strong><p>模拟总体均值 · {job.count} 人 · 已复核交付</p></>:<><strong className="locked">尚未交付</strong><p>{current?'计算已完成，结果等待放行。':'等待有效授权、资源与计算。'}</p></>}</div></div><details className="audit" open><summary>本次页面演示的使用与交付记录（{audit.length}）</summary>{audit.length?<ol>{audit.map(a=><li key={a.id}><span>{String(a.id).padStart(2,'0')}</span>{a.message}</li>)}</ol>:<p>改变授权或执行计算后，记录会出现在这里。</p>}{delivered.length>0&&<div className="history"><strong>已交付事实仍保留</strong>{delivered.map((d,i)=><p key={i}>{d.id}：{d.count} 人，模拟均值 {d.mean.toFixed(2)}。后续撤回不会抹掉已发生的交付。</p>)}</div>}</details><button className="reset-link" onClick={resetDemo}>重置演示（清空本页模拟记录）</button></section>}
  <div className="notice" role="status" aria-live="polite">{notice}</div><footer><span>内容依据：本次项目讨论 · 可视化版本 0.1 · {META.date}</span><span>离线图解，不连接个人资料库；演示状态刷新重置，布局保存在本浏览器。</span></footer>
  {tip&&createPortal(<div className="tooltip" role="tooltip" style={{left:Math.max(8,Math.min(tip.x+12,innerWidth-300)),top:Math.max(8,Math.min(tip.y+16,innerHeight-146))}}><strong>{dict[tip.id].title}</strong><p>{dict[tip.id].meaning}</p></div>,document.body)}
 </div>
}
createRoot(document.getElementById('root')).render(<App/>);
