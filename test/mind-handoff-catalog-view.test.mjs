import test from 'node:test';
import assert from 'node:assert/strict';
import {createMindHandoffCatalogView,createMindRecallView} from '../public/mind-workspace.mjs';

class Element {
 constructor(tag){this.tag=tag;this.children=[];this.style={};this.attributes=new Map();this.listeners=new Map();this.value='';this.textContent='';}
 append(...nodes){this.children.push(...nodes);}
 replaceChildren(...nodes){this.children=[...nodes];}
 setAttribute(name,value){this.attributes.set(name,String(value));}
 removeAttribute(name){this.attributes.delete(name);}
 addEventListener(name,fn){const list=this.listeners.get(name)||[];list.push(fn);this.listeners.set(name,list);}
 async fire(name,event={}){await Promise.all((this.listeners.get(name)||[]).map(fn=>fn(event)));}
}
const doc={createElement:tag=>new Element(tag)};
const all=n=>[n,...n.children.flatMap(all)];
const button=(root,name)=>all(root).find(n=>n.tag==='button'&&n.textContent===name);
const texts=root=>all(root).map(n=>n.textContent).join('\n');
const payload=(records,next_cursor=null)=>({schema:'onoes-mind-handoff-catalog/v1',source:'canonical_ledger',records,next_cursor});
const record=(id,overrides={})=>({record_id:id,project_id:'fixture',scope_id:'project/onoes-mind/shared',kind:'project_fact',source_class:'agent_handoff',observed_at:null,payload_hash:'fixture-hash',provenance:[{type:'fixture',ref:'fixture:source',content_hash:'hash'}],claim:JSON.stringify({schema:'onoes-handoff/v1',project_id:'fixture',handoff_id:'fixture/'+id,author:'nims',revision:3,next_action:'Read fixture next action',objective:'Literal <img src=x onerror=alert(1)>'}),...overrides});
function setup(request){const root=new Element('main');const calls=[];const view=createMindHandoffCatalogView({root,doc,request:async(...args)=>{calls.push(args);return request(...args);}});return {root,view,calls,browse:button(root,'Browse handoffs'),next:button(root,'Next page'),clear:button(root,'Clear handoffs')};}
function ready(h){h.view.setAvailable(true);h.view.setConnection({configured:true,source:'canonical_ledger'});}
const rows=h=>h.root.children[0].children.at(-1).children.filter(n=>n.tag==='details');

test('catalog is appended, stays quiet and disabled until both availability and verified connection',async()=>{
 const h=setup(()=>payload([]));assert.equal(h.root.children.length,1);assert.equal(h.calls.length,0);assert.equal(h.browse.disabled,true);
 h.view.setAvailable(true);assert.equal(h.browse.disabled,true);await h.browse.fire('click');assert.equal(h.calls.length,0);
 h.view.setConnection({configured:true,source:'unknown'});assert.equal(h.browse.disabled,true);
 h.view.setConnection({configured:true,source:'canonical_ledger'});assert.equal(h.browse.disabled,false);assert.equal(h.calls.length,0);
 await h.browse.fire('click');assert.equal(h.calls.length,1);assert.deepEqual(JSON.parse(h.calls[0][1].body),{limit:8,after:null});
});
test('shared handoffs render collapsed metadata, next action and provenance as text only',async()=>{
 const h=setup(()=>payload([record('rec-a')]));ready(h);await h.browse.fire('click');
 assert.equal(rows(h).length,1);assert.notEqual(rows(h)[0].open,true);assert.match(rows(h)[0].children[0].textContent,/fixture.*nims.*revision 3/);
 assert.match(texts(h.root),/Read fixture next action/);assert.match(texts(h.root),/fixture:source/);assert.match(texts(h.root),/<img src=x/);
 assert.equal(all(h.root).some(n=>n.tag==='img'||n.tag==='script'),false);
});
test('Next replaces a bounded page, Browse restarts, and plain claims use safe fallback',async()=>{
 const first=Array.from({length:8},(_,i)=>record('rec-'+i));const last=[record('rec-8',{claim:'Plain <script>not executable</script>'}),record('rec-9')];
 const h=setup((_route,options)=>JSON.parse(options.body).after===null?payload(first,'rec-7'):payload(last));ready(h);
 await h.browse.fire('click');assert.equal(rows(h).length,8);assert.equal(h.next.hidden,false);
 await h.next.fire('click');assert.equal(rows(h).length,2);assert.deepEqual(JSON.parse(h.calls[1][1].body),{limit:8,after:'rec-7'});assert.equal(h.next.hidden,true);assert.match(texts(h.root),/Plain <script>/);
 await h.browse.fire('click');assert.equal(rows(h).length,8);assert.deepEqual(JSON.parse(h.calls[2][1].body),{limit:8,after:null});
});
test('busy double clicks issue one request and Clear invalidates a delayed reply',async()=>{
 let release;const pending=new Promise(resolve=>{release=resolve;});const h=setup(()=>pending);ready(h);
 const first=h.browse.fire('click');await h.browse.fire('click');assert.equal(h.calls.length,1);assert.equal(h.browse.disabled,true);
 await h.clear.fire('click');release(payload([record('rec-a')]));await first;assert.equal(rows(h).length,0);assert.equal(h.next.hidden,true);
});
test('lock and unconfigured connection discard pending data and require a new connection check',async()=>{
 for(const action of ['lock','unconfigure']){
  let release;const h=setup(()=>new Promise(resolve=>{release=resolve;}));ready(h);const pending=h.browse.fire('click');
  if(action==='lock')h.view.setAvailable(false);else h.view.setConnection({configured:false,source:'not_configured'});
  release(payload([record('rec-a')]));await pending;assert.equal(rows(h).length,0);assert.equal(h.browse.disabled,true);
  h.view.setAvailable(true);assert.equal(h.browse.disabled,true);assert.equal(h.calls.length,1);
 }
});
test('errors and malformed pages clear old results without leaking error details or silently accepting missing cursors',async()=>{
 for(const bad of [()=>{throw Error('secret upstream detail');},()=>({schema:'wrong',source:'canonical_ledger',records:[],next_cursor:null}),()=>({schema:'onoes-mind-handoff-catalog/v1',source:'canonical_ledger',records:[]}),()=>payload(Array.from({length:9},(_,i)=>record('rec-'+i))),()=>payload([record('rec-a')],'different')]){
  let fail=false;const h=setup(()=>fail?bad():payload([record('rec-a')]));ready(h);await h.browse.fire('click');assert.equal(rows(h).length,1);
  fail=true;await h.browse.fire('click');assert.equal(rows(h).length,0);assert.equal(h.next.hidden,true);assert.doesNotMatch(texts(h.root),/secret upstream detail/);assert.match(texts(h.root),/unavailable or invalid/);
 }
});
test('distinct handoff objectives yield distinct summary labels; missing objective falls back to handoff_id; long titles are truncated in labels but retained in expanded text',async()=>{
 const objective=JSON.stringify({schema:'onoes-handoff/v1',project_id:'fixture',handoff_id:'fixture/rec-a',author:'nims',revision:3,next_action:'Read fixture next action',objective:'Alpha objective'});
 const objectiveB=JSON.stringify({schema:'onoes-handoff/v1',project_id:'fixture',handoff_id:'fixture/rec-b',author:'nims',revision:3,next_action:'Read fixture next action',objective:'Beta objective'});
 const noObjective=JSON.stringify({schema:'onoes-handoff/v1',project_id:'fixture',handoff_id:'fixture/rec-c',author:'nims',revision:3,next_action:'Read fixture next action'});
 const longObjective='L'.repeat(120)+'T'.repeat(80);
 const longHandoff=JSON.stringify({schema:'onoes-handoff/v1',project_id:'fixture',handoff_id:'fixture/rec-d',author:'nims',revision:3,next_action:'Read fixture next action',objective:longObjective});
 const h=setup(()=>payload([record('rec-a',{claim:objective}),record('rec-b',{claim:objectiveB}),record('rec-c',{claim:noObjective}),record('rec-d',{claim:longHandoff})]));ready(h);
 await h.browse.fire('click');
 assert.equal(rows(h).length,4);
 const summaries=rows(h).map(r=>r.children[0].textContent);
 const label=summary=>summary.split(' · ')[0];
 assert.equal(label(summaries[0]),'Alpha objective');
 assert.equal(label(summaries[1]),'Beta objective');
 assert.notEqual(summaries[0],summaries[1]);
 assert.match(summaries[2],/^fixture\/rec-c · fixture · recorded author nims · document revision 3$/);
 assert.equal(label(summaries[3]),`${'L'.repeat(96)}…`);
 assert.equal(summaries[3],`${'L'.repeat(96)}… · fixture · recorded author nims · document revision 3`);
 assert.ok(label(summaries[3]).length<=97);
 assert.match(texts(h.root),new RegExp(longObjective));
});
test('existing memory connection enables catalog, original search remains usable and privacy clears both',async()=>{
 const root=new Element('main');const calls=[];const view=createMindRecallView({root,doc,request:async(route,options)=>{
  calls.push(route);if(route==='/api/mind/status')return {configured:true,source:'canonical_ledger'};
  if(route==='/api/mind/handoffs')return payload([record('rec-a')]);
  if(route==='/api/mind/recall')return {schema:'onoes-mind-recall/v1',source:'canonical_ledger',observedAt:'fixture',requestId:'fixture',records:[record('rec-b')]};throw Error('Unexpected route');
 }});
 assert.equal(root.children.length,2);view.setAvailable(true);const browse=button(root,'Browse handoffs');assert.equal(browse.disabled,true);
 await button(root,'Check memory connection').fire('click');assert.equal(browse.disabled,false);await browse.fire('click');
 const query=all(root).find(n=>n.tag==='input');query.value='fixture';await query.fire('input');assert.equal(browse.disabled,false);
 await button(root,'Read matching memories').fire('click');assert.ok(calls.includes('/api/mind/recall'));
 view.setAvailable(false);assert.equal(browse.disabled,true);assert.doesNotMatch(texts(root),/Read fixture next action|fixture:source/);
 view.setAvailable(true);assert.equal(browse.disabled,true);
});
