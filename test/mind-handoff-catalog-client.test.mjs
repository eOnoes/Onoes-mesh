import test from 'node:test';
import assert from 'node:assert/strict';
import {createMindRecallClient,recallInput,validateRecall,catalogInput,validateCatalog} from '../lib/mind-recall.mjs';
import {TaskError} from '../lib/task-store.mjs';

const SCOPE='project/onoes-mind/shared';
const validRecall={schema:'onoes-mind-recall/v1',requestId:'fixture-request',source:'canonical_ledger',observedAt:new Date().toISOString(),records:[]};
const record=(id,overrides={})=>({record_id:id,scope_id:SCOPE,kind:'project_fact',project_id:'tray',payload_hash:'fixture-hash',revision_id:1,claim:'Clearance ±0.2 mm at 21 °C',source_class:'agent_handoff',observed_at:null,provenance:[{type:'fixture',ref:'fixture-ref',content_hash:'fixture-hash'}],...overrides});
const catalogBody=(records,next_cursor)=>({schema:'onoes-mind-handoff-catalog/v1',requestId:'fixture-request',source:'canonical_ledger',observedAt:new Date().toISOString(),records,next_cursor});
const input=(limit=8,after=null)=>({limit,after});
const jsonResponse=(body,status=200)=>new Response(typeof body==='string'?body:JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}});
const clientWith=(fetchImpl,expectedScope=SCOPE)=>createMindRecallClient({baseUrl:'http://127.0.0.1:12345/',token:'synthetic-native-token',expectedScope,fetchImpl,timeoutMs:20});

test('catalogInput accepts only limit/after and rejects extra or malformed fields before fetch',()=>{
 assert.deepEqual(catalogInput(input(1,'cursor-1')),input(1,'cursor-1'));
 assert.deepEqual(catalogInput(input(20,null)),input(20,null));
 for(const bad of [{limit:0,after:null},{limit:21,after:null},{limit:true,after:null},{limit:'8',after:null},{limit:8},{limit:8,after:''},{limit:8,after:'x'.repeat(257)},{limit:8,after:' bad'},{limit:8,after:'bad\nctrl'},{limit:8,after:'-lead'},
  {limit:8,after:null,query:'inject'},{limit:8,after:null,scope:'other'},{limit:8,after:null,principal:'x'},{limit:8,after:null,token:'leak'},{limit:8,after:null,baseUrl:'http://127.0.0.1:9999/'},
  {limit:8,after:undefined},{limit:8,after:0},{limit:8,after:false}])assert.throws(()=>catalogInput(bad),TaskError400());
});
function TaskError400(){return err=>err instanceof Error&&err.status===400;}

test('catalog sends exactly one fixed /v1/handoffs read with strict headers and current revision/provenance',async()=>{
 const calls=[];const body=catalogBody([record('rec-a')],null);
 const paged=catalogBody([record('rec-b')],'rec-b');
 const client=clientWith(async(url,options)=>{calls.push({url:String(url),options});return jsonResponse(JSON.parse(options.body).after===null?body:paged);});
 assert.deepEqual(await client.catalog(input(8)),body);
 assert.equal(calls.length,1);
 assert.equal(calls[0].url,'http://127.0.0.1:12345/v1/handoffs');
 assert.equal(calls[0].options.method,'POST');
 assert.equal(calls[0].options.redirect,'error');
 assert.equal(calls[0].options.cache,'no-store');
 assert.equal(calls[0].options.headers.Authorization,'Bearer synthetic-native-token');
 assert.equal(calls[0].options.headers['Content-Type'],'application/json');
 assert.deepEqual(JSON.parse(calls[0].options.body),{schema:'onoes-mind-handoff-catalog/v1',limit:8,after:null});
 const first=JSON.parse(calls[0].options.body);assert.equal(Object.keys(first).length,3);
 const follow=await client.catalog(input(1,'rec-a'));
 const secondPage=JSON.parse(calls[1].options.body);
 assert.deepEqual(secondPage,{schema:'onoes-mind-handoff-catalog/v1',limit:1,after:'rec-a'});
 assert.deepEqual(follow,paged);
 assert.equal(follow.records[0].record_id,'rec-b');
 assert.equal(follow.records[0].claim,'Clearance ±0.2 mm at 21 °C');
 assert.equal(calls.length,2);
});

test('catalog accepts valid empty records with null cursor and a matching non-null cursor',async()=>{
 const client=clientWith(async()=>jsonResponse(catalogBody([],null)));
 assert.deepEqual((await client.catalog(input(3))).records,[]);
 const paged=catalogBody([record('rec-b')],'rec-b');
 const second=clientWith(async()=>jsonResponse(paged));
 assert.equal((await second.catalog(input(2,'rec-a'))).next_cursor,'rec-b');
});

test('existing recall wire and validator behavior remain unchanged',async()=>{
 const calls=[];const client=clientWith(async(url,options)=>{calls.push({url:String(url),options});return jsonResponse(validRecall);});
 assert.deepEqual(await client.recall({query:'sentinel',limit:8}),validRecall);
 assert.equal(calls.length,1);
 assert.equal(calls[0].url,'http://127.0.0.1:12345/v1/recall');
 assert.deepEqual(JSON.parse(calls[0].options.body),{schema:'onoes-mind-recall/v1',query:'sentinel',limit:8});
 assert.deepEqual(validateRecall(validRecall,8),validRecall);
 assert.throws(()=>recallInput({query:'x',limit:8,scope:'other'}));
});

test('validateCatalog rejects malformed envelopes, records, provenance, ordering and cursors',()=>{
 const good=catalogBody([record('rec-a'),record('rec-b')],'rec-b');
 assert.deepEqual(validateCatalog(good,input(8)),good);
 const bad=[
  {...good,token:'leak'},
  {...good,schema:'onoes-mind-recall/v1'},
  {...good,source:'unknown'},
  {...good,requestId:''},
  {...good,observedAt:'not-a-time'},
  {...good,next_cursor:'rec-z'},
  {...good,next_cursor:123},
  catalogBody([],'rec-a'),
  {...good,records:[record('rec-a',{kind:'project_note'})]},
  {...good,records:[record('rec-a',{source_class:'operator'})]},
  {...good,records:[record('rec-a',{revision_id:0})]},
  {...good,records:[record('rec-a',{revision_id:'1'})]},
  {...good,records:[record('rec-a',{revision_id:2**53})]},
  {...good,records:[record('rec-a',{leak:'extra'})]},
  {...good,records:[record('rec-a',{record_id:'bad id'})]},
  {...good,records:[record('rec-a',{provenance:[{type:'fixture',ref:'fixture-ref'}]})]},
  {...good,records:[record('rec-a',{provenance:[{type:'fixture',ref:'fixture-ref',content_hash:'h',extra:'x'}]})]},
  {...good,records:[record('rec-a',{provenance:'not-an-array'})]},
 ];
 for(const body of bad)assert.throws(()=>validateCatalog(body,input(8)));
 assert.throws(()=>validateCatalog(catalogBody([record('rec-b'),record('rec-a')],'rec-a'),input(8)));
 assert.throws(()=>validateCatalog(catalogBody([record('rec-a'),record('rec-a')],'rec-a'),input(8)));
 assert.equal(validateCatalog(catalogBody([record('rec-a')],'rec-a'),input(1)).next_cursor,'rec-a');
 assert.equal(validateCatalog(catalogBody([record('rec-a')],null),input(8)).records.length,1);
 assert.throws(()=>validateCatalog(catalogBody([record('rec-a'),record('rec-b')],'rec-b'),input(1)),/Invalid handoff catalog response/);
 assert.throws(()=>validateCatalog(catalogBody([record('rec-b')],'rec-b'),input(8,'rec-b')));
 assert.throws(()=>validateCatalog(catalogBody([record('rec-a')],'rec-a'),input(8,'rec-b')));
});

test('catalog rejects records outside the exact expected scope with sanitized 503',async()=>{
 for(const scope of ['project/onoes-mind/private','project/other/shared','project/onoes-mind/shared-x']){
  let fetches=0;
  const client=clientWith(async()=>{fetches++;return jsonResponse(catalogBody([record('rec-a',{scope_id:scope})],'rec-a'));});
  await assert.rejects(client.catalog(input(4)),err=>err.status===503&&!String(err.message).includes(scope)&&!String(err.message).includes('synthetic'));
  assert.equal(fetches,1);
 }
});

test('catalog refusals for status, content-type, invalid UTF-8, oversize stream and bad JSON are sanitized with one fetch',async()=>{
 const invalidUtf8=Buffer.from(JSON.stringify(catalogBody([record('rec-a')],null)));
 invalidUtf8[invalidUtf8.indexOf(Buffer.from('±'))]=0xff;
 const cases=[
  ()=>new Response('private upstream error',{status:401,headers:{'Content-Type':'application/json'}}),
  ()=>new Response('private upstream error',{status:503,headers:{'Content-Type':'application/json'}}),
  ()=>new Response('{}',{status:200,headers:{'Content-Type':'text/plain'}}),
  ()=>new Response('not json',{status:200,headers:{'Content-Type':'application/json'}}),
  ()=>new Response(invalidUtf8,{status:200,headers:{'Content-Type':'application/json'}}),
  ()=>new Response('x'.repeat(65537),{status:200,headers:{'Content-Type':'application/json'}}),
  ()=>{throw Error('private upstream detail with synthetic-native-token');},
 ];
 for(const response of cases){
  let fetches=0;const client=clientWith(async(url,options)=>{fetches++;if(options.signal?.aborted)throw Error('aborted');return response();});
  await assert.rejects(client.catalog(input(4)),err=>err.status===503&&/handoff catalog unavailable or its response could not be verified\. No memory was written\./.test(err.message)&&!err.message.includes('synthetic')&&!err.message.includes('12345'));
  assert.equal(fetches,1);
 }
});

test('catalog aborts via the configured timeout and cancels the stream without retry',async()=>{
 let fetches=0,canceled=false;
 const client=createMindRecallClient({baseUrl:'http://127.0.0.1:12345/',token:'synthetic-native-token',expectedScope:SCOPE,timeoutMs:10,fetchImpl:async(url,options)=>{
  fetches++;
  return new Response(new ReadableStream({pull(){return new Promise((resolve,reject)=>{const check=()=>{if(options.signal.aborted){reject(new Error('aborted'));return;}setTimeout(check,5);};check();});}}),{headers:{'Content-Type':'application/json'}});
 }});
 await assert.rejects(client.catalog(input(4)),err=>err.status===503);
 assert.equal(fetches,1);
 assert.equal(canceled,false);
});

test('oversize catalog stream cleanup cancels the underlying reader after the bound trips',async()=>{
 let fetches=0,canceled=false;
 const payload=Buffer.from(JSON.stringify(catalogBody([record('rec-a')],null)));
 const oversized=Buffer.concat([payload,Buffer.alloc(70000-payload.length,97)]);
 assert.ok(oversized.length>65536);
 const client=clientWith(async()=>{
  fetches++;
  return new Response(new ReadableStream({
   start(controller){for(let offset=0;offset<oversized.length;offset+=4096)controller.enqueue(oversized.subarray(offset,Math.min(offset+4096,oversized.length)));},
   cancel(){canceled=true;}
  }),{headers:{'Content-Type':'application/json'}});
 });
 await assert.rejects(client.catalog(input(4)),err=>err.status===503&&!err.message.includes('Bound'));
 assert.equal(fetches,1);
 assert.equal(canceled,true);
});

test('strict cursor matching rejects trailing line terminators and Unicode line separators',async()=>{
 for(const after of ['rec-a\n','rec-a\r','rec-a\r\n','rec-a\u2028','rec-a\u2029','rec-a\u0085']){
  assert.throws(()=>catalogInput(input(8,after)),TaskError400());
  let fetches=0;
  const client=clientWith(async()=>{fetches++;return jsonResponse(catalogBody([record('rec-b')],'rec-b'));});
  await assert.rejects(client.catalog(input(8,after)),err=>err.status===400);
  assert.equal(fetches,0);
 }
 assert.throws(()=>validateCatalog(catalogBody([record('rec-a\n')],'rec-a\n'),input(8)),/Invalid handoff catalog record/);
 assert.throws(()=>validateCatalog(catalogBody([record('rec-a\u2028')],'rec-a\u2028'),input(8)),/Invalid handoff catalog record/);
 assert.throws(()=>validateCatalog(catalogBody([record('rec-a'),record('rec-b')],'rec-b\r\n'),input(8)),/Invalid handoff catalog/);
 assert.throws(()=>validateCatalog(catalogBody([record('rec-a'),record('rec-b')],'rec-b\u2029'),input(8)),/Invalid handoff catalog/);
 for(const after of ['rec-a','cursor-1','a/b:c.d_e-f','x'.repeat(256)])assert.deepEqual(catalogInput(input(8,after)),input(8,after));
});

test('catalog input errors surface as 400 without any fetch',async()=>{
 let fetches=0;const client=clientWith(async()=>{fetches++;return jsonResponse(catalogBody([],null));});
 for(const bad of [{limit:0,after:null},{limit:8,after:null,query:'inject'},{limit:8}])await assert.rejects(client.catalog(bad),err=>err.status===400);
 assert.equal(fetches,0);
});
