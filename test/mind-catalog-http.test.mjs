import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import path from 'node:path';
import {mkdtemp,mkdir,rm} from 'node:fs/promises';
import {startApp} from '../server.mjs';
const scope='project/onoes-mind/shared',schema='onoes-mind-handoff-catalog/v1';
const headersFor=async app=>{const r=await fetch(app.url+'/api/trial-session/bootstrap',{method:'POST',headers:{Origin:app.url,'Content-Type':'application/json'},body:'{}'});assert.equal(r.status,201);const body=await r.json();return {Origin:app.url,'Content-Type':'application/json',Cookie:r.headers.get('set-cookie').split(';')[0],'X-Trial-CSRF':body.csrfToken};};

test('admitted Mesh catalog route preserves session, CSRF, scope and read-only boundaries',async t=>{
 const previousStandalone=process.env.MESH_STANDALONE;process.env.MESH_STANDALONE='1';
 const dataRoot=path.resolve('data');await mkdir(dataRoot,{recursive:true});
 const folder=await mkdtemp(path.join(dataRoot,'catalog-http-'));
 const owned=[folder,folder+'-native',folder+'-disabled'];
 const dataDir=index=>'data/'+path.basename(owned[index]);
 let app,disabled,calls=0,mode='valid';const seen=[];
 const row=id=>({record_id:id,scope_id:mode==='private'?'agent/echo/private':scope,kind:'project_fact',project_id:'onoes-mesh',payload_hash:'a'.repeat(64),revision_id:34,claim:JSON.stringify({schema:'onoes-handoff/v1',author:'nims',project_id:'onoes-mesh',handoff_id:'nims/fixture',revision:166,next_action:'Continue library checks'}),source_class:'agent_handoff',observed_at:null,provenance:[{type:'fixture',ref:'fixture:no-live-data',content_hash:'b'.repeat(64)}]});
 const upstream=http.createServer(async(req,res)=>{
  calls++;let body='';for await(const chunk of req)body+=chunk;seen.push({method:req.method,path:req.url,auth:req.headers.authorization,body:JSON.parse(body)});
  if(mode==='unavailable'){res.writeHead(503,{'Content-Type':'application/json'});res.end('{"error":"PRIVATE-UPSTREAM-SENTINEL"}');return;}
  const after=JSON.parse(body).after;const records=after===null?[row('handoff-01')]:[row('handoff-02')];
  res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify({schema,requestId:'synthetic-page',source:'canonical_ledger',observedAt:'2026-12-04T20:00:00Z',records,next_cursor:after===null?'handoff-01':null}));
 });
 try{
  await new Promise((resolve,reject)=>{upstream.once('error',reject);upstream.listen(0,'127.0.0.1',resolve);});
  app=await startApp({dataDir:dataDir(0),relayEnabled:false,mindRecallTestOptions:{source:'disposable_fixture',baseUrl:'http://127.0.0.1:'+upstream.address().port+'/',token:'synthetic-test-token'}});
  const headers=await headersFor(app),url=app.url+'/api/mind/handoffs';
  const call=(body={limit:1,after:null},h=headers,method='POST')=>fetch(url,{method,headers:h,...(method==='GET'?{}:{body:JSON.stringify(body)})});
  await t.test('anonymous reads never reach the upstream',async()=>{const before=calls;assert.equal((await call(undefined,{'Content-Type':'application/json',Origin:app.url})).status,401);assert.equal(calls,before);});
  await t.test('missing CSRF is denied before reading',async()=>{const h={...headers};delete h['X-Trial-CSRF'];const before=calls;assert.equal((await call(undefined,h)).status,403);assert.equal(calls,before);});
  await t.test('wrong origin is denied before reading',async()=>{const before=calls;assert.equal((await call(undefined,{...headers,Origin:'http://example.invalid'})).status,403);assert.equal(calls,before);});
  await t.test('GET is not an enumeration route',async()=>{const before=calls;assert.equal((await call(undefined,headers,'GET')).status,405);assert.equal(calls,before);});
  await t.test('caller cannot inject scope, endpoint, identity or credential',async()=>{const before=calls;for(const extra of [{scope},{baseUrl:'http://example.invalid/'},{principal:'operator'},{token:'caller'}])assert.equal((await call({limit:1,after:null,...extra})).status,400);assert.equal(calls,before);});
  await t.test('two pages retain provenance and independent revision fields',async()=>{
   const first=await call();assert.equal(first.status,200);const a=await first.json();assert.equal(a.next_cursor,'handoff-01');assert.equal(a.records[0].revision_id,34);assert.equal(JSON.parse(a.records[0].claim).revision,166);assert.equal(a.records[0].provenance[0].ref,'fixture:no-live-data');
   const second=await call({limit:1,after:a.next_cursor});assert.equal(second.status,200);const b=await second.json();assert.equal(b.records[0].record_id,'handoff-02');assert.equal(b.next_cursor,null);
   assert.equal(seen.length,2);assert.ok(seen.every(r=>r.path==='/v1/handoffs'&&r.method==='POST'&&r.auth==='Bearer synthetic-test-token'));assert.deepEqual(seen[1].body,{schema,limit:1,after:'handoff-01'});
  });
  await t.test('scope checks remain on the reviewed native client',async()=>{
   // Standalone fixture deliberately has no expectedScope; qualify native-config route separately.
   const options={baseUrl:'http://127.0.0.1:'+upstream.address().port+'/',token:'synthetic-test-token',binding:{servicePrincipal:'mesh-recall',storeId:'00000000-0000-4000-8000-000000000001',environment:'synthetic',scopeId:scope,reviewRef:'fixture:not-live-approval'}};
   const previous=process.env.MESH_STANDALONE;delete process.env.MESH_STANDALONE;let native;
   try{native=await startApp({dataDir:dataDir(1),relayEnabled:false,mindRecallOptions:options});const h=await headersFor(native);mode='private';const r=await fetch(native.url+'/api/mind/handoffs',{method:'POST',headers:h,body:JSON.stringify({limit:1,after:null})});assert.equal(r.status,503);assert.doesNotMatch(await r.text(),/agent\/echo|synthetic-test-token|fixture:no-live-data/);}
   finally{mode='valid';await native?.close();if(previous===undefined)delete process.env.MESH_STANDALONE;else process.env.MESH_STANDALONE=previous;}
  });
  await t.test('upstream outage is sanitized and explicit retry recovers',async()=>{mode='unavailable';const before=calls;const r=await call();assert.equal(r.status,503);assert.doesNotMatch(await r.text(),/PRIVATE-UPSTREAM-SENTINEL|synthetic-test-token/);assert.equal(calls,before+1);mode='valid';assert.equal((await call()).status,200);});
  await t.test('unconfigured reader reports unavailable without network',async()=>{disabled=await startApp({dataDir:dataDir(2),relayEnabled:false});const h=await headersFor(disabled),before=calls;const r=await fetch(disabled.url+'/api/mind/handoffs',{method:'POST',headers:h,body:JSON.stringify({limit:1,after:null})});assert.equal(r.status,503);assert.equal(calls,before);});
 }finally{
  await app?.close();await disabled?.close();upstream.closeAllConnections();await new Promise(resolve=>upstream.close(resolve));
  if(previousStandalone===undefined)delete process.env.MESH_STANDALONE;else process.env.MESH_STANDALONE=previousStandalone;
  for(const item of owned){const resolved=path.resolve(item);assert.equal(path.dirname(resolved),dataRoot);assert.ok(path.basename(resolved).startsWith('catalog-http-'));await rm(resolved,{recursive:true,force:true});}
 }
});
