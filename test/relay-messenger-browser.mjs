import {createServer} from 'node:http';
import {readFile,mkdir,writeFile} from 'node:fs/promises';
import {resolve,extname} from 'node:path';
import assert from 'node:assert/strict';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {randomUUID} from 'node:crypto';
import {once} from 'node:events';
const {chromium}=await import(process.env.M5_NODES_PLAYWRIGHT ? pathToFileURL(process.env.M5_NODES_PLAYWRIGHT).href : 'file:///C:/Users/eMitchell109/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs');
const root=fileURLToPath(new URL('..',import.meta.url));
const proof=process.env.M5_NODES_PROOF_DIR||resolve(root,'data','relay-messenger-browser-'+randomUUID());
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
  window.fixtureChat=createRelayChat({request});window.fixtureChat.setAvailable(true);
  const lock=document.getElementById('demo-end');lock.disabled=false;
  lock.addEventListener('click',()=>window.fixtureChat.clear());
  window.fixtureBack=0;document.getElementById('tab-overview').addEventListener('click',()=>window.fixtureBack++);
  // Presentation-only recovery fixture: mirrors app.controls after an existing successful
  // admission. It never performs auth, never sends, and records clicks only.
  window.fixtureRecoveryClicks=0;
  const recovery=document.getElementById('relay-session-recovery');
  const start=document.getElementById('relay-session-start');
  start.addEventListener('click',()=>{window.fixtureRecoveryClicks++;recovery.hidden=true;window.fixtureChat.setAvailable(true);});
  window.fixtureLoseAccess=()=>{window.fixtureChat.clear();recovery.hidden=false;document.getElementById('relay-session-state').textContent='Relay access was lost. Start a fresh local session.';start.disabled=false;};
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
  for(const [width,height] of [[320,568],[390,844],[844,390],[1440,900]]){
    const page=await browser.newPage({viewport:{width,height}});
    page.setDefaultTimeout(6000);
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto('http://127.0.0.1:'+server.address().port);
    const badge=page.locator('#relay-agent-toggle'),menus=page.locator('#relay-history-toggle');
    await badge.waitFor();assert.equal(await badge.textContent(),'Choose agent');
    assert.ok(await page.locator('#relay-session-recovery').evaluate(el=>el.hidden&&el.getBoundingClientRect().height===0),'Hidden recovery occupies no space');
    assert.ok(await page.evaluate(()=>document.getElementById('relay-session-recovery').closest('.relay-messenger')!==null),'Recovery notice lives inside the full-screen messenger');
    const choose=async id=>{
      await badge.click();await page.locator('#relay-agent-drawer[open]').waitFor();
      await page.locator('#relay-agent-drawer button[data-agent-id="'+id+'"]').click();
      await page.locator('#relay-agent-drawer').waitFor({state:'hidden'});
    };
    await choose('echo');await page.locator('#relay-chat .chat-msg').first().waitFor();
    assert.equal(await badge.textContent(),'Echo');
    const input=page.locator('#relay-text');await input.fill('Unsent Echo draft');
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
    await choose('echo');
    await menus.click();await page.locator('#relay-chat-current').click();
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    await page.waitForFunction(()=>document.getElementById('relay-chat').textContent.includes('Echo message '));
    await input.fill('Unsent Echo draft');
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
    await native.evaluate(el=>el.scrollTop=0);
    const latest=page.locator('#relay-messenger-latest');await latest.waitFor({state:'visible',timeout:2000});await latest.click();
    await page.waitForFunction(()=>{const e=document.querySelector('[data-nims-history]');return e.scrollHeight-e.clientHeight-e.scrollTop<3;});
    await menus.click();await page.locator('[data-nims-new]').click();
    await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
    await page.locator('[data-nims-new-form]').waitFor({state:'visible'});
    await page.locator('[data-nims-cancel-new]').click();
    assert.equal(await nativeInput.inputValue(),'Unsent Nims draft');
    await choose('echo');assert.equal(await input.inputValue(),'Unsent Echo draft');
    const ordinary=page.locator('#relay-chat');
    await ordinary.evaluate(el=>el.scrollTop=0);await latest.waitFor({state:'visible',timeout:2000});await latest.click();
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
    const keyboard=await page.locator('#relay-form').boundingBox();
    assert.ok(keyboard.y+keyboard.height<=Math.min(360,height)+2,'Composer rises with viewport');
    await page.evaluate(()=>{visualViewport.height=260;visualViewport.offsetTop=48;visualViewport.dispatchEvent(new Event('resize'));visualViewport.dispatchEvent(new Event('scroll'));});
    await page.waitForFunction(()=>{const f=document.querySelector('.relay-messenger').getBoundingClientRect();return Math.abs(f.top-48)<2&&Math.abs(f.height-260)<2;});
    const panned=await page.locator('#relay-form').evaluate(form=>{
      const f=document.querySelector('.relay-messenger').getBoundingClientRect(),c=form.getBoundingClientRect(),t=document.getElementById('relay-chat').getBoundingClientRect();
      return {composerTop:c.top,composerBottom:c.bottom,transcriptHeight:t.height,scrollWidth:document.documentElement.scrollWidth};
    });
    assert.ok(panned.composerTop>=46&&panned.composerBottom<=308+2,'Panned ordinary composer stays inside keyboard viewport 48..308: '+JSON.stringify(panned));
    assert.ok(panned.transcriptHeight>0,'Chat viewport has positive height under keyboard viewport: '+JSON.stringify(panned));
    assert.ok(panned.scrollWidth<=width+1,'No horizontal overflow under keyboard viewport: '+JSON.stringify(panned));
    await choose('nims');assert.equal(await nativeInput.inputValue(),'Unsent Nims draft','Unsent Nims draft survives keyboard viewport switch');
    await page.locator('[data-nims-compose]').waitFor({state:'visible'});
    assert.ok(await page.locator('[data-nims-compose]').isVisible(),'Native composer present under keyboard viewport');
    const nativeCompose=await page.locator('[data-nims-compose]').evaluate(compose=>{
      const c=compose.getBoundingClientRect(),h=document.querySelector('[data-nims-history]').getBoundingClientRect();
      return {composeTop:c.top,composeBottom:c.bottom,historyHeight:h.height};
    });
    assert.ok(nativeCompose.composeTop>=46&&nativeCompose.composeBottom<=308+2,'Native composer inside keyboard viewport 48..308: '+JSON.stringify(nativeCompose));
    assert.ok(nativeCompose.historyHeight>0,'Native history has positive height under keyboard viewport: '+JSON.stringify(nativeCompose));
    await page.evaluate(()=>{visualViewport.height=innerHeight;visualViewport.offsetTop=0;visualViewport.dispatchEvent(new Event('scroll'));visualViewport.dispatchEvent(new Event('resize'));});
    await page.waitForFunction(()=>{const f=document.querySelector('.relay-messenger').getBoundingClientRect();return Math.abs(f.top)<2&&Math.abs(f.height-innerHeight)<2;});
    const restoredCompose=await page.locator('[data-nims-compose]').boundingBox();
    assert.ok(restoredCompose.y>=-2&&restoredCompose.y+restoredCompose.height<=height+2,'Native compose within restored screen: '+JSON.stringify(restoredCompose));
    assert.equal(await nativeInput.inputValue(),'Unsent Nims draft','Unsent Nims draft survives viewport restore');
    await choose('echo');assert.equal(await input.inputValue(),'Unsent Echo draft','Ordinary draft survives keyboard viewport cycle');
    await choose('nims');assert.equal(await nativeInput.inputValue(),'Unsent Nims draft','Unsent Nims draft survives for native screenshot');
    for(const origin of ['echo','nims']){
      await choose(origin);
      if(origin==='echo'){
        await menus.click();await page.locator('#relay-chat-current').click();
        await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
      }
      if(origin==='nims'){
        await menus.click();
        await page.waitForFunction(()=>!document.getElementById('nims-native-conversation').disabled);
        await page.locator('#nims-native-conversation').selectOption('11111111-1111-4111-8111-111111111111');
        await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
        await native.locator('article').first().waitFor();
        await nativeInput.fill('Lost Nims draft');
      }else{
        await page.waitForFunction(()=>document.getElementById('relay-chat').textContent.includes('Echo message '));
        await input.fill('Lost Echo draft');
      }
      await page.evaluate(()=>window.fixtureLoseAccess());
      const recoveryBox=await page.evaluate(()=>{
        const r=document.getElementById('relay-session-recovery'),b=document.getElementById('relay-session-start');
        const notice=r.getBoundingClientRect(),button=b.getBoundingClientRect(),frame=document.querySelector('.relay-messenger').getBoundingClientRect(),header=document.querySelector('.relay-messenger-header').getBoundingClientRect();
        return {visible:!r.hidden,noticeTop:notice.top,noticeBottom:notice.bottom,noticeHeight:notice.height,noticeLeft:notice.left,noticeRight:notice.right,buttonTop:button.top,buttonBottom:button.bottom,buttonWidth:button.width,buttonHeight:button.height,headerBottom:header.bottom,frameTop:frame.top,frameBottom:frame.bottom,frameLeft:frame.left,frameRight:frame.right,startDisabled:b.disabled};
      });
      assert.ok(recoveryBox.visible,'Recovery notice stays visible in the messenger for '+origin+' origin: '+JSON.stringify(recoveryBox));
      assert.ok(recoveryBox.noticeTop>=recoveryBox.headerBottom-1&&recoveryBox.noticeBottom<=recoveryBox.frameBottom+1,'Recovery notice sits inside the messenger directly under the header: '+JSON.stringify(recoveryBox));
      assert.ok(recoveryBox.noticeLeft>=recoveryBox.frameLeft-1&&recoveryBox.noticeRight<=recoveryBox.frameRight+1,'Recovery notice inside the viewport: '+JSON.stringify(recoveryBox));
      assert.ok(recoveryBox.noticeHeight>0,'Recovery notice has a real rectangle: '+JSON.stringify(recoveryBox));
      assert.equal(recoveryBox.startDisabled,false,'Recovery button enabled after access loss');
      assert.ok(recoveryBox.buttonHeight>=44&&recoveryBox.buttonWidth>=44,'Recovery button hit-testable at 44px: '+JSON.stringify(recoveryBox));
      assert.ok(recoveryBox.buttonTop>=recoveryBox.frameTop&&recoveryBox.buttonBottom<=recoveryBox.frameBottom,'Recovery button inside the viewport: '+JSON.stringify(recoveryBox));
      assert.ok(await page.locator('#relay-text').isDisabled(),'Composer stays disabled while access is lost');
      assert.ok(await page.locator('#relay-chat-agent').isDisabled(),'Agent picker stays disabled while access is lost');
      assert.equal(await input.inputValue(),'','Echo draft cleared on access loss');
      assert.equal(await nativeInput.inputValue(),'','Nims draft cleared on access loss');
      assert.equal(await ordinary.evaluate(e=>e.textContent.includes('Synthetic history')),false,'Ordinary history cleared on access loss');
      assert.equal(await native.locator('article').count(),0,'Native history cleared on access loss');
      assert.equal(await badge.textContent(),'Choose agent','Agent badge reset on access loss');
      assert.equal(await page.locator('.relay-messenger-agents button').count(),0,'No agent badges left in the picker after access loss');
      const expectedRecoveryClicks=await page.evaluate(()=>window.fixtureRecoveryClicks);
      await page.locator('#relay-session-start').click();
      await page.waitForFunction(count=>window.fixtureRecoveryClicks===count,expectedRecoveryClicks+1);
      await page.waitForFunction(()=>document.getElementById('relay-session-recovery').hidden);
      await page.waitForFunction(()=>!document.getElementById('relay-chat-agent').disabled);
      assert.ok(await page.locator('#relay-session-recovery').evaluate(el=>el.hidden&&el.getBoundingClientRect().height===0),'Restored: recovery notice hidden again and takes no space');
      assert.equal(await page.evaluate(c=>window.fixtureRecoveryClicks===c,expectedRecoveryClicks+1),true,'Recovery button handled exactly one actual click per origin');
      await choose('echo');
      await page.waitForFunction(()=>!document.getElementById('relay-text').disabled);
      await input.focus();await input.fill('Recovered Echo draft');
      assert.equal(await input.inputValue(),'Recovered Echo draft','Restored Echo composer focusable and fillable');
      assert.equal(await page.evaluate(()=>document.activeElement.id),'relay-text','Restored Echo composer focus');
      // Deliver the late native-dialog close event AFTER the user focuses input.
      // The old handler moved focus back to the header and could close a phone keyboard.
      assert.equal(await page.evaluate(id=>{
        document.getElementById(id).focus();
        for(const drawer of document.querySelectorAll('.relay-messenger-drawer'))drawer.dispatchEvent(new Event('close'));
        return document.activeElement.id;
      },'relay-text'),'relay-text','Late drawer close preserves Echo composer focus');

      await choose('nims');await menus.click();
      await page.waitForFunction(()=>!document.getElementById('nims-native-conversation').disabled);
      await page.locator('#nims-native-conversation').selectOption('11111111-1111-4111-8111-111111111111');
      await page.locator('#relay-history-drawer').waitFor({state:'hidden'});
      await native.locator('article').first().waitFor();
      assert.ok(await native.evaluate(e=>e.textContent.includes('Native fixture')),'Fixture conversation A history loaded after recovery');
      await nativeInput.focus();await nativeInput.fill('Recovered Nims draft');
      assert.equal(await nativeInput.inputValue(),'Recovered Nims draft','Restored Nims native composer focusable and fillable');
      assert.equal(await page.evaluate(()=>document.activeElement.id),'nims-message','Restored Nims composer focus');
      // Deliver the late native-dialog close event AFTER the user focuses input.
      // The old handler moved focus back to the header and could close a phone keyboard.
      assert.equal(await page.evaluate(id=>{
        document.getElementById(id).focus();
        for(const drawer of document.querySelectorAll('.relay-messenger-drawer'))drawer.dispatchEvent(new Event('close'));
        return document.activeElement.id;
      },'nims-message'),'nims-message','Late drawer close preserves Nims composer focus');

      assert.equal(await page.evaluate(()=>window.fixtureWrites.length),0,'No synthetic writes during recovery');
    }
    await choose('echo');
    await menus.click();await page.locator('#relay-chat-current').click();
    await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    for(const theme of width===390?['dark','light']:['dark']){
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);
      await page.screenshot({path:proof+'/synthetic-messenger-'+width+'-'+theme+'.png',fullPage:true});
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
    results.push({width,height,geometry,nativePickerWithoutLegacyEntry:true,bothJumpArrows:true,draftsPreserved:true,olderReadingPosition:true,savedChatSwitching:true,keyboardCheck:'simulated visualViewport event, not physical keyboard',keyboardOffsetPanCheck:'simulated visualViewport height 260/offsetTop 48, not physical-phone acceptance',nativeComposeUnderKeyboard:true,recoveryCheck:'fixture-driven loss/recovery only, no real auth tested',privacyCleared:true,newChatCancelledWithoutWrite:true,pageErrors:0});
    await page.close();
  }
  await writeFile(proof+'/BROWSER.json',JSON.stringify({passed:true,scope:'SYNTHETIC candidate: actual UI/core/DOM, local fixture requests only',liveServiceContact:false,modelCalls:0,results},null,2));
  console.log(JSON.stringify({passed:true,proof,results}));
}finally{await browser?.close();await new Promise(r=>server.close(r));}
