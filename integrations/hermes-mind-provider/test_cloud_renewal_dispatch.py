"""Parent dispatch/receipt units; injected context is not native-window qualification."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
import cloud_install_entry as entry


def saved(path,value):
    path.write_text(json.dumps(value),encoding='utf-8');path.chmod(0o600)


def renewed():
    return {'schema':'onoes-cloud-owner-renewal-result/v1','state':'renewed',
        'attemptId':'synthetic-renewal','privateAuthenticated':True,'sharedAuthenticated':True,
        'receiptCount':2,'recordsAndCustodyRetained':True,'curatedImported':False,
        'modelCalls':0,'remoteDelivery':False}


def revoked():
    return {'schema':'onoes-cloud-owner-renewal-revoked/v1','state':'renewed_access_revoked',
        'attemptId':'synthetic-renewal','revokedPrincipals':['cyony','context-cyony'],
        'recordsAndCustodyRetained':True,'retryAuthorized':False}


@pytest.fixture
def case(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    obj=object.__new__(entry.CombinedWindow)
    obj.plan={'schema':'onoes-cloud-renewal-window/v1'}
    obj.root={k:tmp_path/k for k in ('owner','private')}
    for p in obj.root.values():p.mkdir(mode=0o700)
    obj.owner_body={'attemptId':'synthetic-renewal','access':{'curatedSources':[]},
        'privateCustody':str(tmp_path/'new-private'),'sharedCustody':str(tmp_path/'new-shared')}
    calls=[]
    def local(kind,phase,*,label):
        calls.append((kind,phase,label))
        return {'verified':True,'action':phase,'state':'renewed' if phase=='renew' else 'renewed_access_revoked'}
    obj.phase=SimpleNamespace(local=local)
    def forbidden(*args,**kwargs):raise AssertionError('unexpected client/token path')
    obj.client=forbidden
    return obj,calls


def test_capture_performs_no_native_read_import_or_client_call(case):
    obj,calls=case
    assert obj.capture_curated()=={'verified':True,'curatedCapturePerformed':False,'curatedImported':False}
    assert calls==[] and list(obj.root['owner'].iterdir())==[]
    obj.owner_body['access']['curatedSources']=['MEMORY.md']
    with pytest.raises(entry.InstallHeld):obj.capture_curated()


def test_renew_uses_new_phase_and_confirmed_pair(case):
    obj,calls=case;saved(obj.root['owner']/'RENEWED.json',renewed())
    assert obj._confirmed_renewal() is True and obj.admit_cyony()['verified'] is True
    assert calls==[('owner','renew','owner-renew')]


@pytest.mark.parametrize('key,value',[
    ('schema','wrong'),('state','admitted'),('attemptId','other'),('receiptCount',1),
    ('receiptCount',True),('receiptCount',2.0),('privateAuthenticated',False),
    ('sharedAuthenticated',False),('recordsAndCustodyRetained',False),
    ('curatedImported',True),('modelCalls',False),('remoteDelivery',True),('extra','marker')])
def test_bad_confirmation_blocks_delivery_before_sdk_or_custody(case,key,value):
    obj,calls=case;receipt=renewed();receipt[key]=value;saved(obj.root['owner']/'RENEWED.json',receipt)
    with pytest.raises(entry.InstallHeld):obj._confirmed_renewal()
    # owner_body intentionally has no writer-profile field: proceeding would
    # raise KeyError or touch credentials, rather than this required hold.
    with pytest.raises(entry.InstallHeld):obj.deliver_client()
    assert calls==[]


def test_complete_revocation_uses_new_phase_and_exact_receipt(case):
    obj,calls=case;saved(obj.root['owner']/'RENEW-ATTEMPT.json',{})
    saved(obj.root['owner']/'RENEWAL-REVOKED.json',revoked())
    assert obj.revoke_new_access()=={'verified':True,'newAccessRevoked':True,'recordsAndCustodyRetained':True}
    assert calls==[('owner','revoke-renewed','owner-renewed-access-revoke')]


@pytest.mark.parametrize('key,value',[
    ('revokedPrincipals',['cyony']),('revokedPrincipals',['cyony','cyony']),
    ('revokedPrincipals',['other','context-cyony']),('revokedPrincipals',['context-cyony','cyony']),
    ('attemptId','other'),('state','unconfirmed'),('recordsAndCustodyRetained',1),('retryAuthorized',True),('extra','marker')])
def test_partial_or_mismatched_cancellation_never_claims_whole_pair(case,key,value):
    obj,calls=case;saved(obj.root['owner']/'RENEW-ATTEMPT.json',{})
    receipt=revoked();receipt[key]=value;path=obj.root['owner']/'RENEWAL-REVOKED.json';saved(path,receipt);before=path.read_bytes()
    with pytest.raises(entry.InstallHeld):obj.revoke_new_access()
    assert len(calls)==1 and path.read_bytes()==before
    assert not (obj.root['private']/'RESTORED.json').exists()


def test_no_attempt_and_no_artifacts_proves_only_never_attempted(case):
    obj,calls=case
    assert obj.revoke_new_access()=={'verified':True,'newAccessNeverAttempted':True}
    assert calls==[]


@pytest.mark.parametrize('artifact',['RENEWED.json','RENEWED-cyony.json','RENEWED-context-cyony.json','private-token','shared-token'])
def test_artifact_without_attempt_stays_held_and_preserved(case,artifact):
    obj,calls=case
    if artifact in ('private-token','shared-token'):
        key='privateCustody' if artifact=='private-token' else 'sharedCustody'
        folder=Path(obj.owner_body[key]);folder.mkdir(mode=0o700)
        path=folder/('agent-home.dpapi' if artifact=='private-token' else 'context-reader.dpapi')
    else:path=obj.root['owner']/artifact
    path.write_bytes(b'synthetic retained artifact');path.chmod(0o600);before=path.read_bytes()
    with pytest.raises(entry.InstallHeld):obj.revoke_new_access()
    assert path.read_bytes()==before and calls==[]
