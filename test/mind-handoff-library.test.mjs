import test from 'node:test';
import assert from 'node:assert/strict';
import {createHandoffLibrary} from '../public/mind-handoff-library.mjs';
import {createMindWorkspace} from '../public/mind-workspace.mjs';
class Element {
 children=[];events={};style={};attributes={};value='';hidden=false;disabled=false;ownText='';
 classList={add:()=>{}};
 constructor(tag='div'){this.tag=tag;}
 set textContent(v){this.ownText=String(v);this.children=[];}get textContent(){return this.ownText+this.children.map(n=>n.textContent).join('');}
 setAttribute(k,v){this.attributes[k]=String(v);}getAttribute(k){return this.attributes[k]??null;}
 append(...nodes){this.children.push(...nodes);}appendChild(n){this.append(n);return n;}removeChild(n){this.children.splice(this.children.indexOf(n),1);return n;}replaceChildren(...nodes){this.ownText='';this.children=[...nodes];}get firstChild(){return this.children[0]??null;}
 addEventListener(k,fn){this.events[k]=fn;}emit(k){return this.events[k]?.({target:this,preventDefault(){}});}
 set innerHTML(_){throw Error('HTML execution sink is forbidden');}
}
const all=root=>[root,...root.children.flatMap(all)];
const row=(id='a',doc={})=>({record_id:id,revision_id:73,project_id:'onoes-mesh',kind:'project_fact',source_class:'agent_handoff',claim:JSON.stringify({schema:'onoes-handoff/v1',author:'nims',handoff_id:'nims/'+id,project_id:'onoes-mesh',revision:166,next_action:'Continue the library',...doc}),provenance:[{type:'handoff',ref:'fixture:read-only',content_hash:'source-hash'}]});
const page=(records=[row()],next_cursor=null)=>({schema:'onoes-mind-handoff-catalog/v1',source:'canonical_ledger',requestId:'fixture',observedAt:'2026-12-04T20:00:00Z',records,next_cursor});
function fixture(reply=async()=>page(),copyText){
 const root=new Element(),kept=new Element('aside');kept.textContent='EXISTING MEMORY VIEW';root.append(kept);const calls=[];
 const view=createHandoffLibrary({root,copyText,doc:{createElement:tag=>new Element(tag)},request:async(...args)=>{calls.push(args);return reply(...args);}});
 const find=text=>all(root).find(n=>n.tag==='button'&&n.textContent===text);
 return {root,kept,view,calls,load:find('Load shared handoffs'),more:find('Load more handoffs'),search:all(root).find(n=>n.tag==='input'),status:all(root).find(n=>n.getAttribute('role')==='status'),detail:all(root).find(n=>n.tag==='article'),list:all(root).find(n=>n.tag==='ul')};
}
const openFirst=f=>all(f.list).find(n=>n.tag==='button')?.emit('click');
test('library preserves existing screen and never reads without an explicit click',async()=>{const f=fixture();assert.equal(f.root.children[0],f.kept);assert.equal(f.load.disabled,true);assert.equal(f.calls.length,0);f.view.setAvailable(true);assert.equal(f.calls.length,0);f.search.value='nims';await f.search.emit('input');assert.equal(f.calls.length,0);await f.load.emit('click');assert.equal(f.calls.length,1);assert.deepEqual(f.calls[0],['/api/mind/handoffs',{method:'POST',body:JSON.stringify({limit:8,after:null})}]);});
test('library shows named authors, revision and safe source details',async()=>{const f=fixture(async()=>page([versioned('a','guide',166,'Continue the library')]));f.view.setAvailable(true);await f.load.emit('click');assert.match(f.list.textContent,/nims.*onoes-mesh.*revision 166/);openFirst(f);assert.equal(f.detail.hidden,false);for(const value of ['nims/onoes-mesh/guide','Author: nims','Document revision: 166','Record revision: 230','Continue the library','handoff:nims/onoes-mesh/guide@166','source-hash','Snapshot only'])assert.ok(f.detail.textContent.includes(value),value);assert.equal(f.calls.length,1);});
test('untrusted handoff fields remain text, not markup or links',async()=>{const attack='<img src=x onerror=alert(1)>';const f=fixture(async()=>page([row('a',{handoff_id:attack}),versioned('b','guide',206,attack)]));f.view.setAvailable(true);await f.load.emit('click');openFirst(f);assert.ok(f.detail.textContent.includes(attack));await all(f.list).filter(n=>n.tag==='button')[1].emit('click');assert.ok(f.detail.textContent.includes(attack));assert.equal(all(f.root).some(n=>['img','script','a'].includes(n.tag)),false);});
test('filter searches only loaded summaries without another network request',async()=>{const f=fixture(async()=>page([row('a'),versioned('b','second',166,'Copper fixture')]));f.view.setAvailable(true);await f.load.emit('click');f.search.value='COPPER';await f.search.emit('input');assert.match(f.list.textContent,/second/);assert.doesNotMatch(f.list.textContent,/nims\/a/);f.search.value='not present';await f.search.emit('input');assert.match(f.list.textContent,/No matching loaded handoffs/);assert.equal(f.calls.length,1);});
test('pagination uses verified raw cursor and stops at the terminal page',async()=>{let n=0;const f=fixture(async()=>++n===1?page([row('a')],'a'):page([row('b')],null));f.view.setAvailable(true);await f.load.emit('click');assert.equal(f.more.hidden,false);await f.more.emit('click');assert.deepEqual(JSON.parse(f.calls[1][1].body),{limit:8,after:'a'});assert.match(f.list.textContent,/nims/);assert.equal(f.list.children.length,2);assert.equal(f.more.hidden,true);});
test('malformed documents are omitted but valid raw cursor still advances',async()=>{const f=fixture(async()=>page([{...row('a'),claim:'not JSON'}],'a'));f.view.setAvailable(true);await f.load.emit('click');assert.equal(all(f.list).filter(n=>n.tag==='button').length,0);assert.match(f.status.textContent,/1 malformed/);assert.equal(f.more.hidden,false);});
test('empty successful catalog is distinct from failure',async()=>{const f=fixture(async()=>page([]));f.view.setAvailable(true);await f.load.emit('click');assert.match(f.root.textContent,/No shared handoffs found/);assert.doesNotMatch(f.status.textContent,/unavailable/);assert.equal(f.more.hidden,true);});
test('invalid pages never display records or accept a forged next cursor',async()=>{
 const cases=[{...page(),observedAt:'bad'},page(Array.from({length:9},(_,i)=>row('a'+i))),page([row('a')],'other'),page([],'a'),page([row('a'),row('a')]),page([row('z'),row('a')]),page([row('a\n')]),{...page(),source:'unverified'},{...page(),schema:'other'}];
 for(const body of cases){const f=fixture(async()=>body);f.view.setAvailable(true);await f.load.emit('click');assert.match(f.status.textContent,/unavailable/);assert.equal(f.detail.hidden,true);assert.equal(all(f.list).some(n=>n.tag==='button'),false);}
});
test('access loss and clear erase snapshots, drafts and late success',async()=>{for(const end of [f=>f.view.clear(),f=>f.view.setAvailable(false)]){let release;const f=fixture(()=>new Promise(resolve=>release=resolve));f.view.setAvailable(true);const work=f.load.emit('click');f.search.value='private';end(f);release(page());await work;assert.equal(f.search.value,'');assert.equal(f.detail.hidden,true);assert.equal(all(f.list).some(n=>n.tag==='button'),false);assert.equal(f.load.disabled,true);assert.match(f.status.textContent,/Connect/);}});
test('stale rejection cannot replace a newer connection state',async()=>{let reject;const f=fixture(()=>new Promise((_r,j)=>reject=j));f.view.setAvailable(true);const work=f.load.emit('click');f.view.clear();f.view.setAvailable(true);reject(Error('SENSITIVE'));await work;assert.match(f.status.textContent,/Load handoffs/);assert.doesNotMatch(f.status.textContent,/SENSITIVE|unavailable/);assert.equal(f.load.disabled,false);});
test('busy state prevents duplicate reads and editing the filter',async()=>{let release;const f=fixture(()=>new Promise(resolve=>release=resolve));f.view.setAvailable(true);const work=f.load.emit('click');assert.equal(f.search.disabled,true);assert.equal(f.load.disabled,true);await f.load.emit('click');assert.equal(f.calls.length,1);release(page());await work;assert.equal(f.search.disabled,false);assert.equal(f.load.disabled,false);});
test('failed More retains and labels the earlier snapshot; refresh failure clears it',async()=>{let n=0;const f=fixture(async()=>{if(++n===1)return page([row()],'a');throw Error('SENSITIVE-ERROR');});f.view.setAvailable(true);await f.load.emit('click');openFirst(f);await f.more.emit('click');assert.equal(f.detail.hidden,false);assert.match(f.status.textContent,/Earlier snapshot retained/);assert.doesNotMatch(f.status.textContent,/SENSITIVE/);await f.load.emit('click');assert.equal(f.detail.hidden,true);assert.equal(all(f.list).some(n=>n.tag==='button'),false);assert.match(f.status.textContent,/unavailable/);});
test('raw row cap also bounds pages of malformed documents',async()=>{let pageNo=0;const f=fixture(async()=>{const rows=Array.from({length:8},(_,i)=>({...row(String(++pageNo).padStart(4,'0')),claim:'bad'}));return page(rows,rows.at(-1).record_id);});f.view.setAvailable(true);await f.load.emit('click');for(let i=1;i<20;i++)await f.more.emit('click');assert.equal(f.calls.length,20);assert.equal(f.more.hidden,true);assert.match(f.status.textContent,/160|limit|bounded/i);});
test('absent root is a harmless no-op',()=>{const view=createHandoffLibrary({root:null});assert.doesNotThrow(()=>{view.setAvailable(true);view.clear();});});
test('reaching the paging cap still permits a fresh Load',async()=>{let counter=0;const f=fixture(async()=>{const rows=Array.from({length:8},()=>row(String(++counter).padStart(4,'0')));return page(rows,rows.at(-1).record_id);});f.view.setAvailable(true);await f.load.emit('click');for(let i=1;i<20;i++)await f.more.emit('click');assert.equal(f.calls.length,20);await f.load.emit('click');assert.equal(f.calls.length,21);assert.equal(JSON.parse(f.calls[20][1].body).after,null);assert.equal(f.list.children.length,8);});
test('actual Mind workspace wires one library and clears it with the parent session',async()=>{const root=new Element(),calls=[];const view=createMindWorkspace({root,doc:{createElement:tag=>new Element(tag)},openTask(){},request:async(...args)=>{calls.push(args);return page();}});assert.equal(root.children.length,3);assert.match(root.children[0].textContent,/Onoes-Mind memory/);assert.equal(root.children[1].tag,'details');assert.match(root.children[2].textContent,/Shared handoff library/);view.setAvailable(true);assert.equal(calls.length,0);const load=all(root).find(n=>n.tag==='button'&&n.textContent==='Load shared handoffs');await load.emit('click');assert.match(root.children[2].textContent,/revision 166/);view.clear();assert.doesNotMatch(root.children[2].textContent,/revision 166/);assert.equal(load.disabled,true);});

const selected = (key='sample-guide-20300102') => {
 const handoff_id='nims/onoes-mesh/'+key;
 return {...row(key,{handoff_id,next_action:'Never copy these instructions'}),
   provenance:[{type:'agent_handoff',ref:'handoff:'+handoff_id+'@166',content_hash:'source-hash'}]};
};
const idButton=f=>all(f.detail).find(n=>n.tag==='button' && n.textContent==='Copy handoff ID');
const copyButton=f=>all(f.detail).find(n=>n.tag==='button' && n.textContent==='Copy search words');

test('same project, author and revision still display distinct, filterable handoff IDs',async()=>{
 const f=fixture(async()=>page([selected('alpha'),selected('beta')]));
 f.view.setAvailable(true);await f.load.emit('click');
 const buttons=all(f.list).filter(n=>n.tag==='button');
 assert.match(buttons[0].textContent,/onoes-mesh\/alpha/);
 assert.match(buttons[1].textContent,/onoes-mesh\/beta/);
 await buttons[0].emit('click');
 f.search.value='beta';await f.search.emit('input');
 assert.equal(f.detail.hidden,true);assert.equal(f.detail.textContent,'');
 await buttons[0].emit('click');
 assert.equal(f.detail.hidden,true);
 openFirst(f);assert.match(f.detail.textContent,/onoes-mesh\/beta/);
 assert.equal(f.calls.length,1);
});

test('explicit copy gives Echo only search words, never a claim, revision or command',async()=>{
 const writes=[];
 const f=fixture(async()=>page([selected()]),async text=>writes.push(text));
 f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
 assert.deepEqual(writes,[]);
 assert.match(f.detail.textContent,/nims onoes-mesh sample-guide-20300102/);
 await copyButton(f).emit('click');
 assert.deepEqual(writes,['nims onoes-mesh sample-guide-20300102']);
 assert.match(f.detail.textContent,/Copied/);assert.equal(f.calls.length,1);
});

test('copy is offered only for a matching source and simple ID segments',async()=>{
 for(const item of [
  selected('invalid words'),selected('alpha\n'),selected('a/b'),selected('www.example.com'),
  {...selected(),provenance:selected('other').provenance},
  {...selected(),provenance:[{type:'agent_handoff',ref:'handoff:nims/onoes-mesh/sample-guide-20300102@165'}]},
  {...selected(),claim:selected().claim.replace('"author":"nims"','"author":"echo"')}
 ]){
  const f=fixture(async()=>page([item]));
  f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
  assert.equal(copyButton(f),undefined);
  assert.equal(idButton(f),undefined);
 }
});

test('clipboard failure keeps words selectable and a cleared view cannot copy or reopen',async()=>{
 let attempts=0;
 const f=fixture(async()=>page([selected()]),async()=>{attempts++;throw Error('PRIVATE');});
 f.view.setAvailable(true);await f.load.emit('click');
 const old=all(f.list).find(n=>n.tag==='button');await old.emit('click');
 const copy=copyButton(f);await copy.emit('click');
 assert.match(f.detail.textContent,/Select/);assert.doesNotMatch(f.detail.textContent,/PRIVATE/);
 assert.match(f.detail.textContent,/nims onoes-mesh sample-guide-20300102/);
 f.view.setAvailable(false);f.view.setAvailable(true);await old.emit('click');await copy.emit('click');
 assert.equal(attempts,1);assert.equal(f.detail.hidden,true);assert.equal(f.detail.textContent,'');
});

test('late clipboard completion cannot replace a different selection',async()=>{
 let done;
 const f=fixture(async()=>page([selected('alpha'),selected('beta')]),()=>new Promise(r=>{done=r;}));
 f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
 const pending=copyButton(f).emit('click');
 await all(f.list).filter(n=>n.tag==='button')[1].emit('click');done();await pending;
 assert.match(f.detail.textContent,/onoes-mesh\/beta/);assert.doesNotMatch(f.detail.textContent,/Copied|alpha/);
});


function versioned(id, key, revision, next) {
 const item = selected(key);
 const doc = JSON.parse(item.claim);
 return {...item, record_id:id, revision_id:revision+64,
   claim:JSON.stringify({...doc,revision,next_action:next}),
   provenance:[{...item.provenance[0],ref:'handoff:'+doc.handoff_id+'@'+revision}]};
}

test('refresh replaces one verified handoff and never revives its old action or copy button',async()=>{
 const writes=[];
 const before=versioned('a','guide',205,'Earlier instruction');
 const after=versioned('a','guide',209,'Revised instruction');
 const pages=[page([before]),page([after]),page([])];
 const f=fixture(async()=>pages.shift(),async text=>writes.push(text));
 f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
 const stale=copyButton(f);
 await f.load.emit('click');await stale.emit('click');
 assert.equal(f.detail.hidden,true);openFirst(f);
 assert.match(f.detail.textContent,/Revised instruction/);
 assert.match(f.detail.textContent,/Document revision: 209/);
 assert.doesNotMatch(f.root.textContent,/Earlier instruction|revision 205/);
 await copyButton(f).emit('click');
 assert.deepEqual(writes,['nims onoes-mesh guide']);
 await f.load.emit('click');
 assert.equal(f.detail.hidden,true);assert.doesNotMatch(f.root.textContent,/Revised instruction/);
 assert.equal(f.calls.length,3);
});

test('two verified records for one handoff cannot offer competing next actions or copy targets',async()=>{
 const first=versioned('a','guide',205,'Obsolete step');
 const second=versioned('b','guide',209,'Unconfirmed step');
 const other=versioned('c','unrelated',205,'Allowed step');
 const f=fixture(async()=>page([first,second,other]));
 f.view.setAvailable(true);await f.load.emit('click');
 assert.match(f.root.textContent,/conflict/i);
 const buttons=all(f.list).filter(n=>n.tag==='button');
 assert.equal(buttons.length,1);
 await buttons[0].emit('click');
 assert.match(f.detail.textContent,/Allowed step/);
 assert.ok(copyButton(f));
 f.search.value='Obsolete';await f.search.emit('input');
 assert.equal(all(f.list).filter(n=>n.tag==='button').length,0);
 assert.doesNotMatch(f.root.textContent,/Obsolete step|Unconfirmed step/);
 assert.equal(f.calls.length,1);
});

test('later pages invalidate an open conflicting handoff even under a filter, and a clean reload restores it',async()=>{
 const a=versioned('a','guide',205,'Obsolete step');
 const b=versioned('b','guide',205,'Different step');
 const c=versioned('c','guide',209,'Newer step');
 const pages=[page([a],'a'),page([b],'b'),page([c]),page([c])];
 const writes=[];
 const f=fixture(async()=>pages.shift(),async text=>writes.push(text));
 f.view.setAvailable(true);await f.load.emit('click');
 f.search.value='Obsolete';await f.search.emit('input');openFirst(f);
 const copy=copyButton(f);
 await f.more.emit('click');
 assert.equal(f.detail.hidden,true);assert.equal(f.detail.textContent,'');
 assert.match(f.root.textContent,/conflict/i);
 await copy.emit('click');assert.deepEqual(writes,[]);
 await f.more.emit('click');
 assert.equal(JSON.parse(f.calls[2][1].body).after,'b');
 f.search.value='';await f.search.emit('input');
 assert.equal(all(f.list).filter(n=>n.tag==='button').length,0);
 assert.match(f.root.textContent,/conflict/i);
 await f.load.emit('click');openFirst(f);
 assert.doesNotMatch(f.root.textContent,/conflict/i);
 assert.match(f.detail.textContent,/Newer step/);assert.ok(copyButton(f));
 assert.equal(f.calls.length,4);
});

test('a claim quoting another handoff ID without its matching source cannot suppress a verified result',async()=>{
 const verified=versioned('a','guide',209,'Current step');
 const quoted={...versioned('b','guide',210,'Unverified'),provenance:row().provenance};
 const f=fixture(async()=>page([verified,quoted]));
 f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
 assert.doesNotMatch(f.root.textContent,/conflict/i);
 assert.match(f.detail.textContent,/Current step/);
 assert.ok(copyButton(f));
});

test('an unsupported next step is neither displayed nor searchable, even on the first page',async()=>{
 const claimed=versioned('a','guide',210,'Misleading instruction');
 const valid=versioned('b','guide',209,'Current direction');
 for(const item of [
  {...claimed,provenance:[]},
  {...claimed,provenance:valid.provenance},
  {...claimed,provenance:selected('another').provenance},
  {...claimed,claim:claimed.claim.replace('"author":"nims"','"author":"echo"')},
  row('a',{next_action:'Misleading instruction'})
 ]){
  const pages=[page([item],'a'),page([valid])];
  const f=fixture(async()=>pages.shift());
  f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
  assert.doesNotMatch(f.detail.textContent,/Misleading instruction/);
  assert.match(f.list.textContent,/source unconfirmed/i);
  assert.match(f.detail.textContent,/source unconfirmed/i);
  assert.match(f.detail.textContent,/Provenance/);
  assert.equal(copyButton(f),undefined);
  f.search.value='Misleading';await f.search.emit('input');
  assert.equal(all(f.list).filter(n=>n.tag==='button').length,0);
  await f.more.emit('click');
  f.search.value='Current direction';await f.search.emit('input');openFirst(f);
  assert.match(f.detail.textContent,/Current direction/);
  assert.ok(copyButton(f));assert.equal(f.calls.length,2);
 }
});

test('source matching is independent of the stricter clipboard format',async()=>{
 const item=versioned('a','release.2',206,'Inspect revision');
 const f=fixture(async()=>page([item]));
 f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
 assert.match(f.detail.textContent,/Inspect revision/);
 assert.equal(copyButton(f),undefined);
});

test('copy ID supplies only the stable shared key and serializes both copy actions',async()=>{
 const writes=[];
 let finish;
 const f=fixture(async()=>page([versioned('a','guide',209,'Never copy this')]),
   value=>new Promise(resolve=>{writes.push(value);finish=resolve;}));
 f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
 assert.deepEqual(writes,[]);
 const id=idButton(f);
 assert.ok(id);
 const pending=id.emit('click');
 assert.equal(copyButton(f).disabled,true);
 await copyButton(f).emit('click');
 finish();await pending;
 assert.equal(copyButton(f).disabled,false);
 assert.deepEqual(writes,['nims/onoes-mesh/guide']);
 assert.match(f.detail.textContent,/Copied/);
 f.view.setAvailable(false);f.view.setAvailable(true);
 await id.emit('click');
 assert.equal(writes.length,1);assert.equal(f.calls.length,1);
});

test('only in-range IDs offer exact lookup and clipboard errors stay private',async()=>{
 for(const length of [128,129]){
  const key='x'.repeat(length-'nims/onoes-mesh/'.length);
  const f=fixture(async()=>page([selected(key)]),async()=>{throw Error('PRIVATE');});
  f.view.setAvailable(true);await f.load.emit('click');openFirst(f);
  assert.ok(copyButton(f));
  if(length===129){assert.equal(idButton(f),undefined);continue;}
  assert.ok(idButton(f));
  await idButton(f).emit('click');
  assert.match(f.detail.textContent,/Select the handoff ID/);
  assert.doesNotMatch(f.detail.textContent,/PRIVATE/);
  assert.equal(f.detail.firstChild.style.userSelect,'all');
 }
});

test('a repeated connection notice preserves a pending, empty or failed handoff read', async () => {
  let finish;
  const f = fixture(() => new Promise(resolve => { finish = resolve; }));
  f.view.setAvailable(true);
  const initial = f.status.textContent;
  assert.match(initial, /Load handoffs/);
  const pending = f.load.emit('click');
  const loading = f.status.textContent;
  assert.match(loading, /Loading/);
  f.view.setAvailable(true);
  assert.equal(f.status.textContent, loading);
  assert.equal(f.load.disabled, true);
  finish(page([]));
  await pending;
  f.view.setAvailable(true);
  assert.equal(f.status.textContent, 'No shared handoffs found.');
  assert.equal(f.calls.length, 1);
  f.view.setAvailable(false);
  assert.match(f.status.textContent, /Connect to browse/);
  f.view.setAvailable(true);
  assert.equal(f.status.textContent, initial);
  assert.equal(f.calls.length, 1);

  const failed = fixture(async () => { throw Error('offline'); });
  failed.view.setAvailable(true);
  await failed.load.emit('click');
  failed.view.setAvailable(true);
  assert.match(failed.status.textContent, /unavailable/);
  assert.equal(failed.calls.length, 1);
});

function dualReader(reply) {
 const root = new Element(), calls = [];
 const view = createMindWorkspace({root,doc:{createElement:tag=>new Element(tag)},request:async path=>{
   if(path==='/api/mind/status') return {configured:true,source:'disposable_fixture'};
   calls.push(path);
   return reply(path);
 }});
 view.setAvailable(true);
 const button = text => all(root).find(n=>n.tag==='button' && n.textContent===text);
 const query = all(root).find(n=>n.id==='mind-query');
 const load = () => button('Load shared handoffs').emit('click');
 const search = () => button('Read matching memories').emit('click');
 async function connect(){
   await button('Check memory connection').emit('click');
   query.value='guide';
   query.emit('input');
 }
 return {root,calls,query,view,load,search,connect,open:()=>openFirst({list:all(root).find(n=>n.tag==='ul')})};
}
function snapshot(path,revision,action) {
 const result = page([versioned('a','guide',revision,action)]);
 if (path==='/api/mind/recall') result.schema='onoes-mind-recall/v1';
 else assert.equal(path,'/api/mind/handoffs');
 return result;
}
for (const first of ['load','search']) {
 const second=first==='load'?'search':'load';
 test('a new '+second+' read retires the previous handoff even after reconnecting controls',async()=>{
   let turn=0;
   const ui=dualReader(path=>++turn===1?snapshot(path,1,'Use coupon A'):snapshot(path,2,'Hold for approval'));
   await ui.connect();
   await ui[first]();
   if(first==='load') ui.open();
   assert.match(ui.root.textContent,/Use coupon A/);
   await ui[second]();
   if(second==='load') ui.open();
   ui.view.setAvailable(true);
   assert.match(ui.root.textContent,/Hold for approval/);
   assert.doesNotMatch(ui.root.textContent,/Use coupon A/);
   assert.equal(ui.query.value,'guide');
   assert.equal(ui.calls.length,2);
 });
 test('late '+first+' cannot restore an older handoff after '+second,async()=>{
   let finish;
   const ui=dualReader(path=>finish?snapshot(path,2,'Hold for approval'):new Promise(resolve=>{
     finish=()=>resolve(snapshot(path,1,'Use coupon A'));
   }));
   await ui.connect();
   const pending=ui[first]();
   await ui[second]();
   finish();
   await pending;
   ui.open();
   assert.match(ui.root.textContent,/Hold for approval/);
   assert.doesNotMatch(ui.root.textContent,/Use coupon A|revision 1\b/);
   assert.equal(ui.calls.length,2);
   ui.view.clear();
   assert.equal(ui.query.value,'');
   assert.doesNotMatch(ui.root.textContent,/Hold for approval/);
 });
}

test('switching during pagination clears old rows, keeps both inputs and ignores the late page',async()=>{
 let finish, pages=0;
 const ui=dualReader(path=>{
   if(path==='/api/mind/recall') return snapshot(path,2,'New decision');
   if(++pages===1) {
     return page([versioned('a','guide',1,'Old decision')],'a');
   }
   return new Promise(resolve=>{finish=()=>resolve(page([versioned('b','guide',1,'Late decision')]))});
 });
 await ui.connect();
 await ui.load();
 const filter=all(ui.root).find(n=>n.placeholder==='Author, project or next action');
 filter.value='guide';
 filter.emit('input');
 ui.open();
 const more=all(ui.root).find(n=>n.textContent==='Load more handoffs');
 const pending=more.emit('click');
 await ui.search();
 finish();
 await pending;
 assert.match(ui.root.textContent,/New decision/);
 assert.doesNotMatch(ui.root.textContent,/Old decision|Late decision|revision 1\b/);
 assert.equal(more.hidden,true);
 assert.equal(filter.value,'guide');
 assert.equal(ui.query.value,'guide');
 assert.equal(ui.calls.length,3);
 ui.view.setAvailable(false);
 assert.equal(filter.value,'');
 assert.equal(ui.query.value,'');
 assert.doesNotMatch(ui.root.textContent,/New decision/);
});
for (const outcome of ['empty','offline']) {
 test('an '+outcome+' replacement never falls back to a stale instruction',async()=>{
   const ui=dualReader(path=>{
     if(path==='/api/mind/handoffs')return snapshot(path,1,'Expired instruction');
     if(outcome==='offline')throw Error('offline');
     return {...snapshot(path,2,'unused'),records:[]};
   });
   await ui.connect();
   await ui.load();
   ui.open();
   assert.match(ui.root.textContent,/Expired instruction/);
   await ui.search();
   assert.doesNotMatch(ui.root.textContent,/Expired instruction|revision 1\b/);
   assert.match(ui.root.textContent,outcome==='empty'?/No matching records/:/unavailable or invalid/);
   assert.equal(ui.calls.length,2);
 });
}
