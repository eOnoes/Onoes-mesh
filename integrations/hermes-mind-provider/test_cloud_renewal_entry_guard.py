"""Actual cold source/grant/private-path validation; no runtime maintenance."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
import pytest
from test_cloud_install_entry import prepared,sha,PROVIDER
from test_cloud_curated_transfer import private_dir

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Actual Windows approved_inputs boundary')
EXTRA=('cloud_owner_entry.py','cloud_owner_phase.py','cloud_renewal.py','cloud_renewal_profiles.py',
 'cloud_renewal_install.py','cloud_custody_delivery.py','cloud_client_package.py','cloud_client_entry.py',
 'cloud_client_renewal_entry.py','cloud_curated_transfer.py','portable_owner_switch.py','owner_profile_switch.py',
 'cloud_gateway_entry.py','cloud_native_gateway.py')
SDK_NAMES=('enrollment_review.py','enrollment_renewal.py','enrollment_revocation.py')
NEW='onoes-cloud-renewal-window/v1';OLD='onoes-cloud-install-window/v1'

CHILD=r"""
import importlib.util,json,sys
from pathlib import Path
entry,plan,pin,auth=sys.argv[1:]
spec=importlib.util.spec_from_file_location('cold_master_source_guard',entry)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
try:
 value=module.approved_inputs(plan,pin,auth)
 result={'accepted':True,'schema':value['schema'],'sdkImported':'onoes_mind' in sys.modules}
except Exception:
 result={'accepted':False,'sdkImported':'onoes_mind' in sys.modules}
print(json.dumps(result))
"""

def arrange(prepared,tmp_path,*,real_sdk):
    public,plan,witness=prepared
    for name in EXTRA:
        path=public/name;path.write_bytes((PROVIDER/name).read_bytes());plan['sourcePins'][str(path)]=sha(path)
    old_sdk=Path(plan['sdk'])
    if real_sdk:
        sdk=Path(os.environ['MIND_SOURCE']).resolve();plan['sdk']=str(sdk)
        plan['sourcePins']={k:v for k,v in plan['sourcePins'].items() if not Path(k).is_relative_to(old_sdk)}
        for path in [*(sdk/'onoes_mind').rglob('*.py'),*(sdk/'onoes_mind/migrations').glob('*.sql')]:
            plan['sourcePins'][str(path)]=sha(path)
    else:
        sdk=old_sdk
        for name in SDK_NAMES:
            path=sdk/'onoes_mind'/name;path.write_text('# Nonexecuting source witness\n');plan['sourcePins'][str(path)]=sha(path)
    root=private_dir(tmp_path/'private-boundary')
    known=root/'known-tests.json';known.write_text(json.dumps({'remaining':0,'verified':True}))
    plan.update(schema=NEW,remoteTestRetirement={'path':str(known),'sha256':sha(known)})
    plan['evidence']={k:str(root/('evidence-'+k)) for k in ('journal','transport','task','source','windows','owner','private')}
    if real_sdk:
        for path in plan['evidence'].values():private_dir(Path(path))
    return public,plan,witness,root,sdk

def invoke(state,*,old_grant=False):
    public,plan,witness,root,_=state
    path=root/'owner-plan.json';path.write_bytes(json.dumps(plan,sort_keys=True).encode());pin=sha(path)
    auth={'schema':'onoes-cloud-install-authorization/'+('v1' if old_grant else 'v3'),'owner':'Eddie',
        'decision':('approve_cyony_private_home_and_mesh_reader' if old_grant else
            'approve_cyony_existing_home_and_mesh_reader_renewal_window'),'planSha256':pin}
    authorization=root/'authorization.json';authorization.write_text(json.dumps(auth))
    before={p.name:p.read_bytes() for p in root.iterdir() if p.is_file()}
    result=subprocess.run([sys.executable,'-I','-B','-c',CHILD,str(public/'cloud_install_entry.py'),str(path),pin,str(authorization)],
        stdin=subprocess.DEVNULL,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode==0,result.stderr[-1500:]
    assert b'do not echo this private fixture value' not in result.stdout+result.stderr
    observed=json.loads(result.stdout)
    assert {p.name:p.read_bytes() for p in root.iterdir() if p.is_file()}==before
    assert not witness.exists()
    for path in plan['evidence'].values():
        if Path(path).exists():assert not list(Path(path).iterdir())
    return observed

@pytest.mark.parametrize('case',['missing-helper-pin','changed-helper','missing-sdk-pin','missing-sdk-file',
    'old-grant','new-grant-on-old','unknown-schema'])
def test_invalid_source_or_schema_grant_denies_before_sdk(prepared,tmp_path,case):
    state=arrange(prepared,tmp_path,real_sdk=False);public,plan,_,_,sdk=state
    if case=='missing-helper-pin':del plan['sourcePins'][str(public/'cloud_client_renewal_entry.py')]
    elif case=='changed-helper':
        with (public/'cloud_client_renewal_entry.py').open('ab') as stream:stream.write(b'\n# Unexpected source change\n')
    elif case=='missing-sdk-pin':del plan['sourcePins'][str(sdk/'onoes_mind/enrollment_renewal.py')]
    elif case=='missing-sdk-file':(sdk/'onoes_mind/enrollment_renewal.py').unlink()
    elif case=='new-grant-on-old':plan['schema']=OLD
    elif case=='unknown-schema':plan['schema']='unsupported-window/v1'
    assert invoke(state,old_grant=case=='old-grant')=={'accepted':False,'sdkImported':False}

@pytest.mark.parametrize('schema',[NEW,OLD])
def test_actual_sdk_source_and_private_path_validation_only(prepared,tmp_path,schema):
    state=arrange(prepared,tmp_path,real_sdk=True);state[1]['schema']=schema
    assert invoke(state,old_grant=schema==OLD)=={'accepted':True,'schema':schema,'sdkImported':True}
    # Only approved_inputs ran. No constructor, task, ledger, key, gateway,
    # owner enrollment, runtime retirement or remote qualification is claimed.
