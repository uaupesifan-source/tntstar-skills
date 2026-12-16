// TNTSTAR V2.4 incremental read-only panel. Host retains identity, UI and authority.
const ROLES = new Set(['HQ','MAIN-GROK','TONY-01','MAC-01','WIN-01','CURSOR','MUSE','XIAODOU','DFY-17','DFY-14','HQ-DOT','COE']);
const STATUS = new Set(['NOT_CONNECTED','TEST_ONLINE','STALE','ONLINE','OFFLINE','UNKNOWN']);
const TASK_STATUS = new Set(['WAITING_REVIEW','APPROVED','RUNNING','RESULT_READY','BLOCKED','VERIFIED','DONE','RECEIVED','CLAIMED','STARTED','ARTIFACT_VERIFIED','NO_REPORT']);
const str = (x,n=120) => typeof x==='string' && x.length>0 && x.length<=n;
const count = x => Number.isSafeInteger(x) && x>=0;
function assert(x,msg){if(!x)throw new Error(msg);}
export function projectRC1(raw){
  assert(raw?.mode==='ISOLATED_TEST_ONLY' && raw.approval_entry==='MAIN-GROK','not RC1 synthetic snapshot');
  assert(str(raw.parent_task) && Array.isArray(raw.roles) && Array.isArray(raw.tasks) && Array.isArray(raw.meetings),'invalid rows');
  const p=raw.policy;
  assert(p && [p.spent,p.reserved,p.failures].every(count) && [0,1].includes(p.stopped) && p.spent+p.reserved<=2000,'invalid policy');
  const ids=new Set();
  const roles=raw.roles.map(r=>{
    assert(ROLES.has(r.id)&&!ids.has(r.id)&&STATUS.has(r.status),'invalid role');
    ids.add(r.id);return {id:r.id,status:r.status};
  });
  const taskIds=new Set();
  const tasks=raw.tasks.map(t=>{
    assert(str(t.id)&&!taskIds.has(t.id)&&ROLES.has(t.owner)&&TASK_STATUS.has(t.status)&&count(t.version),'invalid task');
    taskIds.add(t.id);return {id:t.id,owner:t.owner,status:t.status,version:t.version};
  });
  return {source:'RC1_TEST',parent_task:raw.parent_task,approval_entry:'MAIN-GROK',roles,tasks,
    meeting_count:raw.meetings.length,policy:{spent_fen:p.spent,reserved_fen:p.reserved,limit_fen:2000,failures:p.failures,stopped:p.stopped===1}};
}
function money(n){return (n/100).toFixed(2)+' 元';}
function line(doc,parent,tag,content){const el=doc.createElement(tag);el.textContent=content;parent.appendChild(el);return el;}
// Host supplies an existing, explicitly allocated empty element in its own UI.
// No fetch, credentials, storage, timers, global CSS, mutation or approval action.
export function mountRC1Panel(root,{getSnapshot}={}){
  assert(root && root.ownerDocument && typeof getSnapshot==='function','explicit host reader and mount slot required');
  assert(!root.firstChild,'slot must be empty; refusing to overwrite original UI');
  const doc=root.ownerDocument, section=doc.createElement('section');
  section.className='tntstar-v24-addon';section.setAttribute('aria-label','V2.4 测试状态');
  root.appendChild(section);
  let seq=0,disposed=false;
  function render(view){
    section.replaceChildren();
    line(doc,section,'h2','智能体协作 · V2.4');
    line(doc,section,'p','隔离演示 · 非真实在线/费用 · 审批：主 Grok');
    if(!view){line(doc,section,'p','状态未知 / 无法读取。未授权执行。');return;}
    const p=view.policy;
    line(doc,section,'p','熔断：'+(p.stopped?'已停止':'未触发（测试）')+' · 失败 '+p.failures+' 次');
    line(doc,section,'p','测试额度：已用 '+money(p.spent_fen)+' / 预留 '+money(p.reserved_fen)+' / 上限 '+money(p.limit_fen));
    line(doc,section,'p','会议记录 '+view.meeting_count+' 条 · 任务 '+view.tasks.length+' 项');
    const ul=line(doc,section,'ul','');
    for(const r of view.roles) line(doc,ul,'li',r.id+' · '+r.status);
    const taskList=line(doc,section,'ul','');
    for(const t of view.tasks)line(doc,taskList,'li',t.id+' · '+t.owner+' · '+t.status+' · v'+t.version);
  }
  async function refresh(){
    if(disposed)return false;
    const n=++seq;render(null);
    try{
      const v=projectRC1(await getSnapshot());
      if(disposed||n!==seq)return false;
      render(v);return true;
    }catch{
      if(!disposed&&n===seq)render(null);
      return false;
    }
  }
  function dispose(){if(disposed)return;disposed=true;seq++;section.remove();}
  render(null);
  return {refresh,dispose};
}
