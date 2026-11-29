"""Fresh renewal custody delivery over retained first-time custody; synthetic tokens only.

Real POSIX filesystems only. The retained old custody is produced by the
ORIGINAL provision(); the renewal helper must write only the fresh attempt
custody and must never read, change or remove retained state.
"""
import json
import os
from pathlib import Path
import stat

import pytest

from test_native_custody_delivery import installed

from cloud_client_package import CLIENT,sha
from cloud_custody_delivery import (provision,verify_public_files,
    RenewalDeliveryHeld,provision_renewal)
from cloud_custody_delivery import PosixHomeCredential,PosixContextCredential
import cloud_renewal_profiles
from cloud_renewal_install import materialize_renewal_profiles

pytestmark=pytest.mark.skipif(os.name!='posix',reason='Real POSIX private custody')

ATTEMPT='synthetic-renewal-delivery'


def snapshot(directory):
    return {p.name:(p.read_bytes(),stat.S_IMODE(p.lstat().st_mode))
        for p in directory.iterdir()}


def make_case(installed):
    """One retained first-time custody plus one materialized fresh renewal root."""
    package,args=installed
    provision(package,**args)
    home=Path(package.home);client=home/CLIENT
    old_custody=client/'custody';old_intents=client/'intents'
    (old_intents/'retained-journal').write_bytes(b'Retained unresolved first-time intent')
    os.chmod(old_intents/'retained-journal',0o600)
    config=home/'config.yaml';config.write_bytes(b'retained: first-time state\n')
    os.chmod(config,0o600)
    old_before={'custody':snapshot(old_custody),'intents':snapshot(old_intents),
        'config':(config.read_bytes(),stat.S_IMODE(config.lstat().st_mode))}
    profiles=cloud_renewal_profiles.build_renewal_profiles(package,attempt_id=ATTEMPT)
    receipt=materialize_renewal_profiles(package,profiles,
        assert_public=lambda:verify_public_files(package),assert_quiescent=lambda:True)
    new_args=dict(home_token='omh1_'+'c'*43,reader_token='ctx2_'+'d'*43,
        intent_key=b'y'*32)
    meta=profiles.metadata
    return dict(package=package,profiles=profiles,receipt=receipt,
        new_args=new_args,home=home,old_custody=old_custody,
        old_intents=old_intents,config=config,old_before=old_before,
        root=Path(meta['root']),custody=Path(meta['custodyDirectory']),
        intents=Path(meta['intentDirectory']),
        profile_paths=sorted(str(Path(meta['root'])/'review'/name)
            for name in ('home-profile.json','shared-reader.json')))


def assert_untouched(case):
    assert snapshot(case['old_custody'])==case['old_before']['custody']
    assert snapshot(case['old_intents'])==case['old_before']['intents']
    assert (case['config'].read_bytes(),
        stat.S_IMODE(case['config'].lstat().st_mode))==case['old_before']['config']


def test_fresh_renewal_delivery_reads_back_and_retains_old_custody(installed):
    case=make_case(installed)
    receipt=provision_renewal(case['package'],case['profiles'],case['receipt'],**case['new_args'])
    assert set(receipt)=={'schema','agentId','readerPrincipal','attemptId',
        'publicManifestSha256','profileManifestSha256','files',
        'sdkReadbackVerified','configChanged','modelCalls','credentialsPrinted',
        'oldCustodyTouched'}
    assert receipt['schema']=='onoes-cloud-renewal-custody-delivery/v1'
    assert receipt['agentId']=='cyony' and receipt['readerPrincipal']=='context-cyony'
    assert receipt['attemptId']==ATTEMPT
    meta=case['profiles'].metadata
    assert (receipt['publicManifestSha256']==meta['publicManifestSha256']
        and receipt['profileManifestSha256']==meta['profileManifestSha256'])
    assert receipt['sdkReadbackVerified'] is True
    for flag in ('configChanged','credentialsPrinted','oldCustodyTouched'):
        assert receipt[flag] is False
    assert receipt['modelCalls']==0
    assert set(receipt['files'])=={'home.json','context.json','intent.key'}
    text=str(receipt)+json.dumps(receipt)
    for secret in (case['new_args']['home_token'],case['new_args']['reader_token']):
        assert secret not in text
    assert case['new_args']['intent_key'].hex() not in text
    # Real SDK private reads of the fresh custody match the fresh credentials,
    # with bindings taken from the generated (fresh) profiles.
    hp=json.loads(Path(meta['homeProfile']).read_bytes())
    rp=json.loads(Path(meta['readerProfile']).read_bytes())
    assert PosixHomeCredential(case['custody']/'home.json',agent_id='cyony',
        binding_sha256=hp['home_binding_sha256']).read()==case['new_args']['home_token']
    assert PosixContextCredential(case['custody']/'context.json',
        principal_id='context-cyony',
        binding_sha256=rp['binding_sha256']).read()==case['new_args']['reader_token']
    fresh=snapshot(case['custody'])
    assert set(fresh)=={'home.json','context.json','intent.key'}
    assert all(mode==0o600 for _,mode in fresh.values())
    assert {name:sha(raw) for name,(raw,_) in fresh.items()}==receipt['files']
    # Fresh bindings stay IDENTICAL to the original bindings; only the fresh
    # token/key bytes differ, so the credential bytes must still differ.
    old=snapshot(case['old_custody'])
    assert set(old)==set(fresh) and all(old[name][0]!=fresh[name][0] for name in fresh)
    assert hp['home_binding_sha256']==json.loads(old['home.json'][0])['binding_sha256']
    assert rp['binding_sha256']==json.loads(old['context.json'][0])['binding_sha256']
    assert not any(case['intents'].iterdir())
    assert (case['old_intents']/'retained-journal').read_bytes()==b'Retained unresolved first-time intent'
    assert_untouched(case)


def test_repeat_renewal_delivery_refuses_and_preserves_every_file(installed):
    case=make_case(installed)
    provision_renewal(case['package'],case['profiles'],case['receipt'],**case['new_args'])
    fresh_before=snapshot(case['custody'])
    assert set(fresh_before)=={'home.json','context.json','intent.key'}
    with pytest.raises(RenewalDeliveryHeld):
        provision_renewal(case['package'],case['profiles'],case['receipt'],**case['new_args'])
    assert snapshot(case['custody'])==fresh_before
    assert not any(case['intents'].iterdir())
    assert_untouched(case)


@pytest.mark.parametrize('bad',[['home_token','not-an-issued-token'],
    ['reader_token','not-an-issued-token'],['intent_key',b'short']])
def test_malformed_renewal_credentials_refuse_before_any_fresh_file(installed,bad):
    case=make_case(installed)
    args=dict(case['new_args']);args[bad[0]]=bad[1]
    with pytest.raises(RenewalDeliveryHeld):
        provision_renewal(case['package'],case['profiles'],case['receipt'],**args)
    assert not any(case['custody'].iterdir())
    assert not any(case['intents'].iterdir())
    assert_untouched(case)


@pytest.mark.parametrize('tamper',['profile-hash','root','new-custody-empty-int','path-str-subclass'])
def test_forged_materialization_receipt_refuses_before_any_write(installed,tamper):
    case=make_case(installed)
    forged=dict(case['receipt'])
    if tamper=='profile-hash':
        forged['homeProfileSha256']='f'*64
    elif tamper=='root':
        forged['root']=str(Path(case['profiles'].metadata['root']).parent/'other-attempt')
    elif tamper=='new-custody-empty-int':
        forged['newCustodyEmpty']=1
    else:
        class PathText(str):pass
        forged['createdFiles']=[PathText(p) for p in forged['createdFiles']]
    with pytest.raises(RenewalDeliveryHeld):
        provision_renewal(case['package'],case['profiles'],forged,**case['new_args'])
    assert not any(case['custody'].iterdir())
    assert not any(case['intents'].iterdir())
    assert_untouched(case)


@pytest.mark.parametrize('tamper',['public-code','fresh-profile','custody-mode'])
def test_changed_public_code_fresh_profile_or_custody_mode_refuses(installed,tamper):
    case=make_case(installed)
    if tamper=='public-code':
        path=case['home']/next(iter(case['package'].files))
        path.write_bytes(path.read_bytes()+b'changed')
    elif tamper=='fresh-profile':
        path=Path(case['profile_paths'][0])
        path.write_bytes(path.read_bytes()+b'changed')
    else:
        os.chmod(case['custody'],0o755)
    with pytest.raises(RenewalDeliveryHeld):
        provision_renewal(case['package'],case['profiles'],case['receipt'],**case['new_args'])
    assert not any(case['custody'].iterdir())
    assert not any(case['intents'].iterdir())
    assert_untouched(case)


def test_pending_intent_in_fresh_intents_refuses_without_custody_writes(installed):
    case=make_case(installed)
    (case['intents']/'pending-state').write_bytes(b'Existing unresolved renewal intent')
    os.chmod(case['intents']/'pending-state',0o600)
    with pytest.raises(RenewalDeliveryHeld):
        provision_renewal(case['package'],case['profiles'],case['receipt'],**case['new_args'])
    assert not any(case['custody'].iterdir())
    assert (case['intents']/'pending-state').read_bytes()==b'Existing unresolved renewal intent'
    assert_untouched(case)


def test_late_sdk_readback_failure_preserves_all_fresh_files(installed):
    case=make_case(installed)
    def broken(self):raise ValueError('simulated credential state failure')
    original_read=PosixHomeCredential.read
    try:
        PosixHomeCredential.read=broken
        with pytest.raises(RenewalDeliveryHeld):
            provision_renewal(case['package'],case['profiles'],case['receipt'],**case['new_args'])
    finally:
        # Restore the real read so the replay below proves the genuine
        # populated-custody refusal, not another injected read failure.
        PosixHomeCredential.read=original_read
    fresh=snapshot(case['custody'])
    assert set(fresh)=={'home.json','context.json','intent.key'}
    assert all(mode==0o600 for _,mode in fresh.values())
    assert_untouched(case)
    with pytest.raises(RenewalDeliveryHeld):
        provision_renewal(case['package'],case['profiles'],case['receipt'],**case['new_args'])
    assert snapshot(case['custody'])==fresh
    assert_untouched(case)
