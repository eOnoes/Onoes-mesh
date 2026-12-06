// Exercise the actual browser API transport, with no network or model requests.
import {readFile,writeFile} from 'node:fs/promises';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import test from 'node:test';
const file=process.argv[2]??fileURLToPath(new URL('../public/app.js',import.meta.url));
const proofFile=process.argv[3];
const source=await readFile(file,'utf8');
const start=source.indexOf('class SessionAuthorizationError extends Error {}');
const end=source.indexOf('\nfunction selectTask(',start);
assert.ok(start>=0&&end>start,'actual transport source boundary');
const code=source.slice(start,end);
const message='/relay/api/agents/echo/message';
const records=[];
function fixture({scenario='lost',health='healthy',proof=true,online=true,locked=false,suspended=false}={}){
 const calls=[],timers=[],clears=[];let releaseHealth;
 let ctx;
 const response=(status,body)=>({status,ok:status>=200&&status<300,headers:{get:()=>null},text:async()=>JSON.stringify(body)});
 const context={AbortController,TypeError,Error,Date,URL,console,
  navigator:{onLine:online},clears,calls,timers,
  setTimeout(fn,ms){const t={fn,ms};timers.push(t);return t;},clearTimeout(){},
  fetch:async(route,options)=>{
   calls.push({route,method:options.method??'GET'});
   if(route==='/api/health'){
    if(health==='held')await new Promise(resolve=>{releaseHealth=resolve;});
    if(health==='different-context')vm.runInContext('generation++;demo={csrfToken:"replacement"}',ctx);
    if(health==='offline'||(health==='slow'&&timers.at(-1).ms<3500))throw Object.assign(new TypeError('fixture unreachable'),{name:'AbortError'});
    return response(health==='unauthorized'?403:200,{state:'ok'});
   }
   if(scenario==='delayed-read'&&timers.at(-1).ms>=3500)return response(200,{ok:true});
   if(scenario==='denied')return response(403,{});
   if(scenario==='delayed-ack'&&timers.at(-1).ms>=8000)return response(200,{ok:true});
   throw Object.assign(new Error('fixture response lost'),{name:'AbortError'});
  }};
 ctx=vm.createContext(context);
 vm.runInContext(`let generation=0,demo={csrfToken:'test-csrf'},admitted=true,lifecycleSuspended=${suspended},workspaceLocked=${locked},proof=${proof};
 function proofAvailable(){return proof}
 function currentDemo(d,g){return admitted&&d===demo&&g===generation}
 function clearPrivate(reason){clears.push(reason);admitted=false;generation++;}
 let staleSelection=false;function controls(){}
 `+code,ctx);
 const send=(route=message,method='POST')=>vm.runInContext(`api(${JSON.stringify(route)},{method:${JSON.stringify(method)},body:'{}'})`,ctx);
 return {send,calls,timers,clears,admitted:()=>vm.runInContext('admitted',ctx),evaluate:s=>vm.runInContext(s,ctx),releaseHealth:()=>releaseHealth()};
}
async function check(name,fn){await test(name,async()=>{try{await fn();records.push({name,passed:true});}catch(e){records.push({name,passed:false,error:String(e.message).slice(0,210)});throw e;}});}
await check('ordinary Echo acknowledgement delayed eight seconds remains accepted',async()=>{
 const f=fixture({scenario:'delayed-ack'});assert.equal((await f.send()).ok,true);assert.equal(f.admitted(),true);assert.equal(f.clears.length,0);assert.equal(f.calls.length,1);assert.ok(f.timers[0].ms>20000&&f.timers[0].ms<=30000);
});
await check('lost Echo acknowledgement preserves healthy session and never resends',async()=>{
 const f=fixture();await assert.rejects(f.send(),/acknowledg|outcome|receipt|confirm|unknown/i);assert.equal(f.admitted(),true);assert.equal(f.clears.length,0);assert.deepEqual(f.calls.map(c=>c.route),[message,'/api/health']);
});
await check('actual authorization rejection still clears access without health workaround',async()=>{
 const f=fixture({scenario:'denied'});await assert.rejects(f.send());assert.equal(f.admitted(),false);assert.equal(f.clears.length,1);assert.equal(f.calls.length,1);
});
await check('unreachable Mesh still locks access and never replays a send',async()=>{
 const f=fixture({health:'offline'});await assert.rejects(f.send());assert.equal(f.admitted(),false);assert.equal(f.calls.filter(c=>c.route===message).length,1);
});
await check('stale completion never clears a replacement context',async()=>{
 const f=fixture({health:'different-context'});await assert.rejects(f.send());assert.equal(f.admitted(),true);assert.equal(f.clears.length,0);
});
await check('native Nims and Workroom mutations retain original failure behavior',async()=>{
 for(const route of ['/api/relay/codex/send','/api/workroom/card/message','/relay/api/agents/echo/message?other=1']){
  const f=fixture();await assert.rejects(f.send(route));assert.equal(f.admitted(),false,route);assert.equal(f.calls.length,1,route);assert.equal(f.timers[0].ms,route.startsWith('/api/workroom/')?15000:2500,route);
 }
});
await check('offline, locked or suspended state cannot obtain a health exception',async()=>{
 for(const options of [{online:false},{locked:true},{suspended:true}]){
  const f=fixture(options);await assert.rejects(f.send());assert.equal(f.calls.some(c=>c.route==='/api/health'),false);
 }
});
await check('healthy read timeout behavior remains available',async()=>{
 const f=fixture();await assert.rejects(f.send('/api/relay/native/api/agents','GET'),/Read unavailable/);assert.equal(f.admitted(),true);assert.deepEqual(f.calls.map(c=>c.route),['/api/relay/native/api/agents','/api/health']);
});
await check('slow mobile observational reads use a bounded 12 second window',async()=>{
 for(const [route,method]of [['/api/relay/native/api/agents','GET'],['/relay/api/agents/echo/sessions','GET'],['/relay/api/agents/echo/sessions/private-session/messages?limit=10','GET'],['/api/relay/codex/catalog','POST']]){
  const f=fixture({scenario:'delayed-read',health:'slow'});assert.equal((await f.send(route,method)).ok,true,route);assert.equal(f.timers[0].ms,12000,route);assert.equal(f.admitted(),true);assert.equal(f.calls.length,1);
 }
});
await check('slow authenticated health probe retains valid session after a read timeout',async()=>{
 const f=fixture({health:'slow'});await assert.rejects(f.send('/api/relay/native/api/agents','GET'),/Read unavailable/);assert.equal(f.admitted(),true);assert.equal(f.timers[1].ms,8000);assert.equal(f.calls.length,2);
});
await check('health stays outside the exception whitelist and never recurses',async()=>{
 const f=fixture();await f.send('/api/health','GET');assert.equal(f.timers[0].ms,8000);assert.equal(f.calls.length,1);
});
await check('failure notice names only a generic operation, not private session identity',async()=>{
 for(const options of [{health:'offline'},{locked:true}]){
  const f=fixture(options);await assert.rejects(f.send('/relay/api/agents/echo/sessions/private-session/messages?limit=10','GET'));assert.equal(f.admitted(),false);assert.match(f.clears.join(' '),/chat history|checking the connection/i);assert.doesNotMatch(f.clears.join(' '),/private-session|\/relay\//);
 }
});
await check('workspace navigation updates the title with a validated workspace',async()=>{
 const a=source.indexOf('function activate('),b=source.indexOf('\nfor (const tab of tabs)',a);assert.ok(a>=0&&b>a);
 const tab=id=>({getAttribute:k=>k==='aria-controls'?'panel-'+id:null,setAttribute(){},focus(){this.focused=true}});
 const relay=tab('relay'),mind=tab('mind'),tabs=[relay,mind];const ctx=vm.createContext({tabs,$:()=>({hidden:false}),document:{title:'Onoes-Mesh'},window:{location:{hash:''},history:{state:null,replaceState(){}}}});
 vm.runInContext(source.slice(a,b),ctx);ctx.target=relay;vm.runInContext('activate(target)',ctx);assert.equal(ctx.document.title,'Onoes-Mesh / Relay');ctx.target=mind;vm.runInContext('activate(target,true)',ctx);assert.equal(ctx.document.title,'Onoes-Mesh / Mind');assert.equal(mind.focused,true);
});
await check('concurrent read timeouts coalesce one exact-session health request',async()=>{
 const f=fixture({health:'held'});const a=f.send('/api/relay/native/api/agents','GET');const b=f.send('/api/relay/codex/status','GET');const handled=Promise.allSettled([a,b]);await new Promise(setImmediate);assert.equal(f.calls.filter(c=>c.route==='/api/health').length,1);f.releaseHealth();const answers=await handled;assert.ok(answers.every(x=>x.status==='rejected'&&/Read unavailable/.test(x.reason.message)));assert.equal(f.admitted(),true);
});
await check('late health success cannot revive cleared admission',async()=>{
 const f=fixture({health:'held'});const result=f.send('/api/relay/native/api/agents','GET').catch(e=>e);await new Promise(setImmediate);f.evaluate('admitted=false;generation++;demo=undefined');f.releaseHealth();await result;assert.equal(f.admitted(),false);assert.equal(f.clears.length,0);
});
await check('revoked proof during a health request cannot preserve admission',async()=>{
 const f=fixture({health:'held'});const result=f.send('/api/relay/native/api/agents','GET').catch(e=>e);await new Promise(setImmediate);f.evaluate('proof=false');f.releaseHealth();await result;assert.equal(f.admitted(),false);assert.equal(f.clears.length,1);
});
await check('health authorization denial locks instead of granting a read exception',async()=>{
 const f=fixture({health:'unauthorized'});await assert.rejects(f.send('/api/relay/native/api/agents','GET'));assert.equal(f.admitted(),false);assert.equal(f.calls.length,2);assert.equal(f.clears.length,1);
});
for(const [route,method,deadline] of [['/api/mind/status','GET',12000],['/api/mind/handoffs','POST',12000],['/api/mind/recall','POST',6500]]){
 await check('delayed-read success '+route,async()=>{
  const f=fixture({scenario:'delayed-read'});
  await f.send(route,method);
  assert.equal(f.calls.length,1);
  assert.equal(f.calls[0].route,route);
  assert.equal(f.calls[0].method,method);
  assert.equal(f.clears.length,0);
  assert(f.timers.some(t=>t.ms===deadline));
  assert(f.admitted());
 });
 await check('lost read+healthy probe '+route,async()=>{
  const f=fixture({scenario:'lost',health:'healthy'});
  await assert.rejects(f.send(route,method),/Read unavailable/);
  assert.equal(f.calls.length,2);
  assert.equal(f.calls[0].route,route);
  assert.equal(f.calls[0].method,method);
  assert.equal(f.calls[1].route,'/api/health');
  assert.equal(f.calls[1].method,'GET');
  assert.equal(f.clears.length,0);
  assert(f.admitted());
 });
 await check('denied403 clears '+route,async()=>{
  const f=fixture({scenario:'denied'});
  await assert.rejects(f.send(route,method));
  assert.equal(f.calls.length,1);
  assert.equal(f.calls[0].route,route);
  assert.equal(f.clears.length,1);
  assert(!f.admitted());
 });
 await check('timeout+health unauthorized '+route,async()=>{
  const f=fixture({scenario:'lost',health:'unauthorized'});
  await assert.rejects(f.send(route,method));
  assert.equal(f.calls.length,2);
  assert.equal(f.calls[0].route,route);
  assert.equal(f.calls[1].route,'/api/health');
  assert.equal(f.clears.length,1);
  assert(!f.admitted());
 });
}
await check('strict exclusion mind variants',async()=>{
 for(const [r,m] of [
    ['/api/mind/status?foo=1','GET'],
    ['/api/mind/status/','GET'],
    ['/api/mind/status/extra','GET'],
    ['/api/mind/status','POST'],
    ['/api/mind/handoffs?x=1','POST'],
    ['/api/mind/handoffs/','POST'],
    ['/api/mind/handoffs/extra','POST'],
    ['/api/mind/handoffs','GET'],
    ['/api/mind/recall?x=1','POST'],
    ['/api/mind/recall/','POST'],
    ['/api/mind/recall/extra','POST'],
    ['/api/mind/recall','GET'],
    ['/api/mind/remember','POST'],
    ['/api/mind/correct','POST'],
  ]){
  const f=fixture({scenario:'lost',health:'healthy'});
  await assert.rejects(f.send(r,m));
  assert.equal(f.calls.length,1);
  assert.equal(f.calls[0].route,r);
  assert.equal(f.clears.length,1);
  assert(!f.admitted());
 }
});

await check('relay local-worker delayed-read GET succeeds',async()=>{
 const f=fixture({scenario:'delayed-read'});
 await f.send('/api/relay/local-worker','GET');
 assert.strictEqual(f.timers[0].ms,12000);
 assert.strictEqual(f.calls.length,1);
 assert.strictEqual(f.calls[0].route,'/api/relay/local-worker');
 assert.strictEqual(f.calls[0].method,'GET');
 assert.strictEqual(f.admitted(),true);
 assert.strictEqual(f.clears.length,0);
});

await check('relay local-worker lost read + healthy health probe',async()=>{
 const f=fixture({scenario:'lost',health:'healthy'});
 await assert.rejects(f.send('/api/relay/local-worker','GET'),/Read unavailable/);
 assert.strictEqual(f.calls.length,2);
 assert.strictEqual(f.calls[0].route,'/api/relay/local-worker');
 assert.strictEqual(f.calls[0].method,'GET');
 assert.strictEqual(f.calls[1].route,'/api/health');
 assert.strictEqual(f.calls[1].method,'GET');
 assert.strictEqual(f.admitted(),true);
 assert.strictEqual(f.clears.length,0);
});

await check('relay local-worker denied 403 rejects and clears',async()=>{
 const f=fixture({scenario:'denied'});
 await assert.rejects(f.send('/api/relay/local-worker','GET'));
 assert.strictEqual(f.calls.length,1);
 assert.strictEqual(f.admitted(),false);
 assert.strictEqual(f.clears.length,1);
});

await check('relay local-worker lost read + health unauthorized rejects and clears',async()=>{
 const f=fixture({scenario:'lost',health:'unauthorized'});
 await assert.rejects(f.send('/api/relay/local-worker','GET'));
 assert.strictEqual(f.calls.length,2);
 assert.strictEqual(f.admitted(),false);
 assert.strictEqual(f.clears.length,1);
});

await check('relay local-worker strict exclusion: query, slash, segment, other methods',async()=>{
 for(const [route,method] of [
  ['/api/relay/local-worker?foo=1','GET'],
  ['/api/relay/local-worker/','GET'],
  ['/api/relay/local-worker/extra','GET'],
  ['/api/relay/local-worker','POST'],
  ['/api/relay/local-worker','PUT'],
  ['/api/relay/local-worker','DELETE']
 ]){
  const f=fixture({scenario:'lost'});
  await assert.rejects(f.send(route,method));
  assert.strictEqual(f.calls.length,1);
  assert.strictEqual(f.admitted(),false);
  assert.strictEqual(f.clears.length,1);
 }
});


const proof={passed:records.every(r=>r.passed),tests:records,source:path.resolve(file),networkCalls:0,modelMessages:0};
if(proofFile)await writeFile(proofFile,JSON.stringify(proof,null,2),{flag:'wx'});
console.log(JSON.stringify(proof));if(!proof.passed)process.exitCode=1;
