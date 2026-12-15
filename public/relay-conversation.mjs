export const RECEIPT_KEY = 'mesh.relay.receipt.v2';
const LEGACY_KEY = 'mesh.relay.pending.v1';
const identity = value => typeof value === 'string' && value.length > 0 && value.length <= 256;
const same = (a,b) => a && b && a.agentId === b.agentId && a.sessionId === b.sessionId;
const key = value => JSON.stringify([value.agentId,value.sessionId]);
const validReceipt = p => p && Object.keys(p).sort().join(',') === 'agentId,hash,id,sessionId,version' &&
  p.version === 2 && identity(p.agentId) && identity(p.sessionId) && /^[0-9a-f-]{36}$/.test(p.id) && /^[0-9a-f]{64}$/.test(p.hash);
const hashText = async text => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text))),n=>n.toString(16).padStart(2,'0')).join('');

export function matchRelaySendReceipt(saved,reply){if(!validReceipt(saved))return null;if(reply===null||typeof reply!=='object'||Array.isArray(reply))return null;var rk=Object.keys(reply).sort().join(',');if(rk!=='ok,receipt')return null;if(reply.ok!==true)return null;var r=reply.receipt;if(r===null||typeof r!=='object'||Array.isArray(r))return null;var ck=Object.keys(r).sort().join(',');if(ck!=='agentId,hash,id,schema,sessionId,state')return null;if(r.schema!=='onoes-relay-send-receipt/v1')return null;if(r.id!==saved.id)return null;if(r.agentId!==saved.agentId)return null;if(r.sessionId!==saved.sessionId)return null;if(r.hash!==saved.hash)return null;var s=r.state;if(s==='pending'||s==='sending'||s==='accepted'||s==='failed'||s==='retrying'||s==='dead')return s;return null;}

// One ordinary conversation; Relay owns durable history/outbox. Browser retains no message body.
export function createRelayConversation({request,storage,onChange=()=>{},uuid=()=>crypto.randomUUID(),digest=hashText}) {
  let available=false,blocked=false,initializing=false,sending=false,live=false,epoch=0,reads=0;
  let agents=[],destination=null,messages=[],observedAt=null,pending=null,note='Connect to choose a Relay agent.';
  let refreshFlight=null;
  let sessions=[],sessionsLoading=false,sessionsNote='',sessionCatalogue=null,sessionFlight=null;
  let sendHold = '';
  let receiptFlight=null;
  function observeDispatch(reply) {
    sendHold = reply.meshDispatchState === 'paused' ? 'Sending is paused for Mesh maintenance.'
      : reply.meshDispatchState === 'unavailable' ? 'Mesh could not check whether sending is available.' : '';
  }
  let hasOlder=false,loadingOlder=false,oldest=null,newest=null;
  const cursor=n=>Number.isSafeInteger(Number(n))&&Number(n)>0?Number(n):null;
  const normalizeMessage=m=>({id:String(m.id??''),k:m.k==='you'?'you':'ag',t:String(m.t??''),at:String(m.created_at??''),
    files:(Array.isArray(m.attachments)?m.attachments:[]).filter(f=>typeof f.name==='string').map(f=>({name:f.name,size:Number(f.size)||0}))});
  const historyPath=target=>`/relay/api/agents/${encodeURIComponent(target.agentId)}/sessions/${encodeURIComponent(target.sessionId)}/messages?limit=10`;
  const drafts=new Map();
  function state() {
    const draft=destination ? drafts.get(key(destination)) || '' : '';
    const lengthHold=draft.length>4000 ? `${draft.length}/4000 characters. Please shorten your message; your full draft is kept until access ends.` : '';
    return {checkingReceipt:Boolean(receiptFlight&&receiptFlight.turn===epoch),available,initializing,sending,live,agents:[...agents],destination:destination && {...destination},
      messages:[...messages],observedAt,pending:pending && {...pending},note:[sendHold,lengthHold,note].filter(Boolean).join(' '),hasOlder,loadingOlder,
      draft,sessions:sessions.map(s=>({...s,current:s.id===agents.find(a=>a.id===destination?.agentId)?.sessionId})),sessionsLoading,sessionsNote,
      canSend:available&&!sendHold&&!lengthHold&&!initializing&&!sending&&!(receiptFlight&&receiptFlight.turn===epoch)&&!blocked&&Boolean(destination)&&agents.some(peer=>peer.id===destination.agentId)&&(!pending||Boolean(same(pending,destination)))&&(live||Boolean(same(pending,destination)))};
  }
  const publish=()=>onChange(state());
  const current=turn=>available&&turn===epoch;
  function persist(receipt) {
    const value=JSON.stringify(receipt);storage.setItem(RECEIPT_KEY,value);
    if(storage.getItem(RECEIPT_KEY)!==value)throw Error('Retry receipt could not be saved. Nothing was sent.');
  }
  async function restore(turn) {
    const raw=storage.getItem(RECEIPT_KEY);
    if(raw){pending=JSON.parse(raw);if(!validReceipt(pending))throw Error('Saved retry receipt is invalid. Inspect it before sending another message.');}
    const old=storage.getItem(LEGACY_KEY);
    if(old){
      const legacy=JSON.parse(old);
      if(!identity(legacy.id)||!identity(legacy.agentId)||!identity(legacy.sessionId)||typeof legacy.text!=='string'||!legacy.text||legacy.text.length>4000)throw Error('Earlier send needs manual recovery. Its saved receipt was preserved.');
      const migrated={version:2,id:legacy.id,agentId:legacy.agentId,sessionId:legacy.sessionId,hash:await digest(legacy.text)};
      if(!current(turn))return;
      if(!validReceipt(migrated)||(pending&&(!same(pending,migrated)||pending.id!==migrated.id||pending.hash!==migrated.hash)))throw Error('Conflicting retry receipts preserved. Inspect them before sending.');
      persist(migrated);pending=migrated;drafts.set(key(migrated),legacy.text);
      storage.removeItem(LEGACY_KEY);
      if(storage.getItem(LEGACY_KEY)!==null)throw Error('Earlier receipt migration could not complete. Sending is paused.');
    }
    if(current(turn)&&pending){destination={agentId:pending.agentId,sessionId:pending.sessionId,name:pending.agentId};note='Uncertain send restored. Re-enter its exact original text to retry the same receipt; no automatic send.';}
  }
  function refresh() {
    if(!available||initializing||loadingOlder)return Promise.resolve();
    if(refreshFlight?.turn===epoch)return refreshFlight.promise;
    // Timer/manual reads share work only within this selected admission/conversation.
    // A new selection or privacy epoch must never wait for an obsolete request.
    const flight={turn:epoch};refreshFlight=flight;
    flight.promise=Promise.resolve().then(()=>{
      if(current(flight.turn)&&!initializing)return refreshOnce();
    }).finally(()=>{if(refreshFlight===flight)refreshFlight=null;});
    return flight.promise;
  }
  async function refreshOnce() {
    if(!available||initializing)return;
    const turn=epoch,read=++reads;
    try {
      const list=await request('/api/relay/native/api/agents');
      if(!current(turn)||read!==reads)return;
      if(!Array.isArray(list))throw Error('Agent list unavailable.');
      agents=list.filter(a=>identity(a.id)).map(a=>({id:a.id,name:typeof a.name==='string'?a.name:a.id,sessionId:identity(a.conversation_id)?a.conversation_id:null,status:a.status||'unknown'}));
      let stoppedUnanswered=false;
      if(!destination){live=false;note='Choose an agent to read its current conversation.';publish();return;}
      const peer=agents.find(a=>a.id===destination.agentId);
      if(!peer)throw Error('Selected agent is unavailable. No other agent was selected.');
      destination.name=peer.name;
      if(sessionCatalogue&&sessionCatalogue.agentId!==destination.agentId){sessions=[];sessionsNote='';sessionCatalogue=null;sessionFlight=null;}
      let result=await request(historyPath(destination));
      if(!current(turn)||read!==reads)return;
      if(!Array.isArray(result?.messages))throw Error('Conversation history unavailable.');
      // If many replies arrived while away, fill the gap forward instead of skipping it.
      let catchingUp=false;
      if(newest&&result.has_more===true&&cursor(result.oldest_id)>newest&&!result.messages.some(m=>cursor(m.id)===newest)){
        result=await request(historyPath(destination)+`&after=${newest}`);
        if(!current(turn)||read!==reads)return;
        if(!Array.isArray(result?.messages))throw Error('Conversation history unavailable.');
        catchingUp=true;
      }
      observeDispatch(result);
      const page=result.messages.map(normalizeMessage);
      if(cursor(result.oldest_id)&&page.length){
        const first=cursor(result.oldest_id);
        // On an after= request, has_more describes newer replies only.
        // Only a complete latest snapshot can retire the cached prefix.
        const complete=!catchingUp&&result.has_more===false;
        let retained=messages;
        if(complete)retained=[];
        else if(!catchingUp)retained=messages.filter(m=>cursor(m.id)<first);
        const merged=new Map([...retained,...page].map(m=>[m.id,m]));
        messages=[...merged.values()];
        if(complete||!oldest){oldest=first;hasOlder=result.has_more===true;}
        newest=cursor(result.newest_id)||newest;
      }else if(!catchingUp){messages=page;hasOlder=false;oldest=null;newest=null;}
      live=peer.sessionId===destination.sessionId;observedAt=new Date().toISOString();
      if(sessionCatalogue&&sessionCatalogue.agentId===destination.agentId)sessions=sessionCatalogue.list.map(s=>({...s,current:s.id===peer.sessionId}));
      // Observed only: the selected agent reports stopped while the newest displayed message is the user's.
      if(live&&!catchingUp&&!pending&&!sendHold&&peer.status==='stopped'&&page.length&&page[page.length-1].k==='you')stoppedUnanswered=true;
      note=live ? (pending?'Uncertain send: retry requires its exact original text and destination.':(sendHold ? 'You can read history and edit your draft.' : 'Conversation checked. Sending requires an explicit Send.')) : 'Native conversation changed. This is the selected historical session. Use current conversation explicitly; an uncertain retry stays bound to its original session.';
      if(stoppedUnanswered)note+=` Observed: ${peer.name} is stopped; no agent reply yet for your latest message. Check the agent connection before sending again.`;
      if(catchingUp&&result.has_more)note+=' Catching up on newer messages; Refresh continues from this page.';
      publish();
    }catch(error){if(current(turn)&&read===reads){live=false;note=`History unavailable; last displayed record is stale. ${error.message}`;publish();}}
  }
  async function loadOlder(){
    if(!available||initializing||loadingOlder||!destination||!hasOlder||!oldest)return;
    const requestedTurn=epoch;
    if(refreshFlight?.turn===epoch)await refreshFlight.promise;
    if(!current(requestedTurn)||loadingOlder||!destination||!hasOlder||!oldest)return;
    const turn=epoch,target={...destination},before=oldest;
    loadingOlder=true;publish();
    try{
      const result=await request(historyPath(target)+`&before=${before}`);
      if(!current(turn))return;
      if(!Array.isArray(result?.messages)||result.messages.some(m=>!cursor(m.id)||cursor(m.id)>=before))throw Error('Older history cursor is invalid.');
      const page=result.messages.map(normalizeMessage);
      if(result.has_more===true&&!page.length)throw Error('Older history made no progress.');
      messages=[...page,...messages];oldest=page.length?cursor(page[0].id):oldest;hasOlder=result.has_more===true;
      note='Older messages loaded. Your destination and draft are unchanged.';
    }catch(error){if(current(turn))note=`Older messages unavailable. ${error.message}`;}
    finally{if(current(turn)){loadingOlder=false;publish();}}
  }
  async function select(agentId) {
    if(!available||initializing||sending)return;
    const peer=agents.find(a=>a.id===agentId);
    if(!peer?.sessionId){note='Choose an available agent with a current conversation.';publish();return;}
    epoch++;reads++;destination={agentId:peer.id,sessionId:peer.sessionId,name:peer.name};messages=[];observedAt=null;live=false;
    hasOlder=false;loadingOlder=false;oldest=null;newest=null;
    sessions=[];sessionsNote='';sessionCatalogue=null;sessionFlight=null;sessionsLoading=false;
    note='Reading the explicitly selected conversation…';publish();await refresh();
  }
  async function listSessions() {
    if(!available||initializing||sending||!destination||destination.agentId==='nims')return;
    if(sessionFlight?.turn===epoch)return sessionFlight.promise;
    // Dedicated session-list flight: never touches the shared history read counter.
    const flight={turn:epoch,agentId:destination.agentId};sessionFlight=flight;sessionsLoading=true;publish();
    flight.promise=request(`/relay/api/agents/${encodeURIComponent(flight.agentId)}/sessions`)
      .then(reply=>{
      if(!current(flight.turn)||sessionFlight!==flight||!destination||destination.agentId!==flight.agentId)return;
      if(reply?.ok!==true||!Array.isArray(reply.sessions))throw Error('Sessions unavailable.');
      const seen=new Set();
      sessions=reply.sessions.filter(s=>identity(s?.id)&&!seen.has(s.id)&&seen.add(s.id))
        .map(s=>({id:s.id,title:String(s.title??'').slice(0,160),updatedAt:String(s.updated_at??'').slice(0,80),current:false}));
      sessionCatalogue={agentId:flight.agentId,list:sessions};
      sessions=sessionCatalogue.list.map(s=>({...s,current:s.id===agents.find(a=>a.id===flight.agentId)?.sessionId}));
      sessionsNote='';
      publish();
    }).catch(()=>{if(current(flight.turn)&&sessionFlight===flight){sessions=[];sessionCatalogue=null;sessionsNote='Session list unavailable. Your conversation and draft are unchanged.';publish();}})
      .finally(()=>{if(current(flight.turn)&&sessionFlight===flight){sessionsLoading=false;sessionFlight=null;publish();}});
    return flight.promise;
  }
  async function selectSession(sessionId) {
    if(!available||initializing||sending||!destination||!sessionCatalogue||sessionCatalogue.agentId!==destination.agentId)return;
    if(!sessionCatalogue.list.some(s=>s.id===sessionId))return;
    epoch++;reads++;destination={...destination,sessionId};messages=[];observedAt=null;live=false;
    hasOlder=false;loadingOlder=false;oldest=null;newest=null;
    // Same agent: keep the valid catalogue; the new epoch/read token invalidates any outstanding read.
    sessionsLoading=false;sessionFlight=null;sessions=sessionCatalogue.list.map(s=>({...s,current:false}));
    note='Reading the explicitly selected conversation…';publish();await refresh();
  }
  async function checkPending() {
    if (!available || blocked || initializing || sending) return;
    if (!pending) return;
    if (receiptFlight && receiptFlight.turn === epoch) return;
    const flight = { turn: epoch };
    const receipt = { ...pending };
    const serialized = JSON.stringify(receipt);
    const originalDraft = drafts.get(key(receipt)) || '';
    receiptFlight = flight;
    publish();
    try {
      const originalHash = originalDraft.trim() ? await digest(originalDraft.trim()) : null;
      if (!current(flight.turn)) return;
      if (receiptFlight !== flight) return;
      if (JSON.stringify(pending) !== serialized) return;
      if (storage.getItem(RECEIPT_KEY) !== serialized) throw new Error('Saved receipt changed.');
      const reply = await request('/relay/api/agents/' + encodeURIComponent(receipt.agentId) + '/outbox/' + encodeURIComponent(receipt.id), { method: 'GET' });
      if (!current(flight.turn)) return;
      if (receiptFlight !== flight) return;
      if (JSON.stringify(pending) !== serialized) return;
      const status = matchRelaySendReceipt(receipt, reply);
      if (status === null) throw new Error('No matching receipt proof.');
      if (status === 'accepted') {
        if (storage.getItem(RECEIPT_KEY) !== serialized) throw new Error('Saved receipt changed.');
        storage.removeItem(RECEIPT_KEY);
        if (storage.getItem(RECEIPT_KEY) !== null) throw new Error('Receipt could not be cleared.');
        pending = null;
        if (originalHash === receipt.hash && drafts.get(key(receipt)) === originalDraft) {
          drafts.delete(key(receipt));
        }
        note = 'Relay already accepted this message. No resend was made; acceptance is separate from an agent reply.';
      } else {
        note = 'Receipt state: ' + status + '. Saved receipt retained; no resend was made.';
      }
    } catch (_) {
      if (current(flight.turn) && receiptFlight === flight) {
        note = 'Could not verify the previous send. Receipt and draft retained; no resend was made.';
      }
    } finally {
      if (receiptFlight === flight) receiptFlight = null;
      if (current(flight.turn)) publish();
    }
  }
  async function send() {
    if(!state().canSend)return;
    const text=state().draft.trim();if(!text)return;
    const turn=epoch,target={...destination};sending=true;publish();
    try {
      const hash=await digest(text);if(!current(turn))return;
      if(pending&&(!same(pending,target)||pending.hash!==hash))throw Error('An earlier send is uncertain. Retry its exact original text and destination; a new send is paused.');
      const capabilities=await request('/relay/api/mesh-capabilities');if(!current(turn))return;
      if(capabilities?.taskSessionBinding!==1)throw Error('Relay session binding is unavailable. Nothing was sent.');
      observeDispatch(capabilities);
      if (sendHold) {
        note = pending ? 'Your earlier receipt is saved. Refresh before retrying.' : 'Your draft is ready for later.';
        return;
      }
      const list=await request('/api/relay/native/api/agents');if(!current(turn))return;
      const peer=Array.isArray(list)&&list.find(a=>a.id===target.agentId);
      if(!peer||(!pending&&peer.conversation_id!==target.sessionId)){live=false;throw Error('Selected destination changed. Nothing was sent; explicitly select the current conversation.');}
      if(!pending){const receipt={version:2,id:uuid(),agentId:target.agentId,sessionId:target.sessionId,hash};persist(receipt);pending=receipt;}
      const receipt={...pending};
      const result=await request(`/relay/api/agents/${encodeURIComponent(receipt.agentId)}/message`,{method:'POST',body:JSON.stringify({id:receipt.id,text,expectedConversationId:receipt.sessionId})});
      if(!current(turn))return;
      if(result?.ok!==true)throw Error('Send outcome was not acknowledged. Retry only the same receipt.');
      storage.removeItem(RECEIPT_KEY);
      if(storage.getItem(RECEIPT_KEY)!==null)throw Error('Accepted, but the retry receipt could not be cleared. Inspect before continuing.');
      pending=null;drafts.delete(key(target));note='Relay accepted the message. Acceptance is separate from an agent reply.';
    }catch(error){if(current(turn))note=`${error.message}${pending?' Receipt retained; no automatic retry.':''}`;}
    finally{if(current(turn)){sending=false;publish();}}
  }
  return {
    state,refresh,select,selectSession,send,loadOlder,listSessions,checkPending,
    setDraft(text){if(available&&destination&&!sending){drafts.set(key(destination),String(text));publish();}},
    async setAvailable(value){
      value=Boolean(value);if(value===available)return;
      epoch++;reads++;available=value;live=false;
      hasOlder=false;loadingOlder=false;oldest=null;newest=null;
      if(!value){sendHold='';agents=[];destination=null;messages=[];observedAt=null;drafts.clear();pending=null;blocked=false;initializing=false;sending=false;sessions=[];sessionsLoading=false;sessionsNote='';sessionCatalogue=null;sessionFlight=null;note='Private chat cleared. Reconnect to choose an agent.';publish();return;}
      initializing=true;const turn=epoch;publish();
      try{await restore(turn);}catch(error){if(current(turn)){blocked=true;note=error.message;}}
      if(current(turn)){initializing=false;publish();if(!blocked)await refresh();}
    }
  };
}
