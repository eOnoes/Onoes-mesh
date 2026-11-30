"""Actual synthetic file/config phases, with an explicit held-window test seam.

No positive native gateway/approval proof is claimed by the injected context.
Actual provider/MCP execution remains covered by the separate native tests.
"""
import base64,json,os,subprocess,sys
from pathlib import Path
import pytest
import test_native_custody_delivery as native
from test_native_custody_delivery import installed
from cloud_client_package import CLIENT,sha,write_bundle

pytestmark=pytest.mark.skipif(os.name!='posix',reason='Real POSIX custody')
ROOT=Path(__file__).parent


@pytest.fixture(autouse=True)
def recorded_install(monkeypatch):
    # Capture the REAL original materializer result before its fixture returns.
    # This supplies the original protected receipt to core.installed in child.
    receipts={};original=native.materialize
    def capture(package):
        result=original(package);receipts[package.home]=result;return result
    monkeypatch.setattr(native,'materialize',capture)
    return receipts


CHILD=r"""
import base64,contextlib,io,json,os,sys
from pathlib import Path
from types import SimpleNamespace
r=json.loads(sys.stdin.read());home=Path(r['home'])
sys.path[:0]=[str(home/'onoes-mind/sdk-4a7c3e3'),r['integration'],'/opt/hermes']
import cloud_client_package as package_api
import cloud_client_entry as core
import cloud_client_renewal_entry as entry
import cloud_renewal_profiles as profiles
package=package_api.load_bundle(r['bundle'],r['bundleSha256'])
core.installed({'home':str(home),'evidence':str(home/'original-install')},package)
import cloud_custody_delivery as delivery
import cloud_renewal_install
from hermes_cli.config import atomic_config_write
import hermes_yaml as yaml
sha=package_api.sha
PINNED_NAMES=list(entry.PINNED);NAMES_ITEMS=[('MEMORY.md',b'already imported owner memory\n'),('USER.md',b'already imported owner profile\n')]
layout=profiles.build_renewal_profiles(package,attempt_id='synthetic-cold-client')
meta=layout.descriptor();evidence=home/'owner-evidence';evidence.mkdir(mode=0o700)
original=b'model: existing-cloud-model\nmemory: {memory_enabled: true, user_profile_enabled: true}\nmcp_servers: {blender: {command: existing-blender-server}}\n'
config=home/'config.yaml';config.write_bytes(original);config.chmod(0o600)
def source_pin(name):return sha((Path(r['integration'])/name).read_bytes())
memories=home/'memories';memories.mkdir(mode=0o700);baseline={}
for name,text in NAMES_ITEMS:
    saved=memories/name;saved.write_bytes(text);saved.chmod(0o600);baseline[name]={'sha256':sha(text),'bytes':len(text)}
plan={'home':str(home),'evidence':str(evidence),'renewalAttemptId':meta['attemptId'],
    'configurationBeforeSha256':sha(original),'selectedConfigurationSha256':'0'*64,
    'gateway':{'sha256':'b'*64},'nativeBaseline':baseline,
    'executors':{n:source_pin(n) for n in PINNED_NAMES}|{'portable_owner_switch.py':source_pin('portable_owner_switch.py')}}
gate={'releasePins':{}};held_calls=[]
def held():held_calls.append(1);return True
gateway=SimpleNamespace(operation_scope=lambda *_:contextlib.nullcontext())
context=(plan,gate,held,core,package,gateway,layout)
entry.approved=lambda *_:context  # explicit phase seam; NOT actual authorization proof
def phase(name):return entry.run(name,'unused-private-plan','a'*64,'unused-private-auth')
def snapshot(root):return {str(p.relative_to(root)):(p.read_bytes(),p.stat().st_mode) for p in root.rglob('*') if p.is_file()}
old=snapshot(home/'onoes-mind/cyony/custody');journal=home/'onoes-mind/cyony/intents/retained-journal'
old_journal=(journal.read_bytes(),journal.stat().st_mode)
def untouched():
    assert snapshot(home/'onoes-mind/cyony/custody')==old
    assert (journal.read_bytes(),journal.stat().st_mode)==old_journal
mode=r['mode']
if mode=='early-restore':
    result=phase('restore');assert result['originalConfigurationAlreadySelected'] is True
    assert not Path(meta['root']).exists();assert config.read_bytes()==original;untouched()
    print(json.dumps({'passed':True,'earlyRestoreWithoutFreshFiles':True}));raise SystemExit(0)
if mode in ('drift-before','drift-before-qualify'):
    drift=home/'memories'/('MEMORY.md' if mode=='drift-before' else 'USER.md')
    if mode=='drift-before':
        drift.write_bytes(drift.read_bytes()+b'mutated after canonical import\n');drift.chmod(0o600)
        try:phase('materialize')
        except entry.ClientHeld:pass
        else:raise AssertionError('native drift reached materialization')
        assert not (evidence/'RENEWAL-MATERIALIZE-ATTEMPT.json').exists()
        assert not (evidence/'NATIVE-BASELINE-MATERIALIZE.json').exists()
        assert not Path(meta['root']).exists();assert config.read_bytes()==original;untouched()
        assert phase('restore')['originalConfigurationAlreadySelected'] is True
        assert not (evidence/'NATIVE-BASELINE-MATERIALIZE.json').exists();untouched()
        print(json.dumps({'passed':True,'nativeDriftHeldBeforeMaterialize':True,'restoreIndependent':True}));raise SystemExit(0)
if mode=='drift-before-qualify':
    def forbidden(*_):raise AssertionError('provider delegation reached after native drift')
    core.qualify_selected_profiles=forbidden
def baseline_receipt(name):
    saved=entry.read(evidence/name)
    assert set(saved)=={'schema','verified','sources','nativeContentsReturned','canonicalImportPerformed','writesPerformed'}
    assert saved['schema']=='onoes-cloud-native-baseline/v1'
    assert saved['verified'] is True and saved['nativeContentsReturned'] is False
    assert saved['canonicalImportPerformed'] is False and saved['writesPerformed'] is False
    assert set(saved['sources'])=={n for n,_ in NAMES_ITEMS}
    for source_name,text in NAMES_ITEMS:
        source=saved['sources'][source_name]
        assert set(source)=={'sha256','bytes','identity'}
        assert source['sha256']==plan['nativeBaseline'][source_name]['sha256']
        assert source['bytes']==plan['nativeBaseline'][source_name]['bytes']==len(text)
        assert len(source['identity'])==4 and all(type(i) is int and type(i) is not bool for i in source['identity'])
        assert text.decode() not in json.dumps(saved)
    return saved
assert phase('materialize')['credentialsCreated'] is False
baseline_receipt('NATIVE-BASELINE-MATERIALIZE.json')
if mode=='bad-receipt':
    path=evidence/'RENEWAL-MATERIALIZED.json';receipt=entry.read(path);receipt['newCustodyEmpty']=1
    path.write_text(json.dumps(receipt));path.chmod(0o600)
    try:phase('deliver')
    except entry.ClientHeld:pass
    else:raise AssertionError('integer receipt flag accepted')
    assert not any(Path(meta['custodyDirectory']).iterdir())
    assert not (evidence/'RENEWAL-DELIVERY-ATTEMPT.json').exists()
    assert phase('restore')['originalConfigurationAlreadySelected'] is True;untouched()
    print(json.dumps({'passed':True,'invalidReceiptRefused':True}));raise SystemExit(0)
payload=json.dumps({'homeToken':'omh1_'+'c'*43,'readerToken':'ctx2_'+'d'*43,
    'intentKeyBase64':base64.b64encode(b'y'*32).decode()}).encode()
def deliver():
    saved=sys.stdin;sys.stdin=io.TextIOWrapper(io.BytesIO(payload))
    try:return phase('deliver')
    finally:sys.stdin=saved
assert deliver()['custodyReadback'] is True
fresh_before=snapshot(Path(meta['root']))
try:deliver()
except FileExistsError:pass
else:raise AssertionError('repeated delivery did not refuse')
assert snapshot(Path(meta['root']))==fresh_before
api,prepared=entry.switch_plan(plan,layout)
preview=home/'preview-config.yaml';preview.write_bytes(original);preview.chmod(0o600);atomic_config_write(preview,prepared.proposed)
plan['selectedConfigurationSha256']=sha(preview.read_bytes())
gate['releasePins'][str(config)]=plan['selectedConfigurationSha256']
assert phase('select')['gatewayReleased'] is False
selected=entry.read(evidence/'RENEWAL-CONFIG-SELECTED.json')
assert {'installed_config_sha256','backup_path'}<=set(selected)
assert selected['installed_config_sha256']==sha(config.read_bytes())
parsed=yaml.safe_load(config.read_text())
assert parsed['memory']['onoes_mind']['profile_path']==meta['homeProfile']
assert meta['readerProfile'] in parsed['mcp_servers'][api.SERVER]['args']
if mode=='missing-ack':
    ack=evidence/'RENEWAL-CONFIG-SELECTED.json';preserved=evidence/'selection-ack-preserved.json';ack.rename(preserved)
    before=config.read_bytes();fresh_before=snapshot(Path(meta['root']))
    try:phase('restore')
    except FileNotFoundError:pass
    else:raise AssertionError('missing selection receipt was invented')
    assert config.read_bytes()==before and snapshot(Path(meta['root']))==fresh_before
    assert preserved.is_file() and not (evidence/'RENEWAL-CONFIG-RESTORED.json').exists();untouched()
    print(json.dumps({'passed':True,'missingAckHeld':True,'selectedConfigurationRetained':True}));raise SystemExit(0)
if mode=='drift-before-qualify':
    drift.write_bytes(drift.read_bytes()+b'mutated after canonical import\n');drift.chmod(0o600)
    selected_before=snapshot(Path(meta['root']));config_before=config.read_bytes()
    try:phase('qualify-held')
    except entry.ClientHeld:pass
    else:raise AssertionError('native drift reached held qualification')
    assert not (evidence/'NATIVE-BASELINE-QUALIFY-HELD.json').exists()
    assert config.read_bytes()==config_before and snapshot(Path(meta['root']))==selected_before
    assert not any(home.rglob('NATIVE-BASELINE-QUALIFY-HELD.json'))
    assert phase('restore')['originalConfigurationRestored'] is True
    assert yaml.safe_load(config.read_text())==yaml.safe_load(original)
    assert Path(selected['backup_path']).read_bytes()==original
    assert not (evidence/'NATIVE-BASELINE-QUALIFY-HELD.json').exists();untouched()
    print(json.dumps({'passed':True,'nativeDriftHeldBeforeQualify':True,
        'restoreIndependent':True,'providerDelegationReached':False}));raise SystemExit(0)
captured=[];original_qualify=core.qualify_selected_profiles
def qualify(p,descriptor,callback,*,diagnostics=False):
    assert p is plan and descriptor==layout.descriptor() and callback() is True
    assert diagnostics is True  # renewal demands the fixed-stage diagnostics mode
    captured.append(True);return {'verified':True,'delegationOnly':True}
core.qualify_selected_profiles=qualify
try:assert phase('qualify-held')['delegationOnly'] is True
finally:core.qualify_selected_profiles=original_qualify
assert captured==[True]
baseline_receipt('NATIVE-BASELINE-QUALIFY-HELD.json')
fresh_before=snapshot(Path(meta['root']))
assert phase('restore')['originalConfigurationRestored'] is True
assert yaml.safe_load(config.read_text())==yaml.safe_load(original)
assert Path(selected['backup_path']).read_bytes()==original
assert snapshot(Path(meta['root']))==fresh_before;untouched()
print(json.dumps({'passed':True,'configRestored':True,'oldCustodyRetained':True,
    'newCustodyRetained':True,'qualificationDelegationOnly':True,'heldCalls':len(held_calls)}))
"""


@pytest.mark.parametrize('mode',['positive','early-restore','bad-receipt','missing-ack','drift-before','drift-before-qualify'])
def test_actual_file_config_phases_under_injected_window(installed,recorded_install,tmp_path,mode):
    package,args=installed;home=Path(package.home)
    receipt=recorded_install[package.home]
    anchor=home/'original-install';anchor.mkdir(mode=0o700)
    saved=anchor/'MATERIALIZED.json';saved.write_text(json.dumps(receipt));saved.chmod(0o600)
    delivery=native.provision(package,**args);assert delivery['sdkReadbackVerified'] is True
    journal=home/CLIENT/'intents/retained-journal';journal.write_bytes(b'Retained original intent');journal.chmod(0o600)
    bundle=tmp_path/'package.zip';stamp=write_bundle(package,bundle)
    request=dict(home=str(home),integration=str(ROOT),bundle=str(bundle),bundleSha256=stamp['sha256'],mode=mode)
    env={**os.environ,'HERMES_HOME':str(home)}
    result=subprocess.run([sys.executable,'-I','-B','-c',CHILD],input=json.dumps(request),text=True,capture_output=True,env=env,timeout=65)
    assert result.returncode==0,result.stderr[-5000:]
    observed=json.loads(result.stdout);assert observed['passed'] is True
    if mode=='positive':
        assert observed['configRestored'] and observed['oldCustodyRetained'] and observed['newCustodyRetained']
        assert observed['qualificationDelegationOnly'] is True and observed['heldCalls']>=5


AUTH_CHILD=r"""
import json,sys
sys.path.insert(0,sys.argv[1])
import cloud_client_renewal_entry as entry
reached=[]
def forbidden(*_):reached.append(True);raise AssertionError('source load reached')
entry.load=forbidden
try:entry.approved('materialize',sys.argv[2],sys.argv[3],sys.argv[4])
except entry.ClientHeld:pass
else:raise AssertionError('old approval accepted')
assert not reached
print(json.dumps({'refused':True,'sourceLoadReached':False}))
"""


@pytest.mark.parametrize('case',['wrong-pin','old-schema','old-decision'])
def test_actual_approval_rejects_before_source_loading(tmp_path,case):
    plan={'schema':'onoes-cloud-client-renewal-operation/v1','agentId':'cyony',
        'readerPrincipal':'context-cyony','sharedProject':'onoes-mesh'}
    if case=='old-schema':plan['schema']='onoes-cloud-client-operation/v1'
    path=tmp_path/'plan.json';path.write_text(json.dumps(plan));path.chmod(0o600)
    pin=sha(path.read_bytes())
    auth={'schema':'onoes-cloud-client-operation-authorization/v1','owner':'Eddie',
        'decision':'approve_cyony_existing_home_and_mesh_reader_renewal','planSha256':pin}
    if case=='old-decision':auth['decision']='approve_cyony_private_home_and_mesh_reader'
    approved=tmp_path/'auth.json';approved.write_text(json.dumps(auth));approved.chmod(0o600)
    result=subprocess.run([sys.executable,'-I','-B','-c',AUTH_CHILD,str(ROOT),str(path),('f'*64 if case=='wrong-pin' else pin),str(approved)],text=True,capture_output=True,timeout=10)
    assert result.returncode==0,result.stderr[-2000:]
    assert json.loads(result.stdout)=={'refused':True,'sourceLoadReached':False}
