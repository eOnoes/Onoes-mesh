import {createServer} from 'node:http';
import {readFile,mkdir,writeFile} from 'node:fs/promises';
import {resolve,extname} from 'node:path';
import assert from 'node:assert/strict';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {randomUUID} from 'node:crypto';
import {once} from 'node:events';
const {chromium}=await import(process.env.M5_NODES_PLAYWRIGHT ? pathToFileURL(process.env.M5_NODES_PLAYWRIGHT).href : 'file:///C:/Users/eMitchell109/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs');
const root=fileURLToPath(new URL('..',import.meta.url));
const proof=process.env.MESH_BROWSER_PROOF_DIR||resolve(root,'data','relay-messenger-browser-'+randomUUID());
await mkdir(proof,{recursive:true});
function boot(createRelayChat){
  document.querySelectorAll('[role="tabpanel"]').forEach(p=>p.hidden=true);
  document.getElementById('panel-relay').hidden=false;
  const fakeViewport=Object.assign(new EventTarget(),{height:innerHeight,offsetTop:0});
  Object.defineProperty(window,'visualViewport',{configurable:true,value:fakeViewport});
  window.fixtureWrites=[];window.fixtureReads=[];
  const a='11111111-1111-4111-8111-111111111111',b='22222222-2222-4222-8222-222222222222';
  const request=async(route,options)=>{
    window.fixtureReads.push(route);
    if(route==='/api/relay/native/api/agents')return [{id:'echo',name:'Echo',conversation_id:'echo-session',status:'idle'},{id:'cyony',name:'Cyony',conversation_id:'cyony-session',status:'idle'}];
    if(route==='/api/relay/codex/status')return {configured:true,readOnly:false};
    if(route==='/api/relay/codex/catalog')return {project:{id:'33333333-3333-4333-8333-333333333333',label:'Fixture project'},conversations:[{id:a,title:'Fixture A',status:'idle'},{id:b,title:'Fixture B',status:'idle'}],nextCursor:null};
    if(route==='/api/relay/codex/history'){
      const {threadId}=JSON.parse(options.body);
      return {conversation:{id:threadId,title:threadId===a?'Fixture A':'Fixture B',status:'idle'},groups:[{id:'turn-'+threadId,messages:Array.from({length:30},(_,i)=>({id:threadId+'-'+i,role:i%2?'assistant':'user',text:'Native fixture '+i+'. '+('Readable synthetic message. '.repeat(14))})),olderItemCursor:null}],olderTurnCursor:null};
    }
    if(route==='/relay/api/agents/echo/sessions')return {ok:true,sessions:[{id:'echo-session',title:'Current Echo chat',updated_at:'2026-11-27'},{id:'echo-old',title:'Historical Echo chat',updated_at:'2026-11-20'}]};
    if(route==='/relay/api/agents/cyony/sessions')return {ok:true,sessions:[{id:'cyony-session',title:'Current Cyony chat',updated_at:'2026-11-27'}]};
    if(route.includes('/messages?')){
      const older=route.includes('before='),first=older?91:101,count=older?10:20;
      const prefix=route.includes('/sessions/echo-old/')?'Historical Echo message ':'Echo message ';
      return {messages:Array.from({length:count},(_,i)=>({id:first+i,k:i%2?'ag':'you',t:prefix+(first+i)+'. '+('Synthetic history only. '.repeat(15))})),oldest_id:first,newest_id:first+count-1,has_more:!older};
    }
    if(options?.method==='POST'){window.fixtureWrites.push(route);throw Error('Unexpected synthetic write: '+route);}
    if(route==='/relay/api/mesh-capabilities')return {taskSessionBinding:1};
    return {};
  };
  window.fixtureOriginalRecovery=document.getElementById('relay-session-recovery');
  window.fixtureChat=createRelayChat({request});window.fixtureChat.setAvailable(true);
  const lock=document.getElementById('demo-end');lock.disabled=false;
  lock.addEventListener('click',()=>window.fixtureChat.clear());
  window.fixtureBack=0;document.getElementById('tab-overview').addEventListener('click',()=>window.fixtureBack++);
}
const setup='<script type="module">import {createRelayChat} from "/chat.mjs";('+boot.toString()+')(createRelayChat);</script>';
const markup=(await readFile(root+'/public/index.html','utf8')).replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace('</body>',setup+'</body>');
const server=createServer(async(req,res)=>{
  try{
    const pathname=new URL(req.url,'http://fixture').pathname;
    if(pathname==='/'){res.setHeader('Content-Type','text/html;charset=utf-8');res.end(markup);return;}
    if(!/^\/(?:shared\/)?[a-zA-Z0-9_.-]+$/.test(pathname)){res.writeHead(404);res.end();return;}
    const aliases={'/shared/tokens.css':'shared/tokens.css','/mesh-tokens-v3.css':'shared/tokens.css','/mesh-design-v3.css':'public/styles.css'};
    const file=resolve(root,aliases[pathname]||'public'+pathname),body=await readFile(file);
    res.setHeader('Content-Type',{'.mjs':'text/javascript','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml'}[extname(file)]||'application/octet-stream');res.end(body);
  }catch{res.writeHead(404);res.end();}
});
let browser;
try{
  server.listen(0,'127.0.0.1');await once(server,'listening');
  browser=await chromium.launch({headless:true,executablePath:process.env.M5_NODES_CHROMIUM});
  const results=[];
  for(const [width,height,coarse=false] of [[390,844],[844,390],[1440,900],[390,844,true]]){
    const page=await browser.newPage({viewport:{width,height},hasTouch:coarse,isMobile:coarse});
    page.setDefaultTimeout(6000);
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto('http://127.0.0.1:'+server.address().port);
    const badge=page.locator('#relay-agent-toggle'),menus=page.locator('#relay-history-toggle');
    const jumpWithoutOverlap=async transcript=>{
      const latest=page.locator('#relay-messenger-latest');
      await transcript.evaluate(el=>el.scrollTop=0);
      await latest.waitFor({state:'visible',timeout:2000});
      const target=await latest.boundingBox();
      assert.ok(target.width>=44 && target.height>=44,'Jump has a touch-sized target');
      for(const other of [transcript,menus,badge,page.locator('.relay-messenger-title')]){
        const rect=await other.boundingBox();
        if(!rect)continue;
        assert.ok(target.x+target.width<=rect.x || rect.x+rect.width<=target.x ||
          target.y+target.height<=rect.y || rect.y+rect.height<=target.y,
          'Jump must not cover the transcript or navigation at '+width+'px: '+other);
      }
      if(coarse)await latest.tap();else await latest.click();
      await latest.waitFor({state:'hidden'});
    };
    await badge.waitFor();assert.equal(await badge.textContent(),'Choose agent');
    const choose=async id=>{
      await badge.click();await page.locator('#relay-agent-drawer[open]').waitFor();
      await page.locator('#relay-agent-drawer button[data-agent-id="'+id+'"]').click();
      await page.locator('#relay-agent-drawer').waitFor({state:'hidden'});
    };
    await choose('echo');await page.locator('#relay-chat .chat-msg').first().waitFor();
    assert.equal(await badge.textContent(),'Echo');
    const input=page.locator('#relay-text');await input.fill('Unsent Echo draft');
    // A delayed native close event must not steal a newly selected composer.
    await menus.click();
    const focusAfterClose=await page.evaluate(async()=>{
      const drawer=document.getElementById('relay-history-drawer');
      drawer.close();
      document.getElementById('relay-text').focus();
      await new Promise(resolve=>setTimeout(resolve,60));
      return document.activeElement.id;
    });
    assert.equal(focusAfterClose,'relay-text','Queued close stole composer focus');
    const recoveryPlacement=await page.evaluate(()=>{
      const recovery=document.getElementById('relay-session-recovery');
      const frame=document.querySelector('.relay-messenger');
      return {sameNode:recovery===window.fixtureOriginalRecovery,
        count:document.querySelectorAll('#relay-session-recovery').length,
        parent:recovery?.parentElement===frame,
        afterHeader:recovery?.previousElementSibling===frame.firstElementChild};
    });
    assert.deepEqual(recoveryPlacement,{sameNode:true,count:1,parent:true,afterHeader:true});

    const actionChecks=[];
    const action=page.locator('#relay-chat .chat-msg').last().locator('.fcp.copy');
    for(const theme of ['dark','light']){
      await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);
      const beforeHeight=await page.locator('#relay-chat .chat-msg').last().evaluate(e=>e.getBoundingClientRect().height);
      await action.hover();
      await page.waitForFunction(()=>Number(getComputedStyle(document.querySelector('#relay-chat .chat-msg:last-child .chat-actions')).opacity)>.99);
      const bounds=await action.evaluate(button=>{
        const message=button.closest('.chat-msg'),text=message.querySelector('.chat-text'),row=message.querySelector('.chat-actions'),word=button.querySelector('.lbl');
        const t=text.getBoundingClientRect(),a=row.getBoundingClientRect(),b=button.getBoundingClientRect(),w=word.getBoundingClientRect();
        return {gap:a.top-t.bottom,buttonBackground:getComputedStyle(button).backgroundColor,wordBackground:getComputedStyle(word).backgroundColor,
          buttonHeight:b.height,buttonWidth:b.width,wordHeight:w.height,wordWidth:w.width,messageHeight:message.getBoundingClientRect().height};
      });
      assert.ok(bounds.gap>=11.5,'Message actions overlap or crowd the text: '+JSON.stringify(bounds));
      assert.equal(bounds.buttonBackground,'rgba(0, 0, 0, 0)','Whole button highlight overlaps its neighbors');
      assert.notEqual(bounds.wordBackground,'rgba(0, 0, 0, 0)','Action word must receive its highlight');
      assert.ok(bounds.wordWidth<bounds.buttonWidth&&bounds.wordHeight<=bounds.buttonHeight,'Highlight must stay inside the action button');
      assert.ok(Math.abs(bounds.messageHeight-beforeHeight)<1,'Hover must not move message content');
      if(coarse)assert.ok(bounds.buttonHeight>=44&&bounds.buttonWidth>=44,'Touch target shrunk below44px');
      actionChecks.push({theme,...bounds});
    }
    await page.evaluate(()=>document.documentElement.dataset.theme='dark');
    const banner=await page.evaluate(()=>{
      const recovery=document.getElementById('relay-session-recovery'),p=recovery.querySelector('p');
      const saved={hidden:recovery.hidden,text:p.textContent};
      recovery.hidden=false;p.textContent='Synthetic connection-recovery notice. Saved messages remain safe. '.repeat(3);
      const f=document.querySelector('.relay-messenger').getBoundingClientRect(),h=document.querySelector('.relay-messenger-header').getBoundingClientRect(),r=recovery.getBoundingClientRect(),b=recovery.querySelector('button').getBoundingClientRect(),chat=document.getElementById('relay-chat').getBoundingClientRect(),form=document.getElementById('relay-form').getBoundingClientRect();
      const result={headerBottom:h.bottom,top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:f.width,transcriptTop:chat.top,composerBottom:form.bottom,buttonLeft:b.left,buttonRight:b.right,buttonHeight:b.height};
      recovery.hidden=saved.hidden;p.textContent=saved.text;return result;
    });
    assert.ok(banner.top>=banner.headerBottom-1&&banner.transcriptTop>=banner.bottom-1,'Recovery notice overlaps header or transcript');
    assert.ok(banner.left>=-1&&banner.right<=width+1&&banner.buttonLeft>=-1&&banner.buttonRight<=width+1,'Recovery notice overflows viewport');
    assert.ok(banner.composerBottom<=height+2&&banner.buttonHeight>=44,'Recovery controls/composer inaccessible');


    const geometry=await page.locator('.relay-messenger').evaluate(frame=>{
      const f=frame.getBoundingClientRect(),c=document.getElementById('relay-form').getBoundingClientRect(),t=document.getElementById('relay-chat').getBoundingClientRect();
      return {top:f.top,height:f.height,bottom:f.bottom,composerBottom:c.bottom,transcriptHeight:t.height,width:document.documentElement.scrollWidth};
    });
    assert.ok(Math.abs(geometry.top)<2&&Math.abs(geometry.height-height)<2,JSON.stringify(geometry));
    assert.ok(geometry.composerBottom<=height+2&&geometry.transcriptHeight>60,JSON.stringify(geometry));
    assert.ok(geometry.width<=width+1,'Horizontal overflow');
    await menus.click();
    const sessionSelect=page.locator('#relay-previous-session');await sessionSelect.waitFor();await page.waitForFunction(()=>!document.getElementById('relay-previous-session').disabled);
    await page.locator('#relay-previous-session-echo-old').waitFor({state:'attached'});
    assert.ok(await page.locator('#relay-previous-session-echo-session').evaluate(o=>o.textContent.includes('current')),'Current Echo row marked current');
    await sessionSelect.selectOption('echo-old');
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    await page.waitForFunction(()=>document.getElementById('relay-chat').textContent.includes('Historical Echo message '));
    assert.ok(await page.locator('#relay-send').isDisabled(),'Send disabled on historical session');
    assert.equal(await page.evaluate(()=>window.fixtureWrites.length),0);
    assert.equal(await badge.textContent(),'Echo');
    await input.fill('Unsent historical draft');
    await menus.click();await page.locator('#relay-chat-current').click();
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    assert.equal(await input.inputValue(),'Unsent Echo draft','Current chat restores original draft');
    assert.ok(await page.evaluate(()=>!document.getElementById('relay-chat').textContent.includes('Historical Echo message ')),'Current chat has no historical prefix');
    await menus.click();await sessionSelect.selectOption('echo-old');
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    assert.equal(await input.inputValue(),'Unsent historical draft','Historical draft restored');
    await menus.click();await page.locator('#relay-chat-current').click();
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    assert.equal(await input.inputValue(),'Unsent Echo draft','Original draft restored again');
    await choose('cyony');await menus.click();
    await page.waitForFunction(()=>!document.getElementById('relay-previous-session').disabled);
    await page.locator('#relay-previous-session-cyony-session').waitFor({state:'attached'});
    assert.equal(await page.locator('#relay-previous-session-echo-old').count(),0,'Cyony list must not contain echo-old');
    await page.locator('#relay-history-drawer .relay-messenger-drawer-close').click();
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    await choose('echo');assert.equal(await input.inputValue(),'Unsent Echo draft','Echo draft survives Cyony switch');
    await choose('nims');assert.equal(await badge.textContent(),'Nims');
    await menus.click();await page.waitForFunction(()=>!document.getElementById('nims-native-conversation').disabled);
    await page.locator('#nims-native-conversation').selectOption('11111111-1111-4111-8111-111111111111');
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    const native=page.locator('[data-nims-history]'),nativeInput=page.locator('[data-nims-text]');
    await native.locator('article').first().waitFor();await nativeInput.fill('Unsent Nims draft');
    const nativeGeometry=await native.evaluate(el=>({height:el.clientHeight,scroll:el.scrollHeight,top:el.scrollTop,body:el.parentElement.getBoundingClientRect().height,root:document.getElementById('relay-nims-chats').getBoundingClientRect().height}));
    console.log(JSON.stringify({width,nativeGeometry}));
    await page.screenshot({path:proof+'/native-layout-'+width+'.png'});
    await jumpWithoutOverlap(native);
    await page.waitForFunction(()=>{const e=document.querySelector('[data-nims-history]');return e.scrollHeight-e.clientHeight-e.scrollTop<3;});
    await menus.click();await page.locator('[data-nims-new]').click();
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    await page.locator('[data-nims-new-form]').waitFor({state:'visible'});
    await page.locator('[data-nims-cancel-new]').click();
    assert.equal(await nativeInput.inputValue(),'Unsent Nims draft');
    await choose('echo');assert.equal(await input.inputValue(),'Unsent Echo draft');
    const ordinary=page.locator('#relay-chat');
    await jumpWithoutOverlap(ordinary);
    await page.waitForFunction(()=>{const e=document.getElementById('relay-chat');return e.scrollHeight-e.clientHeight-e.scrollTop<3;});
    await ordinary.evaluate(el=>el.scrollTop=150);await menus.click();await page.keyboard.press('Escape');
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    assert.equal(await ordinary.evaluate(e=>e.scrollTop),150,'Opening history must not move reader');
    await page.waitForFunction(()=>document.getElementById('relay-history-toggle').getAttribute('aria-expanded')==='false');
    assert.equal(await menus.getAttribute('aria-expanded'),'false');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'relay-history-toggle');
    await menus.click();await page.locator('#relay-chat-older').click();await page.keyboard.press('Escape');
    await page.waitForFunction(()=>document.querySelectorAll('#relay-chat .chat-msg').length===30);
    assert.ok(await ordinary.evaluate(e=>e.scrollTop)>150,'Older history preserves passage after prepend');
    await page.evaluate(()=>{visualViewport.height=Math.min(360,innerHeight);visualViewport.dispatchEvent(new Event('resize'));});
    await page.waitForFunction(()=>Math.abs(document.querySelector('.relay-messenger').getBoundingClientRect().height-Math.min(360,innerHeight))<2);
    await jumpWithoutOverlap(ordinary);
    const keyboard=await page.locator('#relay-form').boundingBox();
    assert.ok(keyboard.y+keyboard.height<=Math.min(360,height)+2,'Composer rises with viewport');
    await page.evaluate(()=>{visualViewport.height=innerHeight;visualViewport.dispatchEvent(new Event('resize'));});
    await choose('nims');assert.equal(await nativeInput.inputValue(),'Unsent Nims draft');
    for(const theme of width===390?['dark','light']:['dark']){
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
      await page.screenshot({path:proof+'/synthetic-messenger-'+width+(coarse?'-coarse':'')+'-'+theme+'.png',fullPage:true});
    }
    await menus.click();await page.locator('#relay-messenger-lock').click();
    await page.waitForFunction(()=>document.getElementById('relay-agent-toggle').disabled);
    const savedOptions=await page.evaluate(()=>Array.from(document.getElementById('relay-previous-session').options).map(o=>o.textContent));
    assert.ok(!savedOptions.some(t=>t.includes('Historical Echo')),'Privacy lock clears saved-chat rows');
    assert.equal(await page.locator('#relay-previous-session-echo-old').count(),0,'No historical saved-chat row after lock');
    await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    assert.equal(await badge.textContent(),'Choose agent');
    assert.equal(await page.locator('.relay-messenger-agents button').count(),0);
    assert.equal(await input.inputValue(),'');assert.equal(await nativeInput.inputValue(),'');
    assert.equal(await native.locator('article').count(),0);
    await menus.click();
    await page.evaluate(()=>{window.fixtureChat.setAvailable(false);window.fixtureChat.setAvailable(false);});
    await page.getByRole('button',{name:'Back to Mesh',exact:true}).click();
    assert.equal(await page.evaluate(()=>window.fixtureBack),1,'Locked workspace navigation remains reachable');
    assert.equal(await page.evaluate(()=>window.fixtureWrites.length),0);
    assert.deepEqual(errors,[]);
    results.push({width,height,coarse,actionChecks,banner,geometry,nativePickerWithoutLegacyEntry:true,bothJumpArrows:true,jumpClearOfText:true,draftsPreserved:true,olderReadingPosition:true,savedChatSwitching:true,keyboardCheck:'simulated visualViewport event, not physical keyboard',privacyCleared:true,newChatCancelledWithoutWrite:true,pageErrors:0});
    await page.close();
  }
  await writeFile(proof+'/BROWSER.json',JSON.stringify({passed:true,scope:'SYNTHETIC candidate: actual UI/core/DOM, local fixture requests only',liveServiceContact:false,modelCalls:0,results},null,2));
  console.log(JSON.stringify({passed:true,proof,results}));
}finally{await browser?.close();await new Promise(r=>server.close(r));}
