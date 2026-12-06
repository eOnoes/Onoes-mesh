import {test} from 'node:test';
import assert from 'node:assert/strict';
import {matchRelaySendReceipt} from '../public/relay-conversation.mjs';

const saved={version:2,id:'00000000-0000-4000-8000-000000000001',agentId:'echo',sessionId:'fixture-session',hash:'a'.repeat(64)};
const make=state=>({ok:true,receipt:{schema:'onoes-relay-send-receipt/v1',id:saved.id,agentId:saved.agentId,sessionId:saved.sessionId,hash:saved.hash,state}});
const deepFreeze=x=>{if(x&&typeof x==='object'){Object.freeze(x);for(const v of Object.values(x))deepFreeze(v);}return x;};

for(const state of ['pending','sending','accepted','failed','retrying','dead']){
  test('match positive: state '+state,()=>{
    const a=deepFreeze(structuredClone(saved));
    const b=deepFreeze(make(state));
    assert.equal(matchRelaySendReceipt(a,b),state);
  });
}

for(const x of [null,undefined,false,1,'x',[],{},...['version','id','agentId','sessionId','hash'].map(k=>{const v={...saved};delete v[k];return v;})]){
  test('match negative: invalid saved '+JSON.stringify(x),()=>{
    assert.equal(matchRelaySendReceipt(x,make('accepted')),null);
  });
}

for(const key of ['id','agentId','sessionId','hash']){
  for(const value of [null,'','mismatched']){
    test('match negative: receipt '+key+'='+JSON.stringify(value),()=>{
      assert.equal(matchRelaySendReceipt(saved,{ok:true,receipt:{...make('accepted').receipt,[key]:value}}),null);
    });
  }
}

for(const x of [null,false,1,'x',[],{}, {receipt:make('accepted').receipt},{ok:false,receipt:make('accepted').receipt},{...make('accepted'),extra:true}]){
  test('match negative: invalid response '+JSON.stringify(x),()=>{
    assert.equal(matchRelaySendReceipt(saved,x),null);
  });
}

for(const x of [null,false,1,'x',[],{}, {...make('accepted').receipt,extra:true}, {...make('accepted').receipt,schema:'wrong'}]){
  test('match negative: invalid receipt object '+JSON.stringify(x),()=>{
    assert.equal(matchRelaySendReceipt(saved,{ok:true,receipt:x}),null);
  });
}

for(const key of ['schema','id','agentId','sessionId','hash','state']){
  test('match negative: missing receipt field '+key,()=>{
    const r=make('accepted');
    delete r.receipt[key];
    assert.equal(matchRelaySendReceipt(saved,r),null);
  });
}

for(const state of [null,false,1,{},[], '', 'unknown','completed','delivered','accepted ']){
  test('match negative: invalid state '+JSON.stringify(state),()=>{
    assert.equal(matchRelaySendReceipt(saved,make(state)),null);
  });
}

test('saved fixture integrity',()=>{
  assert.equal(JSON.stringify(saved),JSON.stringify({version:2,id:'00000000-0000-4000-8000-000000000001',agentId:'echo',sessionId:'fixture-session',hash:'a'.repeat(64)}));
});