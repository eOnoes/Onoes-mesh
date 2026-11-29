import pytest

def _auth_ok(c,kind,token):
    return authenticated(c,kind,token)


def _auth_refused(c,kind,token):
    with pytest.raises(LedgerError) as raised:
        authenticated(c,kind,token)
    return raised.value


_ATTEMPT_KEYS={'schema','attemptId','reviewSha256','bindingSha256','storeId','reviewedStates'}
_ENVELOPE_KEYS={'schema','attemptId','reviewSha256','bindingSha256','renewal'}
_REVOCATION_KEYS={'schema','attemptId','reviewSha256','bindingSha256','revocation'}


class _DictSubclass(dict):
    """Same fields as an approved review; rejected for not being a plain dict."""


def test_full_pair_renewal_then_cancel(context_store):
    import json
    c=make_case(context_store)
    memory_before=memory(c)
    envelopes=renew(c)
    assert len(envelopes)==2
    assert epochs(c)==(3,3)
    assert c.events==['attempt','save-home','receipt-cyony','save-reader','receipt-context-cyony']
    for envelope in envelopes:
        assert set(envelope)==_ENVELOPE_KEYS
        assert envelope['schema']=='onoes-renewed-cloud-enrollment/v1'
        assert envelope['attemptId']=='synthetic-pair-renewal'
        assert envelope['reviewSha256']=='b'*64
        assert isinstance(envelope['bindingSha256'],str)
    assert [e['renewal']['principal_id'] for e in envelopes]==['cyony','context-cyony']
    assert len(c.attempts)==1
    attempt=c.attempts[0]
    assert set(attempt)==_ATTEMPT_KEYS
    assert attempt['schema']=='onoes-cloud-renewal-attempt/v1'
    assert attempt['attemptId']=='synthetic-pair-renewal'
    assert attempt['reviewSha256']=='b'*64
    assert isinstance(attempt['bindingSha256'],str)
    assert attempt['reviewedStates']==c.reviewed
    assert _auth_ok(c,'home',c.new_home[0])=='cyony'
    assert _auth_ok(c,'reader',c.new_reader[0])=='context-cyony'
    _auth_refused(c,'home',c.old_home[0])
    _auth_refused(c,'reader',c.old_reader[0])
    _auth_refused(c,'reader',c.new_home[0])
    _auth_refused(c,'home',c.new_reader[0])
    assert memory(c)==memory_before
    revoked_home=c.new_home[0]
    revoked_reader=c.new_reader[0]
    revocations=cancel(c,envelopes)
    assert len(revocations)==2
    for envelope in revocations:
        assert set(envelope)==_REVOCATION_KEYS
        assert envelope['schema']=='onoes-cloud-renewal-revocation/v1'
        assert envelope['revocation']['records_and_custody_retained'] is True
        assert envelope['revocation']['retry_authorized'] is False
    assert epochs(c)==(4,4)
    _auth_refused(c,'home',revoked_home)
    _auth_refused(c,'reader',revoked_reader)
    assert memory(c)==memory_before
    assert c.old_home and c.old_reader
    for record in c.receipts+c.attempts+c.revocations:
        assert revoked_home not in json.dumps(record)
        assert revoked_reader not in json.dumps(record)


@pytest.mark.parametrize('mutate',
    [lambda r:r.__setitem__('credential_epoch',True),
     lambda r:r.__setitem__('credential_epoch',2.0),
     lambda r:r.__setitem__('state_sha256','0'*64)],
    ids=['bool-epoch','float-epoch','stale-state-sha'])
def test_stale_second_review_refused_before_first_renewal(context_store,mutate):
    c=make_case(context_store)
    bad=deepcopy(c.reviewed)
    mutate(bad[1])
    before=dump(c)
    with pytest.raises(PairHeld):
        renew(c,reviewed_states=bad)
    assert dump(c)==before
    assert c.events==[]
    assert c.attempts==[] and c.receipts==[]
    assert c.new_home==[] and c.new_reader==[]
    assert epochs(c)==(2,2)


def test_dict_subclass_second_review_refused_before_first_renewal(context_store):
    c=make_case(context_store)
    bad=deepcopy(c.reviewed)
    bad[1]=_DictSubclass(bad[1])
    before=dump(c)
    with pytest.raises(PairHeld):
        renew(c,reviewed_states=bad)
    assert dump(c)==before
    assert c.events==[] and c.attempts==[] and c.receipts==[]
    assert c.new_home==[] and c.new_reader==[]
    assert epochs(c)==(2,2)


def test_second_row_drift_after_reviewed_snapshot(context_store):
    c=make_case(context_store)
    c.writer.db.execute("UPDATE principals SET credential_epoch=credential_epoch+1 WHERE principal_id='context-cyony'")
    after_drift=dump(c)
    with pytest.raises(PairHeld):
        renew(c)
    assert dump(c)==after_drift
    assert c.events==[] and c.attempts==[] and c.receipts==[]
    assert c.new_home==[] and c.new_reader==[]
    assert epochs(c)==(2,3)


@pytest.mark.parametrize('result', [False,1,None], ids=['false','one','none'])
def test_attempt_callback_unconfirmed_stops_before_credentials(context_store,result):
    c=make_case(context_store)
    seen=[]
    def persist_attempt(record):
        seen.append(deepcopy(record))
        return result
    before=dump(c)
    with pytest.raises(PairHeld):
        renew(c,persist_attempt=persist_attempt)
    assert len(seen)==1
    assert c.events==[] and c.attempts==[] and c.receipts==[]
    assert c.new_home==[] and c.new_reader==[]
    assert dump(c)==before
    assert epochs(c)==(2,2)


def test_home_custody_save_refused_rolls_back_home_commit(context_store):
    c=make_case(context_store)
    def save_home(token):
        return False
    before=dump(c)
    with pytest.raises(PairHeld):
        renew(c,save_home_token=save_home)
    assert c.events==['attempt']
    assert c.attempts and c.receipts==[]
    assert c.new_home==[] and c.new_reader==[]
    assert dump(c)==before
    assert epochs(c)==(2,2)


def test_receipt_persistence_fails_after_home_commit_then_scoped_cancel(context_store):
    c=make_case(context_store)
    captured=[]
    def persist_receipt(record):
        captured.append(deepcopy(record))
        return False
    before=dump(c)
    memory_before=memory(c)
    with pytest.raises(PairHeld):
        renew(c,persist_receipt=persist_receipt)
    assert epochs(c)==(3,2)
    assert len(c.new_home)==1 and c.new_reader==[]
    assert len(captured)==1
    assert captured[0]['renewal']['principal_id']=='cyony'
    assert c.receipts==[]
    home_token=c.new_home[0]
    assert _auth_ok(c,'home',home_token)=='cyony'
    _auth_refused(c,'home',c.old_home[0])
    _auth_refused(c,'reader',home_token)
    assert memory(c)==memory_before
    assert epochs(c)==(3,2)
    partial=cancel(c,captured)
    assert len(partial)==1
    assert epochs(c)==(4,2)
    _auth_refused(c,'home',home_token)
    _auth_refused(c,'reader',c.old_reader[0])
    assert c.new_reader==[]
    assert len(c.revocations)==1
    assert memory(c)==memory_before
    assert epochs(c)==(4,2)


def test_reader_custody_save_refused_keeps_home_receipt_then_partial_cancel(context_store):
    c=make_case(context_store)
    def save_reader(token):
        return False
    memory_before=memory(c)
    with pytest.raises(PairHeld):
        renew(c,save_reader_token=save_reader)
    assert len(c.receipts)==1
    assert c.receipts[0]['renewal']['principal_id']=='cyony'
    assert epochs(c)==(3,2)
    assert len(c.new_home)==1 and c.new_reader==[]
    first_new_home=c.new_home[0]
    assert _auth_ok(c,'home',first_new_home)=='cyony'
    partial=cancel(c,c.receipts)
    assert len(partial)==1
    assert epochs(c)==(4,2)
    _auth_refused(c,'home',first_new_home)
    assert memory(c)==memory_before
    assert c.new_reader==[]
    assert len(c.receipts)==1


@pytest.mark.parametrize('corrupt',
    [lambda e:e.__setitem__('attemptId','synthetic-pair-renewal-x'),
     lambda e:e['renewal'].__setitem__('principal_id','cyony'),
     lambda e:e['renewal'].__setitem__('credential_epoch',True)],
    ids=['attempt-id','nested-principal','nested-epoch-bool'])
def test_malformed_second_envelope_prevents_first_revocation(context_store,corrupt):
    c=make_case(context_store)
    envelopes=renew(c)
    second=deepcopy(envelopes[1])
    corrupt(second)
    after_renewal=dump(c)
    with pytest.raises(PairHeld):
        cancel(c,[envelopes[0],second])
    assert c.revocations==[]
    assert dump(c)==after_renewal
    assert epochs(c)==(3,3)
    assert _auth_ok(c,'home',c.new_home[0])=='cyony'
    assert _auth_ok(c,'reader',c.new_reader[0])=='context-cyony'


def test_revocation_callback_uncertainty_after_home_commit(context_store):
    c=make_case(context_store)
    memory_before=memory(c)
    envelopes=renew(c)
    captured=[]
    def persist_revocation(record):
        captured.append(deepcopy(record))
        raise RuntimeError('synthetic-private-callback-detail')
    with pytest.raises(PairHeld) as raised:
        cancel(c,envelopes,persist_revocation=persist_revocation)
    assert 'synthetic-private-callback-detail' not in str(raised.value)
    assert len(captured)==1
    assert captured[0]['revocation']['principal_id']=='cyony'
    assert c.revocations==[]
    assert epochs(c)==(4,3)
    _auth_refused(c,'home',c.new_home[0])
    assert _auth_ok(c,'reader',c.new_reader[0])=='context-cyony'
    assert memory(c)==memory_before


def test_cancelled_pair_repeat_cancellation_is_stale(context_store):
    c=make_case(context_store)
    envelopes=renew(c)
    cancel(c,envelopes)
    after_cancellation=dump(c)
    with pytest.raises(PairHeld):
        cancel(c,envelopes)
    assert dump(c)==after_cancellation
    assert epochs(c)==(4,4)


# === APPROVED PAIR FIXTURE SUPPORT: PRESERVE EXACTLY ===

from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

from test_agent_context import context_store
from test_enrollment_review import snapshot
from test_enrollment_renewal import table_rows
from onoes_mind.agent_home import AgentHome, AgentHomeBinding, enroll_agent_home
from onoes_mind.agent_context import AgentContextBinding, ProjectContextReader
from onoes_mind.context_enrollment import enroll_context_reader
from onoes_mind.enrollment_review import review_revoked_enrollment
from onoes_mind.ledger import LedgerError
from cloud_renewal import PairHeld, renew_pair, revoke_pair

OPERATOR='synthetic-operator'

def make_case(context_store):
    writer,store,_,_=context_store
    home=AgentHomeBinding(store,'cyony')
    reader=AgentContextBinding(store,'context-cyony','onoes-mesh')
    old_home=[];old_reader=[]
    enroll_agent_home(writer,home,operator_token=OPERATOR,save_new_token=lambda t:old_home.append(t) or True)
    enroll_context_reader(writer,reader,operator_token=OPERATOR,save_new_token=lambda t:old_reader.append(t) or True)
    AgentHome(writer,home).remember(old_home[0],event_id='before-pair-renewal',text='synthetic retained profile')
    writer.rotate_credentials('cyony');writer.rotate_credentials('context-cyony')
    reviewed=[review_revoked_enrollment(writer,b,operator_token=OPERATOR) for b in (home,reader)]
    c=SimpleNamespace(writer=writer,home=home,reader=reader,old_home=old_home,old_reader=old_reader,reviewed=reviewed,
        events=[],attempts=[],receipts=[],revocations=[],new_home=[],new_reader=[])
    def save_home(token):c.events.append('save-home');c.new_home.append(token);return True
    def save_reader(token):c.events.append('save-reader');c.new_reader.append(token);return True
    def persist_attempt(record):c.events.append('attempt');c.attempts.append(deepcopy(record));return True
    def persist_receipt(record):c.events.append('receipt-'+record['renewal']['principal_id']);c.receipts.append(deepcopy(record));return True
    def persist_revocation(record):c.events.append('revoke-'+record['revocation']['principal_id']);c.revocations.append(deepcopy(record));return True
    c.options=dict(operator_token=OPERATOR,attempt_id='synthetic-pair-renewal',review_sha256='b'*64,
        reviewed_states=c.reviewed,save_home_token=save_home,save_reader_token=save_reader,
        persist_attempt=persist_attempt,persist_receipt=persist_receipt)
    c.persist_revocation=persist_revocation
    return c

def renew(c,**updates):
    options={**c.options,**updates}
    return renew_pair(c.writer,c.home,c.reader,**options)

def cancel(c,receipts,**updates):
    options=dict(operator_token=OPERATOR,attempt_id=c.options['attempt_id'],review_sha256=c.options['review_sha256'],
        receipts=receipts,persist_revocation=c.persist_revocation)
    options.update(updates)
    return revoke_pair(c.writer,c.home,c.reader,**options)

def authenticated(c,kind,token):
    if kind=='home':return c.writer.authenticate(token)
    with closing(ProjectContextReader(c.home.store.database_path,binding=c.reader)) as reader:
        return reader.authenticate(token)

def dump(c):return snapshot(c.writer)[0]

def epochs(c):
    return tuple(c.writer.db.execute('SELECT credential_epoch FROM principals WHERE principal_id=?',(p,)).fetchone()[0]
        for p in ('cyony','context-cyony'))

def memory(c):return table_rows(c.writer,'cyony')
