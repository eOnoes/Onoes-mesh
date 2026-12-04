// Explicit external-source qualification. No installed/live Mind store is used.
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {randomUUID} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {rm,readFile} from 'node:fs/promises';
import {startApp} from '../server.mjs';
import {handoffSummary} from '../public/mind-handoff-summary.mjs';

function bounded(promise,ms=8000){let timer;return Promise.race([promise,new Promise((_resolve,reject)=>{timer=setTimeout(()=>reject(Error('Owned fixture observation deadline')),ms);})]).finally(()=>clearTimeout(timer));}

test('actual BoundRecallLedger HTTP catalog through admitted Mesh preserves current handoffs and scope',{timeout:45000},async t=>{
 const source=process.env.MESH_CATALOG_MIND_SOURCE,python=process.env.MESH_CATALOG_TEST_PYTHON;
 assert.ok(source&&path.isAbsolute(source),'Set MESH_CATALOG_MIND_SOURCE to the explicitly reviewed Mind source checkout.');
 assert.ok(python&&path.isAbsolute(python),'Set MESH_CATALOG_TEST_PYTHON to the approved Python executable.');
 const helper=fileURLToPath(new URL('./mind-catalog-bound-fixture.py',import.meta.url));
 const root=fileURLToPath(new URL('../',import.meta.url));
 const env=Object.fromEntries(Object.entries(process.env).filter(([k])=>['SYSTEMROOT','WINDIR','PATH','TEMP','TMP','COMSPEC','PATHEXT'].includes(k.toUpperCase())));
 env.PYTHONIOENCODING='utf8';
 const child=spawn(python,['-I','-B',helper,source],{cwd:root,env,windowsHide:true,stdio:['pipe','pipe','pipe']});
 const exited=new Promise((resolve,reject)=>{child.once('error',reject);child.once('exit',(code,signal)=>resolve({code,signal}));});
 const lines=createInterface({input:child.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]();
 let stderr='',seq=0,app,retired=false;child.stderr.on('data',b=>{stderr=(stderr+b.toString('utf8')).slice(-4096);});
 const next=async()=>{const line=await bounded(lines.next());assert.equal(line.done,false,'Fixture ended before its bounded protocol reply');assert.ok(Buffer.byteLength(line.value)<=16384);const msg=JSON.parse(line.value);assert.notEqual(msg.kind,'error','Disposable fixture reported failure');return msg;};
 const rpc=async op=>{const id='request-'+(++seq);assert.ok(seq<=16);child.stdin.write(JSON.stringify({id,op})+'\n');const reply=await next();assert.equal(reply.kind,'reply');assert.equal(reply.id,id);assert.equal(reply.op,op);return reply;};
 const names=['MESH_STANDALONE','MESH_RELAY_MODE','MESH_MODEL_OBSERVATION','MESH_NEMOTRON_CONTROL','MESH_SIMPLE_FLOW','MESH_NIMS'];
 const original=Object.fromEntries(names.map(k=>[k,process.env[k]]));
 const dataDir='data/mind-bound-'+randomUUID();
 try{
  const ready=await next();assert.equal(ready.kind,'ready');assert.equal(ready.scope,'project/onoes-mind/shared');assert.equal(new URL(ready.baseUrl).hostname,'127.0.0.1');
  delete process.env.MESH_STANDALONE;process.env.MESH_RELAY_MODE='child';for(const k of names.slice(2))process.env[k]='0';
  app=await startApp({dataDir,relayEnabled:false,mindRecallOptions:{baseUrl:ready.baseUrl,token:ready.token,binding:{servicePrincipal:'mesh-recall',storeId:ready.storeId,environment:'synthetic',scopeId:ready.scope,reviewRef:'fixture:actual-bound-reader-not-live-approval'}}});
  const boot=await fetch(app.url+'/api/trial-session/bootstrap',{method:'POST',headers:{Origin:app.url,'Content-Type':'application/json'},body:'{}'});assert.equal(boot.status,201);const admission=await boot.json();
  const headers={Origin:app.url,'Content-Type':'application/json',Cookie:boot.headers.get('set-cookie').split(';')[0],'X-Trial-CSRF':admission.csrfToken};
  const read=(limit=8,after=null,h=headers)=>fetch(app.url+'/api/mind/handoffs',{method:'POST',headers:h,body:JSON.stringify({limit,after})});
  const digest=async()=>(await rpc('digest')).digest;
  const before=await digest();assert.match(before,/^[a-f0-9]{64}$/);
  let originalNims;
  await t.test('anonymous reads remain denied at Mesh',async()=>{assert.equal((await read(8,null,{'Content-Type':'application/json',Origin:app.url})).status,401);});
  await t.test('real catalog pages contain only admitted shared operator handoffs',async()=>{
   const a=await read(1);assert.equal(a.status,200);const first=await a.json();assert.equal(first.records.length,1);assert.equal(first.next_cursor,first.records[0].record_id);
   const b=await read(1,first.next_cursor);assert.equal(b.status,200);const second=await b.json();assert.equal(second.records.length,1);assert.equal(second.next_cursor,null);
   const rows=[...first.records,...second.records];assert.deepEqual(rows.map(r=>r.record_id),Object.values(ready.recordIds).sort());assert.ok(rows.every(r=>r.scope_id===ready.scope&&r.source_class==='agent_handoff'));
   const serialized=JSON.stringify(rows);assert.doesNotMatch(serialized,/PRIVATE-SENTINEL|PRIVATE-ECHO-SENTINEL|ORDINARY-SENTINEL|OTHER-SCOPE-SENTINEL/);
   const summaries=rows.map(handoffSummary);assert.ok(summaries.every(Boolean));assert.deepEqual(summaries.map(s=>s.author).sort(),['echo','nims']);assert.ok(summaries.every(s=>s.documentRevision===1));assert.ok(summaries.some(s=>s.recordRevision!==s.documentRevision));assert.ok(summaries.every(s=>s.provenance.length>0));originalNims=rows.find(r=>r.record_id===ready.recordIds.nims);
  });
  await t.test('parallel real reads are snapshots and do not write the ledger',async()=>{const replies=await Promise.all([read(),read(),read()]);for(const reply of replies){assert.equal(reply.status,200);assert.equal((await reply.json()).records.length,2);}assert.equal(await digest(),before);});
  await t.test('a committed corrected revision and its new provenance appear on the next Mesh read',async()=>{const changed=await rpc('correct');assert.ok(changed.revision_id>originalNims.revision_id);const reply=await read();assert.equal(reply.status,200);const body=await reply.json();const row=body.records.find(r=>r.record_id===ready.recordIds.nims);const summary=handoffSummary(row);assert.equal(summary.documentRevision,2);assert.equal(summary.recordRevision,changed.revision_id);assert.equal(summary.nextAction,'BOUND-FIXTURE-TWO');assert.ok(summary.provenance.some(p=>p.ref==='fixture:corrected'));assert.doesNotMatch(JSON.stringify(body),/BOUND-FIXTURE-ONE/);});
  await t.test('purged-state records disappear from the next catalog read',async()=>{assert.equal((await rpc('purge')).status,'purged');const reply=await read();assert.equal(reply.status,200);const body=await reply.json();assert.deepEqual(body.records.map(r=>r.record_id),[ready.recordIds.echo]);});
  await t.test('revoked reader identity is rejected through Mesh without leaking records or credentials',async()=>{assert.equal((await rpc('revoke')).status,'revoked');const reply=await read();assert.equal(reply.status,503);const body=await reply.text();assert.match(body,/unavailable/);assert.doesNotMatch(body,/mesh-synthetic-token|BOUND-FIXTURE|ECHO-FIXTURE|PRIVATE/);});
  await t.test('the owned reader process closes and deletes only its disposable ledger',async()=>{assert.equal((await rpc('close')).status,'closed');const result=await next();assert.deepEqual(result,{kind:'retired',closed:true,tempRemoved:true});const end=await bounded(exited);assert.equal(end.code,0);assert.equal(end.signal,null);retired=true;});
  assert.equal(stderr,'');
 }finally{
  await app?.close();
  if(!retired&&child.exitCode===null&&child.signalCode===null){child.stdin.end();try{await bounded(exited,2500);}catch{child.kill();await bounded(exited,2500);}}
  for(const k of names){if(original[k]===undefined)delete process.env[k];else process.env[k]=original[k];}
  const target=path.resolve(root,dataDir);assert.equal(path.dirname(target),path.resolve(root,'data'));assert.ok(path.basename(target).startsWith('mind-bound-'));await rm(target,{recursive:true,force:true});
 }
});
