"""Pure renewal owner preflight bindings; runtime stays held."""
from copy import deepcopy

import sys

import pytest

sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parent))
import cloud_install_entry as entry

HEX_A='a'*64
HEX_B='b'*64


def plan():
    return {'schema':'onoes-cloud-renewal-window/v1','workspace':'W','sdk':'S',
        'evidence':{'owner':'OEV'},'owner':{'planSha256':HEX_A}}


def owner():
    return {'schema':'onoes-cloud-owner-renewal-operation/v1','workspace':'W','sdk':'S',
        'evidence':'OEV',
        'access':{'agentId':'cyony','privateScope':'agent/cyony/private',
            'readerPrincipal':'context-cyony','sharedProject':'onoes-mesh',
            'sharedReadOnly':True,'curatedSources':[]},
        'expectedRevokedEpochs':{'cyony':2,'context-cyony':3},
        'historicalAdmission':{'path':'hist/admit.json','sha256':HEX_A},
        'historicalRevocation':{'path':'hist/revoke.json','sha256':HEX_B}}


def auth():
    return {'schema':'onoes-cloud-owner-operation-authorization/v1','owner':'Eddie',
        'decision':'approve_cyony_existing_home_and_mesh_reader_renewal',
        'planSha256':HEX_A}


def call(p=None,o=None,a=None):
    return entry._qualify_renewal_owner_contract(p if p is not None else plan(),
        o if o is not None else owner(),a if a is not None else auth())


def test_valid_true_and_inputs_unchanged():
    p,o,a=plan(),owner(),auth();snapshot=(deepcopy(p),deepcopy(o),deepcopy(a))
    assert call(p,o,a) is True
    assert (p,o,a)==snapshot


def test_owner_schema_denied():
    o=owner();o['schema']='onoes-cloud-owner-operation/v1'
    with pytest.raises(entry.InstallHeld):call(o=o)


def test_auth_decision_denied():
    a=auth();a['decision']=entry.DECISION
    with pytest.raises(entry.InstallHeld):call(a=a)


def test_auth_plan_sha_mismatch_denied():
    a=auth();a['planSha256']=HEX_B
    with pytest.raises(entry.InstallHeld):call(a=a)


def test_auth_extra_key_denied():
    a=auth();a['legacyCaseSha256']=HEX_A
    with pytest.raises(entry.InstallHeld):call(a=a)


def test_plan_owner_hash_invalid_denied():
    for value in ('bad',False):
        p=plan();p['owner']['planSha256']=value
        a=auth();a['planSha256']=value
        with pytest.raises(entry.InstallHeld):call(p=p,a=a)


def test_workspace_sdk_evidence_mismatch_denied():
    for key,value in (('workspace','W2'),('sdk','S2')):
        o=owner();o[key]=value
        with pytest.raises(entry.InstallHeld):call(o=o)
    o=owner();o['evidence']='OTHER'
    with pytest.raises(entry.InstallHeld):call(o=o)


def test_access_broadened_denied():
    for key,value in (('agentId','other'),('privateScope','agent/other/private'),
            ('readerPrincipal','context-other'),('sharedProject','other-mesh')):
        o=owner();o['access'][key]=value
        with pytest.raises(entry.InstallHeld):call(o=o)


def test_access_flags_denied():
    o=owner();o['access']['sharedReadOnly']=1
    with pytest.raises(entry.InstallHeld):call(o=o)
    o=owner();o['access']['curatedSources']=['src']
    with pytest.raises(entry.InstallHeld):call(o=o)
    o=owner();o['access']['extra']='x'
    with pytest.raises(entry.InstallHeld):call(o=o)


def test_epochs_denied():
    o=owner();o['expectedRevokedEpochs']={'cyony':2}
    with pytest.raises(entry.InstallHeld):call(o=o)
    o=owner();o['expectedRevokedEpochs']={'cyony':'2','context-cyony':True}
    with pytest.raises(entry.InstallHeld):call(o=o)
    o=owner();o['expectedRevokedEpochs']['cyony']=1
    with pytest.raises(entry.InstallHeld):call(o=o)


def test_historical_anchors_denied():
    o=owner();o['historicalAdmission']={'path':'hist/admit.json'}
    with pytest.raises(entry.InstallHeld):call(o=o)
    o=owner();o['historicalRevocation']['sha256']='ZZ'
    with pytest.raises(entry.InstallHeld):call(o=o)
    o=owner();o['historicalAdmission']['path']=7
    with pytest.raises(entry.InstallHeld):call(o=o)


def test_missing_required_fields_hold_not_keyerror():
    for section,key in (('plan','schema'),('plan','owner'),('plan','evidence'),
            ('owner','access'),('owner','expectedRevokedEpochs'),('owner','historicalRevocation'),
            ('auth','planSha256')):
        targets={'plan':plan(),'owner':owner(),'auth':auth()}
        targets[section].pop(key)
        with pytest.raises(entry.InstallHeld):
            call(targets['plan'],targets['owner'],targets['auth'])


def test_helper_is_pure_metadata_only(monkeypatch):
    def forbidden(*args,**kwargs):raise AssertionError('file access in pure helper')
    import builtins
    o=owner()
    o['historicalAdmission']['path']='Z:/definitely/missing/admit.json'
    o['historicalRevocation']['path']='/definitely/missing/revoke.json'
    with monkeypatch.context() as patch:
        patch.setattr(builtins,'open',forbidden)
        patch.setattr(entry.Path,'read_bytes',forbidden)
        assert call(o=o) is True
