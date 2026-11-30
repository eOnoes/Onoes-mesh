"""Mock-only stage diagnostics tests for cloud_client_entry.qualify_selected_profiles.

No SDK, live profiles, database, subprocess, network, SSH, Docker or credentials.
Provider/module, digest, save, subprocess and held callbacks are synthetic mocks.
"""
import json,sys
import pytest

import cloud_client_entry as entry

SECRET='ORIGINAL-SECRET-CREDENTIAL-MATERIAL-leak'


class CancelHold(Exception):pass
class CancelSave(Exception):pass


class Recorder:
    def __init__(self):self.calls=[]
    def note(self,name):self.calls.append(name)


@pytest.fixture
def env(tmp_path,monkeypatch):
    home=tmp_path/'home';evidence=tmp_path/'evidence-window'
    home.mkdir();evidence.mkdir()
    config=home/'config.yaml';config.write_text('selected-config-bytes')
    plan={'evidence':str(evidence),'home':str(home),
        'selectedConfigurationSha256':entry.sha(config.read_bytes()),
        'handoffQuery':'handoff query','handoffRecordId':'record-1','minimumHandoffRevision':3,
        'gateway':{'sha256':'a'*64}}
    meta={'readerEntry':str(tmp_path/'entry.py'),'readerProfile':str(tmp_path/'profile.bin'),
        'readerProfileSha256':'b'*64,'readerPython':'/mock/python'}
    rec=Recorder()

    def held():rec.note('held');return True

    class Provider:
        def __init__(self,available=True):self.available=available
        def is_available(self):rec.note('is_available');return self.available
        def initialize(self,scope,*,hermes_home):rec.note('initialize')
        def handle_tool_call(self,name,args):
            rec.note('handle_tool_call:'+args['action']);return json.dumps({'ok':True})
    class Module:
        def __init__(self):self.provider=Provider()
        def register(self,context):
            rec.note('register')
            if self.provider is not None:context.register_memory_provider(self.provider)
    module=Module();monkeypatch.setitem(sys.modules,'onoes_mind_provider',module)

    class Child:
        def __init__(self,returncode=0,stdout=b'{"verified": true}'):
            self.returncode=returncode;self.stdout=stdout;self.stderr=b''
    def child(returncode=0,stdout=b'{"verified": true}'):return Child(returncode,stdout)
    def provider(available=True):return Provider(available)
    def fake_run(args,**kwargs):
        rec.note('subprocess')
        assert args[:3]==[meta['readerPython'],'-I','-B']
        assert args[3]=='-c'and args[4]==entry.MCP_CHECK
        assert kwargs['capture_output'] is True and kwargs['timeout']==50
        query=json.loads(args[5])
        assert query=={'entry':meta['readerEntry'],'profile':meta['readerProfile'],'sha256':meta['readerProfileSha256'],
            'query':plan['handoffQuery'],'recordId':plan['handoffRecordId'],'minimumRevision':plan['minimumHandoffRevision']}
        return Child()
    monkeypatch.setattr(entry.subprocess,'run',fake_run)
    saved=[]
    monkeypatch.setattr(entry,'save',lambda path,value,**kw:saved.append((str(path),value)))
    return dict(plan=plan,meta=meta,rec=rec,held=held,evidence=evidence,saved=saved,monkeypatch=monkeypatch,
        home=home,config=config,module=module,provider=provider,child=child)


def run(env,**kwargs):return entry.qualify_selected_profiles(env['plan'],env['meta'],env['held'],**kwargs)


def test_success_matches_with_and_without_diagnostics(env):
    a=run(env);rec_a=list(env['rec'].calls);saved_a=list(env['saved'])
    env['rec'].calls.clear();env['saved'].clear()
    b=run(env,diagnostics=True);rec_b=list(env['rec'].calls)
    assert a==b=={'verified':True,'privateProviderReadback':True,'sharedMcpReadback':True,'modelCalls':0}
    assert rec_a==rec_b==['held','register','is_available','initialize','handle_tool_call:recall','subprocess','held']
    assert 'handle_tool_call:remember'not in rec_b and 'handle_tool_call:correct'not in rec_b \
        and 'handle_tool_call:forget'not in rec_b
    assert env['saved'][-1][0]==str(env['evidence']/'HELD-QUALIFICATION.json')
    receipt=env['saved'][-1][1]
    assert receipt=={'schema':'onoes-cloud-held-qualification/v1','planSha256':'a'*64,'verified':True,
        'hostReadback':True,'clientReadback':True,'sharedMcpReadback':True,'modelCalls':0}
    assert saved_a[-1][1]==receipt


@pytest.mark.parametrize('stage',entry.QUALIFICATION_STAGES)
def test_stage_forced_failures_report_fixed_stage(env,stage):
    m=env['monkeypatch'];rec=env['rec'];module=env['module']
    if stage=='boundary':
        m.setattr(entry,'digest',lambda path:(_ for _ in ()).throw(ValueError(SECRET)))
    elif stage=='private-provider':
        module.provider=env['provider'](available=False)
    elif stage=='private-initialize':
        module.provider.initialize=lambda *a,**k:(_ for _ in ()).throw(RuntimeError(SECRET))
    elif stage=='private-recall':
        module.provider.handle_tool_call=lambda *a,**k:json.dumps({'ok':False})
    elif stage=='shared-mcp':
        m.setattr(entry.subprocess,'run',lambda *a,**k:(_ for _ in ()).throw(entry.subprocess.TimeoutExpired(SECRET,50)))
    else:
        m.setattr(entry,'save',lambda path,value,**kw:(_ for _ in ()).throw(OSError(SECRET)))
    with pytest.raises(entry.ClientQualificationHeld) as info:run(env,diagnostics=True)
    assert info.value.qualification_stage==stage
    assert SECRET not in str(info.value)and SECRET not in repr(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__ is True
    if stage=='receipt':assert rec.calls[-1]=='held'  # final hold ran before the failing save


def test_unavailable_provider_guard_still_refused_without_diagnostics(env):
    env['module'].provider=env['provider'](available=False)
    with pytest.raises(entry.ClientHeld) as info:run(env)
    assert type(info.value) is entry.ClientHeld
    assert 'is_available'in env['rec'].calls and 'subprocess'not in env['rec'].calls


def test_malformed_provider_registration_refused(env):
    env['module'].provider=None  # registers nothing -> exact-1 guard fails
    with pytest.raises(entry.ClientQualificationHeld) as info:run(env,diagnostics=True)
    assert info.value.qualification_stage=='private-provider'


def test_two_providers_registration_refused(env):
    module=env['module']
    module.register=lambda context:(context.register_memory_provider(env['provider']()),
        context.register_memory_provider(env['provider']()))
    with pytest.raises(entry.ClientQualificationHeld) as info:run(env,diagnostics=True)
    assert info.value.qualification_stage=='private-provider'


def test_false_recall_guard_refused(env):
    env['module'].provider.handle_tool_call=lambda *a,**k:json.dumps({'ok':False})
    with pytest.raises(entry.ClientQualificationHeld) as info:run(env,diagnostics=True)
    assert info.value.qualification_stage=='private-recall'


@pytest.mark.parametrize('returncode,stdout',[(1,b''),(1,b'{"messagesAndLocalsExcluded": true}'),(0,b'not-json'),(0,b'{"verified":false}')])
def test_mcp_nonzero_and_bad_json_refused(env,returncode,stdout):
    env['monkeypatch'].setattr(entry.subprocess,'run',
        lambda *a,**k:env['child'](returncode,stdout))
    with pytest.raises(entry.ClientQualificationHeld) as info:run(env,diagnostics=True)
    assert info.value.qualification_stage=='shared-mcp'


def test_false_final_hold_never_accepted(env):
    def held_false():env['rec'].note('held');return False
    with pytest.raises(entry.ClientQualificationHeld) as info:
        entry.qualify_selected_profiles(env['plan'],env['meta'],held_false,diagnostics=True)
    assert info.value.qualification_stage=='boundary'  # initial guard rejects an unconfirmed hold
    assert not (env['evidence']/'HELD-QUALIFICATION.json').exists()
    assert env['saved']==[]


@pytest.mark.parametrize('diagnostics',(False,True))
def test_false_final_hold_after_recall_never_accepted(env,diagnostics):
    calls=[]
    def held_twice():
        calls.append('held');return len(calls)==1  # initial hold confirmed, final hold refused
    with pytest.raises(entry.ClientHeld) as info:
        entry.qualify_selected_profiles(env['plan'],env['meta'],held_twice,diagnostics=diagnostics)
    if diagnostics:
        assert info.value.qualification_stage=='receipt'
    else:
        assert type(info.value) is entry.ClientHeld
    assert calls==['held','held'] and env['rec'].calls==['register','is_available','initialize','handle_tool_call:recall','subprocess']
    assert env['saved']==[]  # save is mocked; the refused final hold means no receipt value reached save


def test_default_false_preserves_original_exception_type(env):
    env['monkeypatch'].setattr(entry,'digest',lambda path:(_ for _ in ()).throw(KeyError(SECRET)))
    with pytest.raises(KeyError):run(env)
    with pytest.raises(entry.ClientQualificationHeld) as info:run(env,diagnostics=True)
    assert info.value.qualification_stage=='boundary'and SECRET not in str(info.value)


def test_invalid_stage_refused():
    for bad in ('unknown','BOUNDARY',None,3):
        with pytest.raises(entry.ClientHeld):entry.ClientQualificationHeld(bad)
    for good in entry.QUALIFICATION_STAGES:
        error=entry.ClientQualificationHeld(good)
        assert error.qualification_stage==good and isinstance(error,entry.ClientHeld)
        assert 'unknown'not in str(error)


@pytest.mark.parametrize('bad',(0,1,'false',None,[],1.0))
def test_nonbool_diagnostics_refused(env,bad):
    with pytest.raises(entry.ClientHeld):run(env,diagnostics=bad)
    assert env['rec'].calls==[]  # refused before any operation


def test_boundary_held_and_meta_guards_run(env):
    def held_false():env['rec'].note('held');return False
    with pytest.raises(entry.ClientQualificationHeld) as info:
        entry.qualify_selected_profiles(env['plan'],env['meta'],held_false,diagnostics=True)
    assert info.value.qualification_stage=='boundary'and env['rec'].calls==['held']
    with pytest.raises(entry.ClientHeld):
        entry.qualify_selected_profiles(env['plan'],'not-a-dict',env['held'])


@pytest.mark.parametrize('diagnostics',(False,True))
@pytest.mark.parametrize('exception_type',(KeyboardInterrupt,SystemExit))
def test_cancellation_is_never_reclassified(env,diagnostics,exception_type):
    def cancelled(*args,**kwargs):
        raise exception_type()
    env['module'].provider.initialize=cancelled
    with pytest.raises(exception_type):
        run(env,diagnostics=diagnostics)
    assert env['saved']==[]
