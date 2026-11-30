"""Synthetic metadata tests for _qualify_backup_writer_gates (preflight guard).

Dicts/tmp paths only: no filesystem checks, processes, network, SDK, database
or key operations. The helper is pure metadata comparison; these tests cover
the real failed-profile shape (after gate pointing at the NEW writer), exact
gate key sets, malformed profiles/gates, booleans/nonstring/malformed hashes,
missing/relative/traversing/equal receipt paths, not_started refusal, input
immutability and sanitized error text.
"""
import copy
import pytest

from cloud_install_entry import InstallHeld, _qualify_backup_writer_gates

HEX_A='a'*64
HEX_B='b'*64
OLD_ATTEMPT='C:\\services\\writer\\stop-ATTEMPT.json'
OLD_READY='C:\\services\\writer\\stop-RESULT.json'
NEW_ATTEMPT='C:\\services\\new-writer\\start-ATTEMPT.json'
NEW_READY='C:\\services\\new-writer\\start-RESULT.json'
# Placeholder literals that must never surface in sanitized error text.
SECRET_MARKERS=(OLD_ATTEMPT,OLD_READY,NEW_ATTEMPT,NEW_READY,HEX_A,HEX_B)


def gate(attempt=OLD_ATTEMPT,ready=OLD_READY,kind='stopped',profile_sha256=HEX_A):
    return {'kind':kind,'attemptPath':attempt,'readyPath':ready,'profileSha256':profile_sha256}


_UNSET=object()

def profile(gate_body=_UNSET,**extra):
    body={'schema':'onoes-cloud-backup-profile/v1','writerGate':copy.deepcopy(
        gate() if gate_body is _UNSET else gate_body)}
    body.update(extra)
    return body


def accepted_pair():
    shared=gate()
    return profile(shared),profile(shared)


def assert_held(before,after,markers=SECRET_MARKERS):
    with pytest.raises(InstallHeld) as caught:
        _qualify_backup_writer_gates(before,after)
    message=str(caught.value)
    assert message=='Cloud installation held; retain the exact owner window and native receipts'
    for fragment in (*markers,'writerGate','stopped'):
        if fragment:
            assert fragment not in message


def test_accepts_identical_original_stopped_gates():
    before,after=accepted_pair()
    assert _qualify_backup_writer_gates(before,after) is True


def test_accepts_equal_spellings_of_same_gate():
    before=profile(gate(attempt='C:\\services\\writer\\stop-ATTEMPT.json'))
    after=profile(gate(attempt='C:\\services\\writer\\stop-ATTEMPT.json'))
    assert _qualify_backup_writer_gates(before,after) is True


def test_wrong_new_writer_gate_holds_despite_valid_shape():
    # The actual failed profile: otherwise valid, but the after gate names the
    # NEW writer receipts which never existed when the after backup ran.
    before=profile(gate())
    after=profile(gate(attempt=NEW_ATTEMPT,ready=NEW_READY))
    assert_held(before,after)


def test_after_gate_extra_field_holds_even_with_matching_core():
    before=profile(gate())
    shared=gate()
    after=profile({**shared,'note':'alias'})
    assert_held(before,after)


def test_missing_gate_key_holds():
    for key in ('kind','attemptPath','readyPath','profileSha256'):
        partial=gate()
        del partial[key]
        assert_held(profile(partial),profile(partial),markers=(OLD_ATTEMPT,OLD_READY,HEX_A,key))


def test_extra_gate_key_holds():
    shared={**gate(),'writerId':'original'}
    assert_held(profile(shared),profile(shared))


def test_non_dict_profiles_hold():
    before,after=accepted_pair()
    for bad in (None,'profile',[],42,True):
        assert_held(bad,copy.deepcopy(after))
        assert_held(copy.deepcopy(before),bad)


def test_missing_writer_gate_holds():
    before=profile();after=profile()
    del before['writerGate']
    assert_held(before,after)
    before,after=accepted_pair()
    del after['writerGate']
    assert_held(before,after)


def test_non_dict_gate_holds():
    for bad in (None,'gate',[],True):
        assert_held(profile(bad),profile(bad))


def test_nonstring_hash_holds():
    for bad in (int('0',16),['a']*64,None):
        before=profile(gate(profile_sha256=bad))
        after=profile(gate(profile_sha256=bad))
        assert_held(before,after)


def test_boolean_hash_holds():
    # True/False are ints, not str: rejected by the strict type check.
    for bad in (True,False):
        shared=gate(profile_sha256=bad)
        assert_held(profile(shared),profile(shared))


def test_malformed_hash_holds():
    for bad in ('a'*63,'a'*65,'A'*64,'g'*64,'a'*63+'A',' '*64,''):
        before=profile(gate(profile_sha256=bad))
        after=profile(gate(profile_sha256=bad))
        assert_held(before,after,markers=(bad,))


def test_hash_case_mismatch_between_gates_holds():
    before=profile(gate(profile_sha256=HEX_A))
    after=profile(gate(profile_sha256=HEX_B))
    assert_held(before,after)


def test_missing_or_nonstring_receipt_paths_hold():
    for missing in (None,'',42,True,['x']):
        for key in ('attemptPath','readyPath'):
            shared=gate(**{{'attemptPath':'attempt','readyPath':'ready'}[key]:missing})
            assert_held(profile(shared),profile(shared))


def test_relative_receipt_paths_hold():
    for bad in ('stop-ATTEMPT.json','.\\stop-ATTEMPT.json','relative/stop-ATTEMPT.json'):
        shared=gate(attempt=bad)
        assert_held(profile(shared),profile(shared))


def test_traversing_receipt_paths_hold():
    for bad in ('C:\\services\\writer\\..\\stop-ATTEMPT.json',
                'C:\\services\\..\\..\\windows\\stop-ATTEMPT.json',
                'C:\\services\\writer\\sub\\..\\stop-ATTEMPT.json'):
        shared=gate(attempt=bad)
        assert_held(profile(shared),profile(shared))


def test_noncanonical_spelling_holds():
    # Mixed separators and a trailing separator are not the canonical
    # spelling; the helper admits no unreviewed path aliases.
    for bad in ('C:\\services/writer\\stop-ATTEMPT.json',
                'C:\\services\\writer\\stop-ATTEMPT.json\\'):
        shared=gate(attempt=bad)
        assert_held(profile(shared),profile(shared),markers=(OLD_ATTEMPT,OLD_READY,HEX_A))


def test_equal_attempt_and_ready_paths_hold():
    shared=gate(attempt=OLD_ATTEMPT,ready=OLD_ATTEMPT)
    assert_held(profile(shared),profile(shared))


def test_not_started_kind_holds():
    for kind in ('not_started','absent','new','running','Stopped','stopped ',None,True):
        shared=gate(kind=kind)
        assert_held(profile(shared),profile(shared))


def test_absent_gate_is_not_accepted_as_stopped_proof():
    before=profile(gate())
    after=profile()
    after['writerGate']=None
    assert_held(before,after)
    after=profile()
    after['writerGate']={'kind':'absent'}
    assert_held(before,after)


def test_inputs_unchanged_on_success():
    before,after=accepted_pair()
    before_copy=copy.deepcopy(before);after_copy=copy.deepcopy(after)
    assert _qualify_backup_writer_gates(before,after) is True
    assert before==before_copy and after==after_copy


def test_inputs_unchanged_on_failure():
    before=profile(gate())
    after=profile(gate(attempt=NEW_ATTEMPT,ready=NEW_READY))
    before_copy=copy.deepcopy(before);after_copy=copy.deepcopy(after)
    assert_held(before,after)
    assert before==before_copy and after==after_copy


def test_tmp_path_metadata_pair_accepted_without_file_io():
    # Synthetic tmp-style absolute spellings only; the helper never touches
    # the filesystem, and these paths deliberately do not exist.
    shared=gate(attempt='C:\\tmp\\writer-gate-tests\\missing-stop-ATTEMPT.json',
        ready='C:\\tmp\\writer-gate-tests\\missing-stop-RESULT.json')
    assert _qualify_backup_writer_gates(profile(shared),profile(shared)) is True


def test_same_windows_receipt_different_case_is_rejected():
    shared=gate(attempt=OLD_ATTEMPT,ready=OLD_ATTEMPT.upper())
    assert_held(profile(shared),profile(shared))
