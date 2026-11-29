"""Explicit renewal phase authority, synthetic commands only."""
import hashlib,json as _json,os,shlex,sys
from pathlib import Path
import pytest

sys.path[:0]=[os.environ['MIND_SOURCE'],str(Path(os.environ['MIND_TEST_SOURCE'])/'tests'),
    os.environ['MESH_PROVIDER_SOURCE']]
import cloud_phase_runner
from cloud_phase_runner import NativePhases,PhaseTransportHeld
# TEST ONLY: the sibling fixture intentionally substitutes a synthetic allowed-recipe
# pin in-process (see bind() monkeypatch below) while execute_once is recorded. This
# is not a production APPROVED_SSH_SHA256 change and not a real route proof; the real
# pin and SSH recipe stay untouched, and no new commands/transport/source authority.
# Reuse the real pinned SSH fixture from the existing read-only test.
from test_cloud_phase_runner import SYNTHETIC_APPROVED_SSH,ssh_pin,recording_execute

RENEWAL_SCHEMA='onoes-cloud-renewal-window/v1'
RENEWAL_AUTH={'schema':'onoes-cloud-install-authorization/v3','owner':'Eddie',
    'decision':'approve_cyony_existing_home_and_mesh_reader_renewal_window'}
OLD_AUTH={'schema':'onoes-cloud-install-authorization/v1','owner':'Eddie',
    'decision':'approve_cyony_private_home_and_mesh_reader'}


@pytest.fixture(autouse=True)
def fixture_working_directory(tmp_path,monkeypatch):
    # New transport tests never use the repository as a scratch directory.
    monkeypatch.chdir(tmp_path)


def renewal_plan():
    def side(entry):
        return {'entryPath':'/opt/data/synthetic/'+entry,
            'planPath':'/opt/data/synthetic/'+entry.removesuffix('_entry.py')+'-plan.json',
            'planSha256':'b'*64,'authorizationPath':'/opt/data/synthetic/authorization.json'}
    # Distinct synthetic pin for the ORIGINAL client descriptor so a command
    # carrying the new client's plan/auth descriptor is distinguishable.
    return {'schema':RENEWAL_SCHEMA,'agentId':'cyony','readerPrincipal':'context-cyony',
        'sharedProject':'onoes-mesh','modelCalls':0,'maintenanceTask':'ONOes Mesh Workroom Recovery',
        'remote':{'sshArgv':list(SYNTHETIC_APPROVED_SSH),'sshArgvSha256':ssh_pin(SYNTHETIC_APPROVED_SSH),
            'containerId':'c'*64,'python':'/opt/hermes/.venv/bin/python3',
            'gateway':side('cloud_gateway_entry.py'),'client':side('cloud_client_renewal_entry.py'),
            'originalClient':dict(side('cloud_client_entry.py'),planSha256='d'*64)}}


def bind(plan_body,monkeypatch,evidence,auth=None,plan_sha256=None):
    """Bind the plan to its own SHA; the approved pin stays the fixture value."""
    sha=plan_sha256 or hashlib.sha256(_json.dumps(plan_body,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    monkeypatch.setattr(cloud_phase_runner,'APPROVED_SSH_SHA256',ssh_pin(SYNTHETIC_APPROVED_SSH))
    body=dict(auth if auth is not None else RENEWAL_AUTH);body['planSha256']=sha
    return NativePhases(plan_body,sha,body,evidence)


def inner_command(argv):return shlex.split(argv[-1])


def test_new_constructor_accepts_exact_v3_auth_without_side_effects(tmp_path,monkeypatch):
    calls=recording_execute(monkeypatch)
    phases=bind(renewal_plan(),monkeypatch,tmp_path/'evidence')
    assert phases.renewal is True and calls==[] and not (tmp_path/'evidence').exists()
    assert phases.plan['schema']==RENEWAL_SCHEMA


@pytest.mark.parametrize('swap',('new-plan-old-auth','old-plan-new-auth','legacy-key-none','legacy-key-present','bool-model-calls'))
def test_renewal_auth_never_crosses_with_legacy(tmp_path,monkeypatch,swap):
    calls=recording_execute(monkeypatch);evidence=tmp_path/'evidence'
    if swap in ('new-plan-old-auth','legacy-key-none','legacy-key-present','bool-model-calls'):
        plan=renewal_plan()
        if swap=='legacy-key-none':plan['legacyCasePolicy']=None
        elif swap=='legacy-key-present':plan['legacyCasePolicy']={'path':'/opt/data/synthetic/case.json','sha256':'d'*64,'originalAttempts':2}
        elif swap=='bool-model-calls':plan['modelCalls']=False
        auth=None if swap!='new-plan-old-auth' else OLD_AUTH
        with pytest.raises(PhaseTransportHeld):bind(plan,monkeypatch,evidence,auth=auth)
    else:
        plan={'schema':'onoes-cloud-install-window/v1','agentId':'cyony','readerPrincipal':'context-cyony',
            'sharedProject':'onoes-mesh','modelCalls':0,'maintenanceTask':'ONOes Mesh Workroom Recovery'}
        sha=hashlib.sha256(_json.dumps(plan,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        body=dict(RENEWAL_AUTH);body['planSha256']=sha
        with pytest.raises(PhaseTransportHeld):NativePhases(plan,sha,body,evidence)
    assert calls==[]


@pytest.mark.parametrize('kind,phase,denied',(('owner','renew',False),('owner','revoke-renewed',False),
    ('owner','admit',True),('windows','retire-old',False)))
def test_new_owner_renews_only_and_pinned_entry_unchanged(tmp_path,monkeypatch,kind,phase,denied):
    calls=recording_execute(monkeypatch)
    plan=renewal_plan()
    entry=str(tmp_path/('cloud_owner_entry.py' if kind=='owner' else 'cloud_windows_entry.py'))
    Path(entry).write_text('synthetic pinned entry, never executed')
    Path(tmp_path/'sub-plan.json').write_text('synthetic');Path(tmp_path/'auth.json').write_text('synthetic')
    plan_sha=hashlib.sha256(Path(tmp_path/'sub-plan.json').read_bytes()).hexdigest()
    plan[kind]={'entryPath':entry,'entrySha256':hashlib.sha256(Path(entry).read_bytes()).hexdigest(),
        'planPath':str(tmp_path/'sub-plan.json'),
        # local() hashes the real plan file; never substitute a fixed fake digest.
        'planSha256':plan_sha,'authorizationPath':str(tmp_path/'auth.json')}
    py=str(Path(sys.executable).resolve());plan['python']=py;plan['pythonSha256']=hashlib.sha256(Path(py).read_bytes()).hexdigest()
    phases=bind(plan,monkeypatch,tmp_path/'evidence')
    if denied:
        with pytest.raises(PhaseTransportHeld):phases.local(kind,phase,label=kind+'-'+phase)
        assert calls==[]
    else:
        phases.local(kind,phase,label=kind+'-'+phase)
        call=calls[0]
        assert call['argv']==[py,'-I','-B',entry,phase,plan[kind]['planPath'],plan_sha,plan[kind]['authorizationPath']]
        assert call['timeout']==(600 if kind=='windows' and phase=='retire-old' else 180)


def test_old_mode_owner_renew_denied_admit_allowed(tmp_path,monkeypatch):
    calls=recording_execute(monkeypatch)
    plan={'schema':'onoes-cloud-install-window/v1','agentId':'cyony','readerPrincipal':'context-cyony',
        'sharedProject':'onoes-mesh','modelCalls':0,'maintenanceTask':'ONOes Mesh Workroom Recovery'}
    plan['remote']={'sshArgv':list(SYNTHETIC_APPROVED_SSH),'sshArgvSha256':ssh_pin(SYNTHETIC_APPROVED_SSH),
        'containerId':'c'*64,'python':'/opt/hermes/.venv/bin/python3'}  # renewal schema must never reach old auth
    entry=str(tmp_path/'cloud_owner_entry.py');Path(entry).write_text('synthetic pinned entry, never executed')
    plan['owner']={'entryPath':entry,'entrySha256':hashlib.sha256(Path(entry).read_bytes()).hexdigest(),
        'planPath':str(tmp_path/'sub-plan.json'),'planSha256':hashlib.sha256(b'synthetic').hexdigest(),'authorizationPath':str(tmp_path/'auth.json')}
    Path(tmp_path/'sub-plan.json').write_text('synthetic');Path(tmp_path/'auth.json').write_text('synthetic')
    py=str(Path(sys.executable).resolve());plan['python']=py;plan['pythonSha256']=hashlib.sha256(Path(py).read_bytes()).hexdigest()
    sha=hashlib.sha256(_json.dumps(plan,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    phases=NativePhases(plan,sha,dict(OLD_AUTH,planSha256=sha),tmp_path/'evidence')
    assert phases.renewal is False
    with pytest.raises(PhaseTransportHeld):phases.local('owner','renew',label='old-renew')
    assert calls==[]
    phases.local('owner','admit',label='old-admit')
    assert calls[0]['argv'][4]=='admit' and calls[0]['argv'][6]==hashlib.sha256(b'synthetic').hexdigest() and calls[0]['timeout']==180


@pytest.mark.parametrize('phase',('materialize','deliver','select','qualify-held','restore'))
def test_new_client_phase_selects_only_its_fixed_descriptor(tmp_path,monkeypatch,phase):
    calls=recording_execute(monkeypatch)
    phases=bind(renewal_plan(),monkeypatch,tmp_path/'evidence')
    phases.remote('client',phase,label='client-'+phase)
    inner=inner_command(calls[0]['argv'])
    assert calls[0]['argv'][:-1]==SYNTHETIC_APPROVED_SSH
    assert inner[:7]==['docker','exec','--user','10000:10000','-i','c'*64,'/opt/hermes/.venv/bin/python3']
    assert inner[7:9]==['-I','-B'] and Path(inner[9]).name=='cloud_client_renewal_entry.py'
    assert inner[10]==phase and calls[0]['private_stdout'] is False


def test_new_qualify_original_held_uses_original_client_entry_only(tmp_path,monkeypatch):
    calls=recording_execute(monkeypatch)
    plan=renewal_plan()
    phases=bind(plan,monkeypatch,tmp_path/'evidence')
    phases.remote('client','qualify-original-held',label='client-qualify-original-held')
    inner=inner_command(calls[0]['argv'])
    assert Path(inner[9]).name=='cloud_client_entry.py' and inner[10]=='qualify-original-held'
    # The original route must carry the ORIGINAL descriptor: distinct plan path,
    # its own pin ('d'*64) and auth — never the new client descriptor.
    original=plan['remote']['originalClient']
    assert inner[9]==original['entryPath'] and inner[11]==original['planPath']
    assert inner[12]=='d'*64==original['planSha256'] and inner[13]==original['authorizationPath']
    assert calls[0]['private_stdout'] is False
    # A later restore on the same binding is NOT blocked by the read-only route:
    # it must still choose the NEW renewal entry.
    phases.remote('client','restore',label='client-restore')
    inner=inner_command(calls[1]['argv'])
    assert Path(inner[9]).name=='cloud_client_renewal_entry.py'
    assert inner[9]==plan['remote']['client']['entryPath'] and inner[10]=='restore'
    assert len(calls)==2


@pytest.mark.parametrize('kind,phase',(('client','capture'),('client','export-curated')))
def test_new_mode_disallows_capture_and_export_curated(tmp_path,monkeypatch,kind,phase):
    calls=recording_execute(monkeypatch)
    phases=bind(renewal_plan(),monkeypatch,tmp_path/'evidence')
    with pytest.raises(PhaseTransportHeld):phases.remote(kind,phase,label='new-'+phase)
    assert calls==[]


def test_new_client_entry_basename_must_be_renewal_entry(tmp_path,monkeypatch):
    calls=recording_execute(monkeypatch)
    plan=renewal_plan();plan['remote']['client']['entryPath']='/opt/data/synthetic/other_entry.py'
    phases=bind(plan,monkeypatch,tmp_path/'evidence')
    with pytest.raises(PhaseTransportHeld):phases.remote('client','materialize',label='bad-basename')
    assert calls==[]


@pytest.mark.parametrize('mangle',('wrong-recipe','missing-strict-option','oversized-deliver-stdin'))
def test_new_mode_keeps_strict_ssh_and_stdin_guards(tmp_path,monkeypatch,mangle):
    calls=recording_execute(monkeypatch)
    plan=renewal_plan()
    if mangle=='wrong-recipe':
        changed=list(SYNTHETIC_APPROVED_SSH);changed.insert(1,'-p');changed.insert(2,'22022')
        plan['remote']['sshArgv']=changed;plan['remote']['sshArgvSha256']=ssh_pin(changed)
    elif mangle=='missing-strict-option':
        changed=list(SYNTHETIC_APPROVED_SSH)
        del changed[changed.index('StrictHostKeyChecking=yes')-1:changed.index('StrictHostKeyChecking=yes')+1]
        plan['remote']['sshArgv']=changed;plan['remote']['sshArgvSha256']=ssh_pin(changed)
    phases=bind(plan,monkeypatch,tmp_path/'evidence')
    if mangle=='oversized-deliver-stdin':
        marker=b'Harmless private delivery marker'
        with pytest.raises(PhaseTransportHeld):phases.remote('client','deliver',label='oversized',stdin=marker*(8192//len(marker)+1))
    else:
        with pytest.raises(PhaseTransportHeld):phases.remote('client','materialize',label='ssh-guard')
    assert calls==[]


@pytest.mark.parametrize('swap',('agentId','readerPrincipal','sharedProject'))
def test_new_mode_refuses_any_fixed_identity_deviation(tmp_path,monkeypatch,swap):
    # New-mode fixed-identity guards: the constructor hard-requires the exact
    # cyony/context-cyony/onoes-mesh triple; each deviation alone must deny
    # before any child call. These global guards stay for old mode too.
    calls=recording_execute(monkeypatch)
    plan=renewal_plan()
    plan[swap]={'agentId':'other-agent','readerPrincipal':'other-context','sharedProject':'other-project'}[swap]
    with pytest.raises(PhaseTransportHeld):bind(plan,monkeypatch,tmp_path/'evidence')
    assert calls==[]
