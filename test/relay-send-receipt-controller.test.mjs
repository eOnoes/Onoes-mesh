import {test,afterEach} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createRelayConversation,RECEIPT_KEY} from '../public/relay-conversation.mjs';

const hash=t=>createHash('sha256').update(t).digest('hex');
const saved={version:2,id:'00000000-0000-4000-8000-000000000001',agentId:'echo',sessionId:'session-echo',hash:hash('hello')};
const proof=state=>({ok:true,receipt:{schema:'onoes-relay-send-receipt/v1',id:saved.id,agentId:saved.agentId,sessionId:saved.sessionId,hash:saved.hash,state}});
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};

let unexpectedPosts=0;
afterEach(()=>assert.equal(unexpectedPosts,0));
async function setup({reply=proof('accepted'),savedReceipt=saved,initialDraft='hello',digest=async text=>hash(text)}={}){
  const values=new Map(savedReceipt?[[RECEIPT_KEY,JSON.stringify(savedReceipt)]]:[]);
  const reads=[];
  let throwGet=false,removeMode='normal';
  const storage={
    getItem(k){if(throwGet)throw Error('PRIVATE_STORAGE_PATH');return values.get(k)??null;},
    setItem(k,v){values.set(k,v);},
    removeItem(k){if(removeMode==='throw')throw Error('PRIVATE_REMOVE_PATH');if(removeMode!=='ignore')values.delete(k);}
  };
  let receiptReply=reply;
  const request=async(path,options={})=>{
    reads.push({path,method:options.method||'GET'});
    if(options.method==='POST'){unexpectedPosts++;throw Error('Unexpected POST');}
    if(path==='/api/relay/native/api/agents')return [{id:'echo',name:'Echo',conversation_id:'session-echo',status:'done'},{id:'cyony',name:'Cyony',conversation_id:'session-cyony',status:'done'}];
    if(path.includes('/messages?'))return {messages:[],has_more:false,meshDispatchState:'active'};
    if(path==='/relay/api/agents/echo/outbox/'+saved.id)return typeof receiptReply==='function'?receiptReply():receiptReply;
    throw Error('Unexpected route '+path);
  };
  const core=createRelayConversation({request,storage,digest});
  await core.setAvailable(true);
  if(!core.state().destination)await core.select('echo');
  core.setDraft(initialDraft);
  return {core,values,reads,setReply(v){receiptReply=v;},setRemoveMode(v){removeMode=v;},setThrowGet(v){throwGet=v;},lookupCount(){return reads.filter(r=>r.path.includes('/outbox/')).length;}};
}

test('accepted exact proof clears only receipt and original matching draft without resend',async()=>{
  const f=await setup();
  assert.equal(f.lookupCount(),0);
  await f.core.checkPending();
  assert.equal(f.lookupCount(),1);
  assert.equal(f.values.has(RECEIPT_KEY),false);
  assert.equal(f.core.state().pending,null);
  assert.equal(f.core.state().draft,'');
  assert.match(f.core.state().note,/acceptance is separate/);
  assert.equal(f.core.state().canSend,true);
});

for(const state of ['pending','sending','failed','retrying','dead']){
  test(state+' retains exact receipt/draft without resend',async()=>{
    const f=await setup({reply:proof(state)});
    await f.core.checkPending();
    assert.deepEqual(JSON.parse(f.values.get(RECEIPT_KEY)),saved);
    assert.deepEqual(f.core.state().pending,saved);
    assert.equal(f.core.state().draft,'hello');
    assert.match(f.core.state().note,new RegExp('Receipt state: '+state));
  });
}

for(const key of ['id','agentId','sessionId','hash','schema','state']){
  test('mismatched '+key+' never clears or retries',async()=>{
    const r=proof('accepted');
    r.receipt[key]='mismatched';
    const f=await setup({reply:r});
    await f.core.checkPending();
    assert.equal(f.values.get(RECEIPT_KEY),JSON.stringify(saved));
    assert.equal(f.core.state().draft,'hello');
    assert.match(f.core.state().note,/Could not verify/);
  });
}

test('lookup failure exposes fixed notice, preserves receipt/draft',async()=>{
  const f=await setup({reply:()=>Promise.reject(Error('PRIVATE_TRANSPORT_DETAILS'))});
  await f.core.checkPending();
  assert.equal(f.values.get(RECEIPT_KEY),JSON.stringify(saved));
  assert.equal(f.core.state().draft,'hello');
  assert(!f.core.state().note.includes('PRIVATE_'));
});

test('one in-flight check disables sends but not agent selection; duplicate clicks do no extra GET',async()=>{
  const d=deferred(),f=await setup({reply:()=>d.promise});
  const p=f.core.checkPending();
  await Promise.resolve();
  assert.equal(f.core.state().checkingReceipt,true);
  assert.equal(f.core.state().canSend,false);
  await f.core.checkPending();
  assert.equal(f.lookupCount(),1);
  await f.core.send();
  await f.core.select('cyony');
  assert.equal(f.core.state().destination.agentId,'cyony');
  assert.equal(f.core.state().checkingReceipt,false);
  d.resolve(proof('accepted'));
  await p;
  assert.equal(f.values.get(RECEIPT_KEY),JSON.stringify(saved));
  assert.equal(f.core.state().destination.agentId,'cyony');
});

test('privacy revocation fences late proof and clears private in-memory draft only',async()=>{
  const d=deferred(),f=await setup({reply:()=>d.promise});
  const p=f.core.checkPending();
  await Promise.resolve();
  await f.core.setAvailable(false);
  d.resolve(proof('accepted'));
  await p;
  assert.equal(f.values.get(RECEIPT_KEY),JSON.stringify(saved));
  assert.equal(f.core.state().pending,null);
  assert.equal(f.core.state().draft,'');
  assert.equal(f.core.state().available,false);
  assert.match(f.core.state().note,/Private chat cleared/);
});

test('late old admission cannot erase newer flight or its saved receipt',async()=>{
  const old=deferred(),fresh=deferred(),f=await setup({reply:()=>old.promise});
  const p=f.core.checkPending();
  await Promise.resolve();
  await f.core.setAvailable(false);
  await f.core.setAvailable(true);
  f.core.setDraft('hello');
  f.setReply(()=>fresh.promise);
  const q=f.core.checkPending();
  await Promise.resolve();
  old.resolve(proof('accepted'));
  await p;
  assert.equal(f.core.state().checkingReceipt,true);
  assert.equal(f.values.has(RECEIPT_KEY),true);
  fresh.resolve(proof('accepted'));
  await q;
  assert.equal(f.core.state().pending,null);
  assert.equal(f.core.state().checkingReceipt,false);
});

test('changed draft during lookup is preserved after acceptance',async()=>{
  const d=deferred(),f=await setup({reply:()=>d.promise});
  const p=f.core.checkPending();
  await Promise.resolve();
  f.core.setDraft('new unsent words');
  d.resolve(proof('accepted'));
  await p;
  assert.equal(f.core.state().pending,null);
  assert.equal(f.core.state().draft,'new unsent words');
});

test('a pre-existing different draft is retained after acceptance',async()=>{
  const f=await setup({initialDraft:'different idea'});
  await f.core.checkPending();
  assert.equal(f.core.state().pending,null);
  assert.equal(f.core.state().draft,'different idea');
});

test('storage mismatch before network read retains both receipts; no lookup',async()=>{
  const f=await setup();
  const other=JSON.stringify({...saved,id:'00000000-0000-4000-8000-000000000002'});
  f.values.set(RECEIPT_KEY,other);
  await f.core.checkPending();
  assert.equal(f.lookupCount(),0);
  assert.equal(f.values.get(RECEIPT_KEY),other);
  assert.deepEqual(f.core.state().pending,saved);
});

test('storage replacement while lookup runs is not removed',async()=>{
  const d=deferred(),f=await setup({reply:()=>d.promise});
  const p=f.core.checkPending();
  await Promise.resolve();
  const other=JSON.stringify({...saved,hash:'b'.repeat(64)});
  f.values.set(RECEIPT_KEY,other);
  d.resolve(proof('accepted'));
  await p;
  assert.equal(f.values.get(RECEIPT_KEY),other);
  assert.deepEqual(f.core.state().pending,saved);
});

for(const mode of ['throw','ignore']){
  test('storage removal '+mode+' leaves receipt/draft held',async()=>{
    const f=await setup();
    f.setRemoveMode(mode);
    await f.core.checkPending();
    assert.deepEqual(f.core.state().pending,saved);
    assert.equal(f.core.state().draft,'hello');
    assert.equal(f.values.get(RECEIPT_KEY),JSON.stringify(saved));
    assert(!f.core.state().note.includes('PRIVATE_'));
  });
}

test('storage read failure is generic and makes no GET',async()=>{
  const f=await setup();
  f.setThrowGet(true);
  await f.core.checkPending();
  assert.equal(f.lookupCount(),0);
  assert.equal(f.core.state().draft,'hello');
  assert(!f.core.state().note.includes('PRIVATE_'));
});

test('no pending receipt makes no lookup or clearing',async()=>{
  const f=await setup({savedReceipt:null});
  await f.core.checkPending();
  assert.equal(f.lookupCount(),0);
  assert.equal(f.core.state().draft,'hello');
});

test('selection change during digest prevents even the receipt lookup',async()=>{
  const d=deferred(),f=await setup({digest:()=>d.promise});
  const p=f.core.checkPending();
  await f.core.select('cyony');
  d.resolve(hash('hello'));
  await p;
  assert.equal(f.lookupCount(),0);
  assert.equal(f.values.get(RECEIPT_KEY),JSON.stringify(saved));
  assert.equal(f.core.state().destination.agentId,'cyony');
});