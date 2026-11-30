"""Synthetic tmp_path tests for the EARLY read-only renewal history gate.

No real plans, credentials, databases, SSH, Docker, models, services or
platform-privileged operations. Only local JSON files under tmp_path feed
_qualify_renewal_history; every rejection must be a sanitized InstallHeld.
"""
import hashlib,json,os,sys
from pathlib import Path
from copy import deepcopy

# This module performs no file access at import time. Guard the entry module's
# import-time side effects (its __main__ guard and package imports are lazy);
# if a non-editable real checkout shadows this staged copy, fail fast instead
# of running stale code.
sys.path.insert(0,str(Path(__file__).resolve().parent))

import cloud_install_entry as entry

assert str(Path(entry.__file__).resolve())==str(Path(__file__).resolve().with_name('cloud_install_entry.py'))
assert callable(entry._qualify_renewal_history)

ATTEMPT_SCHEMA='onoes-cloud-owner-attempt/v1'
PLAN_SHA256='a'*64
REVIEW_SHA256='b'*64
ATTEMPT_ID='hist-attempt-01'
OWNER_ATTEMPT_ID='renew-attempt-02'
STORE={
    'database_path':'C:/synthetic/store.db',
    'store_id':'store-01',
    'environment':'synthetic',
    'authority_ref':'auth-01',
    'file_device':7,
    'file_inode':11,
    'scope_id':'project/onoes-mind/shared',
}


def write_json(path,value):
    path=Path(path)
    require=entry.require
    require(path.is_absolute() and path.parent.resolve(strict=True)==path.parent)
    require(os.path.normcase(os.path.normpath(str(path)))==os.path.normcase(str(path)))
    path.write_bytes(json.dumps(value,sort_keys=True,separators=(',',':')).encode())
    return str(path)


def binding_sha256(home,reader):
    return hashlib.sha256(json.dumps({'home':home,'reader':reader},sort_keys=True,
        separators=(',',':'),allow_nan=False).encode()).hexdigest()


def build(tmp_path,*,admission=None,revocation=None,service=None,plan_sha256=PLAN_SHA256,
        owner_attempt_id=OWNER_ATTEMPT_ID,attempt_id=ATTEMPT_ID,review_sha256=REVIEW_SHA256):
    root=tmp_path/'history'
    root.mkdir(exist_ok=True)
    home={'store':dict(STORE),'agent_id':'cyony'}
    reader={'store':dict(STORE),'principal_id':'context-cyony','project_id':'onoes-mesh'}
    if admission is None:
        admission={'schema':ATTEMPT_SCHEMA,'attemptId':attempt_id,
            'reviewSha256':review_sha256,'bindingSha256':binding_sha256(home,reader)}
    if revocation is None:
        revocation={'revokedPrincipals':['cyony','context-cyony'],
            'recordsAndCustodyRetained':True,'retryAuthorized':False}
    admission_path=write_json(root/'ADMIT-ATTEMPT.json',admission)
    revocation_path=write_json(root/'RENEWAL-REVOKED.json',revocation)
    plan={'schema':'onoes-cloud-renewal-window/v1','agentId':'cyony',
        'readerPrincipal':'context-cyony','sharedProject':'onoes-mesh',
        'owner':{'planSha256':plan_sha256}}
    owner={'attemptId':owner_attempt_id,
        'historicalAdmission':{'path':admission_path,'sha256':digest_of(admission_path)},
        'historicalRevocation':{'path':revocation_path,'sha256':digest_of(revocation_path)}}
    if service is None:
        service={'agentHomeBindings':[home],
            'projectReaderBindings':[{'binding':reader}]}
    return plan,owner,service


def digest_of(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def held(callable_):
    try:
        result=callable_()
    except entry.InstallHeld as error:
        assert str(error)=='Cloud installation held; retain the exact owner window and native receipts'
        return
    raise AssertionError('expected sanitized InstallHeld, got {!r}'.format(result))


def test_accepts_correct_attempt_receipt(tmp_path):
    plan,owner,service=build(tmp_path)
    before=(deepcopy(plan),deepcopy(owner),deepcopy(service))
    assert entry._qualify_renewal_history(plan,owner,service) is True
    assert (plan,owner,service)==before


def test_rejects_completion_shape_even_with_correct_hash_pin(tmp_path):
    # The real failure: a reviewed plan pointed at the ADMITTED.json completion
    # receipt. Its hash pin is correct, so hash-only preflight passed; the
    # attempt-schema gate must still hold and never accept completion as proof.
    completion={'schema':'onoes-cloud-owner-result/v1','state':'admitted',
        'attemptId':ATTEMPT_ID,'reviewSha256':REVIEW_SHA256,'bindingSha256':'c'*64}
    plan,owner,service=build(tmp_path,admission=completion)
    assert digest_of(owner['historicalAdmission']['path'])==owner['historicalAdmission']['sha256']
    held(lambda:entry._qualify_renewal_history(plan,owner,service))


def test_rejects_mismatched_hash_pin(tmp_path):
    plan,owner,service=build(tmp_path)
    path=Path(owner['historicalAdmission']['path'])
    path.write_bytes(path.read_bytes()+b' ')
    held(lambda:entry._qualify_renewal_history(plan,owner,service))


def test_rejects_wrong_binding_fingerprint(tmp_path):
    other={'store':dict(STORE,store_id='store-99'),'agent_id':'cyony'}
    plan,owner,service=build(tmp_path,service={'agentHomeBindings':[other],
        'projectReaderBindings':[{'binding':{'store':dict(STORE,store_id='store-99'),
            'principal_id':'context-cyony','project_id':'onoes-mesh'}}]})
    held(lambda:entry._qualify_renewal_history(plan,owner,service))


def test_rejects_malformed_and_duplicate_json(tmp_path):
    plan,owner,service=build(tmp_path)
    path=Path(owner['historicalAdmission']['path'])
    path.write_bytes(b'{not json')
    owner['historicalAdmission']['sha256']=digest_of(path)
    held(lambda:entry._qualify_renewal_history(plan,owner,service))
    plan,owner,service=build(tmp_path)
    path=Path(owner['historicalAdmission']['path'])
    path.write_bytes(b'{"schema":"'+ATTEMPT_SCHEMA.encode()+b'","schema":"'+ATTEMPT_SCHEMA.encode()+b'"}')
    path.write_bytes(path.read_bytes())
    owner['historicalAdmission']['sha256']=digest_of(path)
    held(lambda:entry._qualify_renewal_history(plan,owner,service))


def test_rejects_wrong_scope_and_principal(tmp_path):
    plan,owner,service=build(tmp_path,service={'agentHomeBindings':[
            {'store':dict(STORE,scope_id='agent/cyony/private'),'agent_id':'cyony'}],
        'projectReaderBindings':[{'binding':{'store':dict(STORE,scope_id='agent/cyony/private'),
            'principal_id':'context-cyony','project_id':'onoes-mesh'}}]})
    held(lambda:entry._qualify_renewal_history(plan,owner,service))
    plan,owner,service=build(tmp_path,service={'agentHomeBindings':[
            {'store':dict(STORE),'agent_id':'someone-else'}],
        'projectReaderBindings':[{'binding':{'store':dict(STORE),'principal_id':'context-cyony',
            'project_id':'onoes-mesh'}}]})
    held(lambda:entry._qualify_renewal_history(plan,owner,service))


def test_rejects_non_strict_revocation_booleans(tmp_path):
    plan,owner,service=build(tmp_path,revocation={'revokedPrincipals':['cyony','context-cyony'],
        'recordsAndCustodyRetained':1,'retryAuthorized':False})
    held(lambda:entry._qualify_renewal_history(plan,owner,service))
    plan,owner,service=build(tmp_path,revocation={'revokedPrincipals':['cyony','context-cyony'],
        'recordsAndCustodyRetained':True,'retryAuthorized':0})
    held(lambda:entry._qualify_renewal_history(plan,owner,service))


def test_rejects_self_references_and_missing_anchors(tmp_path):
    plan,owner,service=build(tmp_path,owner_attempt_id=ATTEMPT_ID)
    held(lambda:entry._qualify_renewal_history(plan,owner,service))
    plan,owner,service=build(tmp_path,review_sha256=PLAN_SHA256)
    held(lambda:entry._qualify_renewal_history(plan,owner,service))
    plan,owner,service=build(tmp_path)
    os.remove(owner['historicalAdmission']['path'])
    held(lambda:entry._qualify_renewal_history(plan,owner,service))


def test_rejects_mutable_callbacks_before_any_mutation(tmp_path):
    # A service that mutates through an arbitrary callback must never be
    # invoked: the gate is metadata-only and holds on the first malformed
    # collection it inspects.
    plan,owner,service=build(tmp_path)
    calls=[]

    class HostileList(list):
        def __iter__(self):
            calls.append('iter')
            return iter([])

    service['agentHomeBindings']=HostileList()
    service['projectReaderBindings']=HostileList()
    held(lambda:entry._qualify_renewal_history(plan,owner,service))
    assert calls==[]
