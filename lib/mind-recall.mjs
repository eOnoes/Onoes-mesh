import {TaskError} from './task-store.mjs';
const SCHEMA='onoes-mind-recall/v1';
const CATALOG_SCHEMA='onoes-mind-handoff-catalog/v1';
const CURSOR=/^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,255}(?![\s\S])/;
const cursorOk=(value)=>typeof value==='string'&&CURSOR.test(value);
function exact(value, keys) {
 if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
 return Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}
const string=(value,max=32768)=>typeof value==='string'&&value.length<=max;
export function recallInput(body){
 if(!exact(body,['query','limit'])||!string(body.query,512)||!body.query.trim()||!Number.isInteger(body.limit)||body.limit<1||body.limit>20)throw new TaskError(400,'Enter a memory query of 1–512 characters and a result limit of 1–20.');
 return body;
}
export function validateRecall(body,limit){
 if(!exact(body,['schema','requestId','source','observedAt','records'])||body.schema!==SCHEMA||body.source!=='canonical_ledger'||!string(body.requestId,100)||!body.requestId||!string(body.observedAt,100)||!Number.isFinite(Date.parse(body.observedAt))||!Array.isArray(body.records)||body.records.length>limit)throw Error('Invalid recall response');
 for(const r of body.records){
  if(!exact(r,['record_id','scope_id','kind','project_id','payload_hash','claim','source_class','observed_at','provenance'])||!['record_id','scope_id','kind','project_id','payload_hash','claim','source_class'].every(k=>string(r[k]))||(r.observed_at!==null&&!string(r.observed_at,100))||!Array.isArray(r.provenance)||r.provenance.length>100)throw Error('Invalid recall record');
  if(!r.provenance.every(p=>exact(p,['type','ref','content_hash'])&&['type','ref','content_hash'].every(k=>string(p[k]))))throw Error('Invalid recall provenance');
 }
 return body;
}
export function catalogInput(input){
 if(!exact(input,['limit','after'])||!Number.isInteger(input.limit)||input.limit<1||input.limit>20||!(input.after===null||cursorOk(input.after)))throw new TaskError(400,'Enter a handoff catalog limit of 1–20 and a valid continuation cursor.');
 return input;
}
export function validateCatalog(body,input){
 catalogInput(input);
 if(!exact(body,['schema','requestId','source','observedAt','records','next_cursor'])||body.schema!==CATALOG_SCHEMA||body.source!=='canonical_ledger'||!string(body.requestId,100)||!body.requestId||!string(body.observedAt,100)||!Number.isFinite(Date.parse(body.observedAt))||!Array.isArray(body.records)||body.records.length>input.limit)throw Error('Invalid handoff catalog response');
 let previous=null;
 for(const r of body.records){
  if(!exact(r,['record_id','scope_id','kind','project_id','payload_hash','revision_id','claim','source_class','observed_at','provenance'])||!['record_id','scope_id','kind','project_id','payload_hash','claim','source_class'].every(k=>string(r[k]))||!(r.observed_at===null||string(r.observed_at,100))||!Array.isArray(r.provenance)||r.provenance.length>100)throw Error('Invalid handoff catalog record');
  if(!r.provenance.every(p=>exact(p,['type','ref','content_hash'])&&['type','ref','content_hash'].every(k=>string(p[k]))))throw Error('Invalid handoff catalog provenance');
  if(!cursorOk(r.record_id)||r.kind!=='project_fact'||r.source_class!=='agent_handoff'||!Number.isSafeInteger(r.revision_id)||r.revision_id<1)throw Error('Invalid handoff catalog record');
  if(previous!==null&&!(r.record_id>previous))throw Error('Invalid handoff catalog ordering');
  if(input.after!==null&&!(r.record_id>input.after))throw Error('Invalid handoff catalog cursor');
  previous=r.record_id;
 }
 if(!(body.next_cursor===null||(body.records.length>0&&cursorOk(body.next_cursor)&&body.next_cursor===body.records[body.records.length-1].record_id)))throw Error('Invalid handoff catalog cursor');
 return body;
}
export function createMindRecallClient({baseUrl,token,fetchImpl=fetch,timeoutMs=4000,expectedScope}){
 const url=new URL(baseUrl);
 if(url.protocol!=='http:'||url.hostname!=='127.0.0.1'||!url.port||url.pathname!=='/'||url.search||url.hash||url.username||url.password||!string(token,4096)||!token||/[\r\n]/.test(token))throw Error('A fixed loopback Mind reader and server-side credential are required.');
 if(expectedScope!==undefined&&!(typeof expectedScope==='string'&&/^project\/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\/shared$/.test(expectedScope)))throw Error('One shared project scope is required.');
 async function request(path,payload,validate,message){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeoutMs);let reader;
  try{
   const response=await fetchImpl(new URL(path,url),{method:'POST',redirect:'error',cache:'no-store',signal:controller.signal,headers:{'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify(payload)});
   if(response.status!==200||!response.headers.get('content-type')?.includes('application/json'))throw Error('Unavailable');
   reader=response.body.getReader();let bytes=0;const chunks=[];
   while(true){const item=await reader.read();if(item.done)break;bytes+=item.value.byteLength;if(bytes>65536)throw Error('Bound exceeded');chunks.push(Buffer.from(item.value));}
   const decoded = new TextDecoder('utf-8', {fatal:true}).decode(Buffer.concat(chunks));
   const result=validate(JSON.parse(decoded));
   if(expectedScope!==undefined&&result.records.some(record=>record.scope_id!==expectedScope))throw Error('Reader scope mismatch');
   return result;
  }catch{throw new TaskError(503,message);}
  finally{clearTimeout(timer);controller.abort();try{await reader?.cancel();}catch{}}
 }
 return {async recall(input){
  recallInput(input);
  return request('/v1/recall',{schema:SCHEMA,...input},body=>validateRecall(body,input.limit),'Onoes-Mind recall unavailable or its response could not be verified. No memory was written.');
 },async catalog(input){
  catalogInput(input);
  return request('/v1/handoffs',{schema:CATALOG_SCHEMA,limit:input.limit,after:input.after},body=>validateCatalog(body,input),'Onoes-Mind handoff catalog unavailable or its response could not be verified. No memory was written.');
 }};
}

// Trusted native-host configuration only. No HTTP, CLI or ambient environment
// accepts this object. The host must separately establish private credential
// custody, the exact BoundRecallLedger process/binding and owner authorization.
// reviewRef records that review; it is not itself proof or a consent mechanism.
export function configureMindRecall({standalone,fixtureOptions,approvedOptions}){
 if(fixtureOptions!==undefined){
  if(!standalone||approvedOptions!==undefined||!exact(fixtureOptions,['baseUrl','source','token'])||fixtureOptions.source!=='disposable_fixture')throw Error('Mind recall seam is synthetic standalone testing only.');
  return {client:createMindRecallClient(fixtureOptions),source:'disposable_fixture'};
 }
 if(approvedOptions===undefined)return {client:null,source:'not_configured'};
 if(standalone||!exact(approvedOptions,['baseUrl','token','binding'])||!exact(approvedOptions.binding,['servicePrincipal','storeId','environment','scopeId','reviewRef']))throw Error('Reviewed native Mind configuration required.');
 const binding=approvedOptions.binding;
 if(binding.servicePrincipal!=='mesh-recall'||binding.scopeId!=='project/onoes-mind/shared'||typeof binding.storeId!=='string'||
    !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(binding.storeId)||
    typeof binding.environment!=='string'||!/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(binding.environment)||
    !string(binding.reviewRef,256)||!binding.reviewRef.trim()||/[\x00-\x1f\x7f]/.test(binding.reviewRef))throw Error('Reviewed native Mind configuration required.');
 return {client:createMindRecallClient({baseUrl:approvedOptions.baseUrl,token:approvedOptions.token,expectedScope:binding.scopeId}),source:'canonical_ledger'};
}
