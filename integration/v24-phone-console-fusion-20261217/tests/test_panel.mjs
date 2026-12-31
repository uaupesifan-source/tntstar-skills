import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mountRC1Panel,projectRC1} from '../host/v24-addon/v24-panel.mjs';
class E{
  constructor(doc,tag){this.ownerDocument=doc;this.tag=tag;this.children=[];this.textContent='';}
  get firstChild(){return this.children[0]??null}
  appendChild(e){this.children.push(e);e.parent=this;return e}
  replaceChildren(){this.children=[]}
  setAttribute(){}
  remove(){this.parent.children=this.parent.children.filter(x=>x!==this)}
}
const doc={createElement(tag){return new E(doc,tag)}};
const root=()=>doc.createElement('div');
const snapshot=()=>({mode:'ISOLATED_TEST_ONLY',approval_entry:'MAIN-GROK',parent_task:'demo',roles:[{id:'WIN-01',status:'TEST_ONLINE',device:'secret-device'}],tasks:[{id:'<img onerror=bad()>',owner:'WIN-01',status:'RUNNING',version:2,spec:'private',approval:'secret'}],meetings:[{body:'private'}],policy:{spent:100,reserved:20,failures:0,stopped:0}});
const flatten=e=>[e.textContent,...e.children.flatMap(flatten)].join('|');
test('projection excludes private fields and keeps canonical IDs',()=>{const p=projectRC1(snapshot());assert.equal(p.tasks[0].id,'<img onerror=bad()>');assert(!JSON.stringify(p).includes('private'));assert(!JSON.stringify(p).includes('secret'));});
test('reject wrong origin mode, bad approval, corrupt policy and duplicate IDs',()=>{for(const patch of [{mode:'PRODUCTION'},{approval_entry:'TONY-01'},{policy:{spent:2000,reserved:1,failures:0,stopped:0}},{roles:[...snapshot().roles,...snapshot().roles]}])assert.throws(()=>projectRC1({...snapshot(),...patch}));});
test('do not overwrite original interface',()=>{const r=root();r.appendChild(root());assert.throws(()=>mountRC1Panel(r,{getSnapshot:snapshot}));assert.equal(r.children.length,1);});
test('three logical host slots and unmount preserve surrounding UI',async()=>{const hosts=['phone','desktop','web'].map(n=>{const h=root(),old=root(),slot=root();old.textContent=n;h.appendChild(old);h.appendChild(slot);return {h,old,slot,api:mountRC1Panel(slot,{getSnapshot:snapshot})}});for(const h of hosts)assert(await h.api.refresh());assert.equal(new Set(hosts.map(h=>flatten(h.slot))).size,1);for(const h of hosts){h.api.dispose();assert.equal(h.h.children[0],h.old);assert.equal(h.slot.children.length,0)}});
test('reject failed read; no stale data or error detail leak',async()=>{const r=root();let fail=false;const a=mountRC1Panel(r,{getSnapshot:()=>{if(fail)throw Error('secret');return snapshot()}});assert(await a.refresh());fail=true;assert.equal(await a.refresh(),false);assert(!flatten(r).includes('WIN-01'));assert(!flatten(r).includes('secret'));});
test('out of order responses never roll back current view',async()=>{let callback;const r=root();let i=0;const a=mountRC1Panel(r,{getSnapshot:()=>++i===1?new Promise(resolve=>callback=resolve):snapshot()});const first=a.refresh();assert(await a.refresh());callback({...snapshot(),tasks:[]});assert.equal(await first,false);assert(flatten(r).includes('RUNNING'));});
test('dispose invalidates pending reads',async()=>{let cb;const r=root();const a=mountRC1Panel(r,{getSnapshot:()=>new Promise(resolve=>cb=resolve)});const p=a.refresh();a.dispose();cb(snapshot());assert.equal(await p,false);assert.equal(r.children.length,0)});
test('literal untrusted data is text only',async()=>{const r=root();const a=mountRC1Panel(r,{getSnapshot:snapshot});await a.refresh();assert(flatten(r).includes('<img onerror=bad()>'));assert(!r.children.some(e=>e.tag==='img'));});
