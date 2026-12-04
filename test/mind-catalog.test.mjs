import test from 'node:test';
import assert from 'node:assert/strict';
import {catalogInput,validateCatalog,createMindRecallClient} from '../lib/mind-recall.mjs';
const scope='project/onoes-mind/shared';
const schema='onoes-mind-handoff-catalog/v1';
const record=(id='record-01')=>({record_id:id,scope_id:scope,kind:'project_fact',project_id:'onoes-mesh',payload_hash:'a'.repeat(64),revision_id:12,claim:'{"schema":"onoes-handoff/v1"}',source_class:'agent_handoff',observed_at:null,provenance:[{type:'handoff',ref:'fixture:summary',content_hash:'b'.repeat(64)}]});
const page=(records=[record()],next_cursor=null)=>({schema,requestId:'fixture-page',source:'canonical_ledger',observedAt:'2026-12-04T20:00:00Z',records,next_cursor});
const input={limit:8,after:null};
const opts={baseUrl:'http://127.0.0.1:12345/',token:'synthetic-catalog-token',expectedScope:scope};
const response=body=>new Response(JSON.stringify(body),{headers:{'Content-Type':'application/json; charset=utf-8'}});
const client=fetchImpl=>createMindRecallClient({...opts,fetchImpl});

test('catalog input is exact, bounded and cannot choose scope, credentials or upstream',()=>{
 assert.equal(catalogInput(input),input);
 for(const body of [null,[],{}, {limit:8}, {...input,scope}, {...input,token:'caller'}, {...input,baseUrl:'http://example.com'}, {...input,limit:true}, {...input,limit:0}, {...input,limit:21}, {...input,after:''}, {...input,after:'a\n'}, {...input,after:'a b'}, {...input,after:'é'}, {...input,after:'a'.repeat(257)}]) assert.throws(()=>catalogInput(body),e=>e.status===400);
 assert.deepEqual(catalogInput({limit:1,after:'a0_.:/-'}),{limit:1,after:'a0_.:/-'});
});
test('catalog valid page retains separate record revision and immutable input',()=>{
 const body=page();const before=structuredClone(body);assert.equal(validateCatalog(body,8),body);assert.deepEqual(body,before);assert.equal(body.records[0].revision_id,12);
 assert.deepEqual(validateCatalog(page([],null),1),page([],null));
});
test('catalog rejects unexpected envelope fields and malformed metadata',()=>{
 for(const delta of [{schema:'wrong'},{source:'fixture'},{requestId:' '},{requestId:'x'.repeat(101)},{observedAt:'never'},{records:{}},{records:[record(),record('record-02')]}])assert.throws(()=>validateCatalog({...page(),...delta},1));
 assert.throws(()=>validateCatalog({...page(),token:'synthetic'},8));
});
test('record identifiers reject trailing newline and every invalid cursor',()=>{
 for(const id of ['record-01\n','record-01\r','record-01 ','é','a'.repeat(257),''])assert.throws(()=>validateCatalog(page([record(id)]),8));
});
test('catalog rejects duplicated, backward and unsorted record identifiers',()=>{
 for(const rows of [[record(),record()],[record('z'),record('a')]])assert.throws(()=>validateCatalog(page(rows),8));
 for(const after of ['record-01','record-02'])assert.throws(()=>validateCatalog(page(),8,after));
 assert.equal(validateCatalog(page([record('record-02')]),8,'record-01').records.length,1);
});
test('next cursor must belong to the final returned record',()=>{
 for(const body of [page([],'x'),page([record()],'other'),page([record()],42)])assert.throws(()=>validateCatalog(body,8));
 assert.equal(validateCatalog(page([record()],'record-01'),8).next_cursor,'record-01');
});
test('catalog rows and provenance have strict bounded schemas',()=>{
 const invalid=[{kind:'identity'},{source_class:'raw_chat'},{revision_id:0},{revision_id:1.5},{revision_id:Number.MAX_SAFE_INTEGER+1},{project_id:' '},{scope_id:''},{payload_hash:' '},{claim:''},{claim:'😀'.repeat(8193)},{observed_at:'invalid'},{provenance:[{type:'x',ref:'x',content_hash:'x',extra:true}]},{provenance:[{type:'x'.repeat(4097),ref:'x',content_hash:'x'}]},{provenance:Array(101).fill({type:'',ref:'',content_hash:''})}];
 for(const delta of invalid)assert.throws(()=>validateCatalog(page([{...record(),...delta}]),8));
 assert.throws(()=>validateCatalog(page([{...record(),extra:'x'}]),8));
});
test('client uses only fixed read contract and server-held credential',async()=>{
 let call;const c=client(async(url,options)=>{call={url:String(url),options};return response(page());});
 assert.equal((await c.catalog(input)).records.length,1);
 assert.equal(call.url,'http://127.0.0.1:12345/v1/handoffs');assert.equal(call.options.method,'POST');assert.equal(call.options.redirect,'error');assert.equal(call.options.cache,'no-store');
 assert.equal(call.options.headers.Authorization,'Bearer synthetic-catalog-token');assert.deepEqual(JSON.parse(call.options.body),{schema,...input});assert.equal(call.options.signal.aborted,true);
});
test('bad catalog input is rejected before sending',async()=>{
 let calls=0;const c=client(async()=>{calls++;return response(page());});await assert.rejects(c.catalog({...input,scope:'agent/echo/private'}));assert.equal(calls,0);
});
test('scope mismatch fails closed without leaking record or token',async()=>{
 const c=client(async()=>response(page([{...record(),scope_id:'agent/echo/private',claim:'PRIVATE-SENTINEL'}])));
 await assert.rejects(c.catalog(input),e=>e.status===503&&!/PRIVATE-SENTINEL|agent\/echo|synthetic-catalog-token/.test(e.message));
});
test('upstream errors and malformed media, JSON and shape are sanitized',async()=>{
 for(const make of [()=>new Response('SECRET-ERROR',{status:401}),()=>new Response('SECRET-ERROR',{status:503}),()=>new Response('{}',{headers:{'Content-Type':'text/html'}}),()=>new Response('{invalid',{headers:{'Content-Type':'application/json'}}),()=>response({...page(),token:'SECRET-ERROR'})]){
  await assert.rejects(client(async()=>make()).catalog(input),e=>e.status===503&&/No memory was written/.test(e.message)&&!e.message.includes('SECRET-ERROR'));
 }
});
test('wire size bounded to 65536 bytes and malformed UTF8 is refused',async()=>{
 for(const bytes of [new Uint8Array(65537),new Uint8Array([0xff])])await assert.rejects(client(async()=>new Response(bytes,{headers:{'Content-Type':'application/json'}})).catalog(input),e=>e.status===503);
});
test('catalog Unicode survives fatal UTF8 decoding',async()=>{
 const body=page([{...record(),claim:'±0.2 mm at 21 °C'}]);assert.equal((await client(async()=>response(body)).catalog(input)).records[0].claim,body.records[0].claim);
});
test('oversized streaming response cancels reader and aborts request',async()=>{
 let cancelled=false,signal;const c=client(async(_url,options)=>{signal=options.signal;return {status:200,headers:new Headers({'Content-Type':'application/json'}),body:new ReadableStream({pull(controller){controller.enqueue(new Uint8Array(65537));},cancel(){cancelled=true;}})};});
 await assert.rejects(c.catalog(input));assert.equal(cancelled,true);assert.equal(signal.aborted,true);
});
test('timeout aborts an upstream wait without retry',async()=>{
 let count=0;const c=createMindRecallClient({...opts,timeoutMs:15,fetchImpl:async(_url,{signal})=>{count++;return new Promise((_resolve,reject)=>signal.addEventListener('abort',()=>reject(new Error('SENSITIVE upstream')),{once:true}));}});
 await assert.rejects(c.catalog(input),e=>e.status===503&&!e.message.includes('SENSITIVE'));assert.equal(count,1);
});
