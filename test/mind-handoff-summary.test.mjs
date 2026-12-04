import test from 'node:test';
import assert from 'node:assert/strict';
import {handoffSummary} from '../public/mind-handoff-summary.mjs';
function row(document={},record={}){
 const d={schema:'onoes-handoff/v1',author:'nims',handoff_id:'nims/fixture/current',project_id:'fixture',revision:17,next_action:'Read the current plan',updated_at:'2026-12-04T20:00:00Z',...document};
 return {record_id:'record:fixture',revision_id:901,project_id:'fixture',kind:'project_fact',source_class:'agent_handoff',claim:JSON.stringify(d),provenance:[{type:'handoff',ref:'fixture.md',content_hash:'abc',ignored:'UNRELATED_MARKER'}],ignored:'UNRELATED_MARKER',...record};
}
test('projects document and database revisions separately with source evidence',()=>{
 const input=row();assert.deepEqual(handoffSummary(input),{id:'record:fixture',recordRevision:901,handoffId:'nims/fixture/current',projectId:'fixture',author:'nims',documentRevision:17,nextAction:'Read the current plan',updatedAt:'2026-12-04T20:00:00Z',provenance:[{type:'handoff',ref:'fixture.md',content_hash:'abc'}]});
});
test('does not mutate or retain provenance references',()=>{
 const input=row();const before=JSON.stringify(input);Object.freeze(input.provenance[0]);Object.freeze(input.provenance);Object.freeze(input);
 const result=handoffSummary(input);assert.equal(JSON.stringify(input),before);assert.notEqual(result.provenance,input.provenance);assert.notEqual(result.provenance[0],input.provenance[0]);assert.doesNotMatch(JSON.stringify(result),/UNRELATED_MARKER/);
});
test('ignores non-record values without throwing',()=>{
 for(const input of [null,undefined,[],true,4,'record'])assert.equal(handoffSummary(input),null);
});
test('rejects ordinary facts and other source classes',()=>{
 assert.equal(handoffSummary(row({}, {kind:'private_fact'})),null);assert.equal(handoffSummary(row({}, {source_class:'chat'})),null);
});
test('rejects invalid claim encoding shapes and bad JSON',()=>{
 for(const claim of [null,{},[],true,4,'','not JSON','null','[]','4','"text"'])assert.equal(handoffSummary(row({}, {claim})),null);
});
test('applies UTF8 byte limit before projection',()=>{
 assert.equal(handoffSummary(row({ignored:'🟩'.repeat(8200)})),null);
});
test('requires the handoff schema and exact project match',()=>{
 assert.equal(handoffSummary(row({schema:'other/v1'})),null);assert.equal(handoffSummary(row({project_id:'another-project'})),null);
});
test('requires positive safe document and record revisions',()=>{
 for(const value of [null,true,false,0,-1,1.5,'17',Number.MAX_SAFE_INTEGER+1]){
  assert.equal(handoffSummary(row({revision:value})),null);assert.equal(handoffSummary(row({}, {revision_id:value})),null);
 }
});
test('requires bounded nonblank identifiers and next action',()=>{
 for(const [field,max] of [['author',64],['handoff_id',256],['project_id',128],['next_action',4096]]){
  for(const value of [null,4,[],{},'', '  ','x'.repeat(max+1)])assert.equal(handoffSummary(row({[field]:value})),null);
 }
 for(const value of ['', '  ',null,'x'.repeat(257)])assert.equal(handoffSummary(row({}, {record_id:value})),null);
});
test('supports empty or bounded provenance and drops extra fields',()=>{
 assert.deepEqual(handoffSummary(row({}, {provenance:[]})).provenance,[]);
 assert.deepEqual(handoffSummary(row({}, {provenance:[{type:'',ref:'',content_hash:'',extra:'discard'}]})).provenance,[{type:'',ref:'',content_hash:''}]);
 assert.equal(handoffSummary(row({}, {provenance:Array.from({length:101},()=>({type:'x',ref:'y',content_hash:'z'}))})),null);
});
test('rejects malformed provenance',()=>{
 for(const provenance of [null,{},'x',[null],[[]],[{type:4,ref:'x',content_hash:'y'}],[{type:'x',ref:'x'}],[{type:'x',ref:'x'.repeat(4097),content_hash:'y'}]])assert.equal(handoffSummary(row({}, {provenance})),null);
});
test('uses supplied timestamp fallback without inventing one',()=>{
 assert.equal(handoffSummary(row({updated_at:null,prepared_at:'prepared'})).updatedAt,'prepared');
 assert.equal(handoffSummary(row({updated_at:' ',prepared_at:'prepared'})).updatedAt,'prepared');
 assert.equal(handoffSummary(row({updated_at:4,prepared_at:'x'.repeat(101)})).updatedAt,null);
});
test('returns descriptive strings without executing them',()=>{
 delete globalThis.unexpectedAction;
 const text='<script>globalThis.unexpectedAction=true</script>';
 assert.equal(handoffSummary(row({next_action:text})).nextAction,text);assert.equal(globalThis.unexpectedAction,undefined);
});
test('works without Node Buffer in the browser-facing projection',()=>{
 const previous=globalThis.Buffer;
 try{globalThis.Buffer=undefined;assert.equal(handoffSummary(row()).author,'nims');}finally{globalThis.Buffer=previous;}
});
