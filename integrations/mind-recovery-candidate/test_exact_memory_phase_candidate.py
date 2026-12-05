"""Independent behavior/race tests for the finite exact-generation core."""
import ast
import builtins
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

OUT=Path(__file__).resolve().parent
SOURCE=OUT/'exact_memory_phase_candidate.py'
raw=SOURCE.read_bytes();text=raw.decode('utf-8-sig');tree=ast.parse(text)
ERROR='Exact memory transition held; preserve the same attempt.'
if len(text.encode())>11000 or any(isinstance(n,ast.Assert) for n in ast.walk(tree)):
    raise RuntimeError('Controller static size/optimized validation contract failed')
for node in tree.body:
    if isinstance(node,ast.Import):
        if any(n.name not in {'pathlib','re'} for n in node.names):raise RuntimeError('Unexpected import')
    elif isinstance(node,ast.ImportFrom):
        if node.module not in {'pathlib','re'}:raise RuntimeError('Unexpected import')
    elif isinstance(node,ast.FunctionDef):
        if node.decorator_list:raise RuntimeError('Unexpected decorator')
    elif isinstance(node,ast.Assign):
        try:ast.literal_eval(node.value)
        except ValueError:
            call=node.value
            if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Attribute) or not isinstance(call.func.value,ast.Name) or call.func.value.id!='re' or call.func.attr!='compile':raise RuntimeError('Unexpected top-level call')
            for arg in call.args:ast.literal_eval(arg)
    elif isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str):pass
    else:raise RuntimeError('Unexpected module effect')
for n in ast.walk(tree):
    if isinstance(n,ast.Call):
        name=n.func.id if isinstance(n.func,ast.Name) else n.func.attr if isinstance(n.func,ast.Attribute) else ''
        pure_regex=isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=='re' and n.func.attr=='compile'
        if not pure_regex and name in {'eval','exec','compile','__import__','print','input','open','read_bytes','read_text','write_bytes','write_text','unlink','mkdir','rename','rmdir','chmod','Popen','run','terminate','kill','request_stop'}:
            raise RuntimeError('Unauthorized core operation: '+name)
namespace={'__name__':'memory_controller_qa'}
exec(compile(tree,str(SOURCE),'exec'),namespace)
controller=namespace['control_memory']

class Fixture:
    def __init__(self,root):
        self.root=root;self.events=[];self.writes={};self.states={};self.calls={};self.clock=0.;self.after_state=None;self.before_write=None;self.never_stop=False;self.failure_at=None;self.native_error=None;self.override_marker=None
        self.plan=dict(schema='onoes-exact-memory-phase/v1',operation='stop',intentPath=str(root/'stop-intent.json'),targets=[])
        self.services={};self.metadata=set()
        for i,kind in enumerate(('writer','reader')):
            profile=root/(kind+'-profile.json');approval=root/(kind+'-approval.json')
            profile.write_text(json.dumps({'kind':kind}),encoding='utf8');approval.write_text('{}',encoding='utf8');self.metadata.update((profile,approval))
            expected=dict(pid=100+i,creationTicks=1000+i,runId=('a' if kind=='writer' else 'b')*32)
            target=dict(kind=kind,profilePath=str(profile),profileSha256=self.digest(profile),approvalPath=str(approval),approvalSha256=self.digest(approval),expected=expected)
            self.plan['targets'].append(target)
            p={key:str(root/(kind+'-'+key)) for key in ('stopPath','readyPath','attemptPath')}
            base={key:str(root/(kind+'-'+key)) for key in ('credentialPath','outcomePath','terminalPath','keyEnrollmentPath','authorityBindingPath','historyPath')}
            self.states[kind]=dict(expected,state='running',ready=True,processLive=True,token='SYNTHETIC-DO-NOT-LEAK',privateMemory='not output')
            self.calls[kind]=0
            def checked(profile,pin,approval,*,kind=kind,p=p,base=base):
                self.events.append(('checked',kind))
                if self.native_error:raise RuntimeError(self.native_error)
                return copy.deepcopy(p),copy.deepcopy(base),object()
            def state(profile,pin,approval,*,kind=kind):
                self.calls[kind]+=1;self.events.append(('state',kind))
                if self.after_state:self.after_state(kind,self.calls[kind])
                return copy.deepcopy(self.states[kind])
            def stop_target(profile,run,*,kind=kind):
                self.events.append(('stop_target',kind))
                if self.override_marker:return self.override_marker(kind,profile,run)
                path=Path(profile['stopPath']);return path.with_name(path.name+'.'+run)
            self.services[kind]=types.SimpleNamespace(checked_profile=checked,service_state=state,stop_target=stop_target,profile=p,base=base)

    def digest(self,path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def hash_file(self,path):
        path=Path(path)
        if path not in self.metadata:raise AssertionError('Core attempted to hash protected data')
        self.events.append(('hash',path.name));return self.digest(path)

    def write_once(self,path,body):
        path=Path(path)
        if self.before_write:self.before_write(path,body)
        if path in self.writes or path.exists():raise FileExistsError('Synthetic exclusive intent/marker already exists')
        if self.failure_at and self.failure_at(path,body):raise RuntimeError('SYNTHETIC-WRITE-FAILURE')
        self.writes[path]=copy.deepcopy(body);self.events.append(('write',path.name))
        if body.get('stop') is True and not self.never_stop:
            for state in self.states.values():
                if body['runId']==state['runId'] and (body['pid'],body['creationTicks'])==(state['pid'],state['creationTicks']):state.update(state='stopped',processLive=False,ready=False)

    def sleep(self,seconds):
        if seconds!=.2:raise AssertionError('Unexpected polling interval')
        self.clock+=seconds

    def invoke(self):
        original_open=Path.open;original_builtin=builtins.open
        def guard(path,args,kwargs):
            mode=kwargs.get('mode',args[0] if args else 'r')
            if Path(path) not in self.metadata or any(x in mode for x in 'wax+'):
                raise AssertionError('Core attempted direct protected IO')
        def opened(path,*args,**kwargs):guard(path,args,kwargs);return original_open(path,*args,**kwargs)
        def builtin(path,*args,**kwargs):guard(path,args,kwargs);return original_builtin(path,*args,**kwargs)
        with patch.object(Path,'open',opened),patch.object(builtins,'open',builtin):
            return controller(self.plan,self.services,plan_sha256=getattr(self,'plan_sha256','c'*64),hash_file=self.hash_file,write_once=self.write_once,monotonic=lambda:self.clock,sleep=self.sleep)

class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='mesh-exact-memory-core-');self.addCleanup(self.temp.cleanup)
        self.f=Fixture(Path(self.temp.name).resolve())

    def rejected(self):
        with self.assertRaises(ValueError) as error:self.f.invoke()
        self.assertEqual(str(error.exception),ERROR)

    def test_observe_no_writes_or_stop_targets(self):
        f=self.f;f.plan.update(operation='observe',intentPath=None);result=f.invoke()
        self.assertEqual(result['status'],'observed');self.assertFalse(result['automaticRetry']);self.assertEqual(f.writes,{})
        self.assertFalse(any(e[0]=='stop_target' for e in f.events))
        self.check_redacted(result)

    def check_redacted(self,result):
        self.assertEqual(set(result),{'schema','status','automaticRetry','targets'})
        self.assertEqual(result['schema'],'onoes-exact-memory-phase-result/v1')
        self.assertEqual([t['kind'] for t in result['targets']],['writer','reader'])
        for target in result['targets']:self.assertEqual(set(target),{'kind','profileSha256','pid','creationTicks','runId','state','ready','processLive'})
        serialized=json.dumps(result);self.assertNotIn('SYNTHETIC-DO-NOT-LEAK',serialized);self.assertNotIn(str(self.f.root),serialized)

    def test_stop_intent_then_only_two_exact_markers(self):
        f=self.f;f.plan['targets'].reverse();result=f.invoke()
        self.assertEqual(result['status'],'stopped');self.check_redacted(result)
        writes=list(f.writes.items());self.assertEqual(len(writes),3)
        self.assertEqual(writes[0][0],Path(f.plan['intentPath']));self.assertEqual(writes[0][1]['planSha256'],'c'*64)
        for (path,body),kind in zip(writes[1:],('writer','reader')):
            target=next(t for t in f.plan['targets'] if t['kind']==kind)
            self.assertEqual(body,dict(profileSha256=target['profileSha256'],**target['expected'],stop=True))
            self.assertEqual(path.name,kind+'-stopPath.'+target['expected']['runId'])
        first_write=next(i for i,e in enumerate(f.events) if e[0]=='write')
        self.assertIn(('checked','reader'),f.events[:first_write]);self.assertIn(('checked','writer'),f.events[:first_write])

    def test_either_unready_prevents_all_writes(self):
        self.f.states['reader']['ready']=False;self.rejected();self.assertEqual(self.f.writes,{})

    def test_initial_identity_change_prevents_all_writes(self):
        self.f.states['reader']['creationTicks']+=1;self.rejected();self.assertEqual(self.f.writes,{})

    def test_corrupt_profile_digest_prevents_all_writes(self):
        self.f.plan['targets'][0]['profileSha256']='0'*64;self.rejected();self.assertEqual(self.f.writes,{})

    def test_corrupt_approval_digest_prevents_all_writes(self):
        self.f.plan['targets'][1]['approvalSha256']='0'*64;self.rejected();self.assertEqual(self.f.writes,{})

    def test_boolean_identity_rejected(self):
        self.f.plan['targets'][0]['expected']['pid']=True;self.rejected();self.assertEqual(self.f.writes,{})

    def test_extra_plan_key_rejected(self):
        self.f.plan['allowKill']=True;self.rejected();self.assertEqual(self.f.writes,{})

    def test_extra_target_key_rejected(self):
        self.f.plan['targets'][0]['token']='not accepted';self.rejected();self.assertEqual(self.f.writes,{})

    def test_duplicate_kind_rejected(self):
        self.f.plan['targets'][1]['kind']='writer';self.rejected();self.assertEqual(self.f.writes,{})

    def test_same_actor_cannot_fill_two_roles(self):
        self.f.plan['targets'][1]['expected'].update({k:self.f.plan['targets'][0]['expected'][k] for k in ('pid','creationTicks')});self.rejected();self.assertEqual(self.f.writes,{})

    def test_existing_intent_no_marker_writes(self):
        Path(self.f.plan['intentPath']).write_text('prior',encoding='utf8');self.rejected();self.assertEqual(self.f.writes,{})

    def test_intent_cannot_overwrite_metadata(self):
        self.f.plan['intentPath']=self.f.plan['targets'][0]['approvalPath'];self.rejected();self.assertEqual(self.f.writes,{})

    def test_marker_cannot_overwrite_protected_credential(self):
        self.f.override_marker=lambda kind,p,run:Path(self.f.services[kind].base['credentialPath']);self.rejected();self.assertEqual(self.f.writes,{})

    def test_missing_intent_parent_prevents_writes(self):
        self.f.plan['intentPath']=str(self.f.root/'missing'/'intent.json');self.rejected();self.assertEqual(self.f.writes,{})

    def test_readiness_race_preserves_intent_and_first_marker(self):
        f=self.f
        def hook(kind,count):
            if kind=='reader' and count>=2:f.states[kind]['runId']='d'*32
        f.after_state=hook;self.rejected()
        self.assertEqual(len(f.writes),2);self.assertTrue(f.states['reader']['processLive'])
        self.assertFalse(any(b.get('runId')=='d'*32 for b in f.writes.values()))

    def test_race_after_last_read_only_marks_old_generation(self):
        f=self.f
        def hook(path,body):
            if body.get('stop') and body['runId']=='b'*32:f.states['reader']['runId']='d'*32
        f.before_write=hook;self.rejected();self.assertTrue(f.states['reader']['processLive'])
        self.assertEqual([b['runId'] for b in f.writes.values() if b.get('stop')],['a'*32,'b'*32])

    def test_partial_write_failure_keeps_intent_no_resend(self):
        f=self.f;f.failure_at=lambda path,body:body.get('stop') is True
        self.rejected();self.assertEqual(len(f.writes),1);self.rejected();self.assertEqual(len(f.writes),1)

    def test_terminal_state_required_not_just_dead_pid(self):
        f=self.f
        def hook(path,body):
            if body.get('stop'):
                for state in f.states.values():state.update(processLive=False,ready=False)
        f.before_write=hook;f.never_stop=True;self.rejected()

    def test_timeout_never_resends_or_kills(self):
        f=self.f;f.never_stop=True;self.rejected();self.assertEqual(len(f.writes),3)
        self.assertGreaterEqual(f.clock,90);self.assertLessEqual(f.clock,90.4)

    def test_native_error_sanitized(self):
        self.f.native_error='PRIVATE-NATIVE-DETAIL';self.rejected();self.assertEqual(self.f.writes,{})

    def test_noncanonical_plan_path_rejected(self):
        self.f.plan['intentPath']=str(self.f.root/'..'/self.f.root.name/'intent.json');self.rejected();self.assertEqual(self.f.writes,{})

    def test_observe_cannot_carry_stop_intent(self):
        self.f.plan['operation']='observe';self.rejected();self.assertEqual(self.f.writes,{})

    def test_plan_digest_must_not_accept_trailing_newline(self):
        self.f.plan_sha256='c'*64+'\n';self.rejected();self.assertEqual(self.f.writes,{})

    def test_invalid_run_id_rejected_before_native_calls(self):
        self.f.plan['targets'][0]['expected']['runId']='a'*32+'\n';self.rejected()
        self.assertFalse(any(e[0]=='checked' for e in self.f.events));self.assertEqual(self.f.writes,{})

    def test_stop_uses_only_precomputed_marker_paths(self):
        self.f.invoke();self.assertEqual(len([e for e in self.f.events if e[0]=='stop_target']),2)

    def test_final_result_cannot_label_running_state_stopped(self):
        f=self.f
        def hook(kind,count):
            if kind=='reader' and count>=4:f.states[kind].update(state='running',ready=True,processLive=True)
        f.after_state=hook;self.rejected()

    def test_no_undefined_globals(self):
        import symtable
        symbols=symtable.symtable(text,str(SOURCE),'exec')
        def visit(table):
            for symbol in table.get_symbols():
                if symbol.is_global() and symbol.is_referenced():self.assertTrue(symbol.get_name() in namespace or hasattr(builtins,symbol.get_name()),symbol.get_name())
            for child in table.get_children():visit(child)
        for child in symbols.get_children():visit(child)

if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ControllerTests))
    report=dict(tests=result.testsRun,passed=result.wasSuccessful(),failures=len(result.failures),errors=len(result.errors),sourceSha256=hashlib.sha256(raw).hexdigest(),sourceBytes=len(raw),optimized=bool(sys.flags.optimize),nativeRolesStarted=0,liveRuntimeChanged=False,modelCalls=0)
    print(json.dumps(report))
    sys.exit(not result.wasSuccessful())
