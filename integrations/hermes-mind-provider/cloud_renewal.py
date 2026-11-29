"""QFN085 inactive trusted-owner renewal composition over the canonical SDK.

Source-only, not hooked to cloud_owner_entry/runtime yet. The caller owns
the exclusive writer lease, approved historical binding/attempt receipts
and fresh private custody, and follows a source-pinned operator plan; a
successful return is not live approval by this module. This composition
never creates identities, grants or imported memory, never changes epochs
directly, never reads token files, controls services, restores old tokens
or auto-retries; every SDK commit failure or unconfirmed callback stops
here and preserves emitted receipts and custody for operator inspection.
"""

import re

from cloud_enrollment import bindings

from onoes_mind.enrollment_review import review_revoked_enrollment
from onoes_mind.enrollment_renewal import renew_revoked_enrollment
from onoes_mind.enrollment_revocation import revoke_renewed_enrollment


class PairHeld(RuntimeError):
    """Cloud renewal operation unconfirmed; preserve exact custody and receipts"""


_ATTEMPT_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,95}\Z")
_HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")
_MAX_EPOCH = 9223372036854775807

_ATTEMPT_SCHEMA = "onoes-cloud-renewal-attempt/v1"
_ATTEMPT_KEYS = ("schema", "attemptId", "reviewSha256", "bindingSha256",
                 "storeId", "reviewedStates")
_ENVELOPE_KEYS = ("schema", "attemptId", "reviewSha256", "bindingSha256",
                  "renewal")
_REVOCATION_KEYS = ("schema", "attemptId", "reviewSha256", "bindingSha256",
                    "revocation")
_RENEWAL_SCHEMA = "onoes-mind/enrollment-renewal/v1"
_RECEIPT_KEYS = ("schema", "access_kind", "store_id", "principal_id",
                 "previous_epoch", "credential_epoch", "binding_sha256",
                 "state_sha256")
# Review dict keys and value types (credential_epoch is int, the rest str);
# the review SDK returns flat string/int fields only.
_REVIEW_KEYS = ("schema", "access_kind", "store_id", "principal_id",
                "credential_epoch", "binding_sha256", "state_sha256")
_REVIEW_SCHEMA = "onoes-mind/revoked-enrollment-review/v1"
_ROLE_ORDER = ("agent_home", "context_reader")


def _held():
    return PairHeld("Cloud renewal operation unconfirmed; preserve exact "
                    "custody and receipts")


def _check_attempt_id(attempt_id):
    if type(attempt_id) is not str or not _ATTEMPT_RE.match(attempt_id):
        raise _held()


def _check_review_sha256(review_sha256):
    if type(review_sha256) is not str or not _HEX64_RE.match(review_sha256):
        raise _held()


def _check_callbacks(*callbacks):
    for callback in callbacks:
        if not callable(callback):
            raise _held()


def _persist(callback, envelope):
    """Run a persistence callback; only an exact True confirms progress."""
    try:
        saved = callback(envelope)
    except Exception:
        raise _held() from None
    if saved is not True:
        raise _held()


def _check_approved(approved, actual):
    """Validate one approved review, then compare it against the actual SDK
    review: exact keyset and, for EVERY key, type(approved[k]) is
    type(actual[k]) and equal. Type-first comparison blocks bool/int
    equality and dict subclasses; review fields are flat string/int."""
    if type(approved) is not dict:
        raise _held()
    if set(approved) != set(_REVIEW_KEYS):
        raise _held()
    if approved["schema"] != _REVIEW_SCHEMA:
        raise _held()
    for key in _REVIEW_KEYS:
        value = approved[key]
        if key == "credential_epoch":
            if type(value) is not int or value < 2:
                raise _held()
        elif type(value) is not str:
            raise _held()
    if type(actual) is not dict:
        raise _held()
    if set(actual) != set(approved):
        raise _held()
    for key in approved:
        if type(approved[key]) is not type(actual[key]):
            raise _held()
        if approved[key] != actual[key]:
            raise _held()


def _review_pair(ledger, home, reader, operator_token):
    """Read-only SDK review of both bindings; returns the actual SDK dicts
    that later become the reviewed_state inputs (SDK rechecks state at
    commit, so an intervening change is refused there, never retried)."""
    try:
        home_actual = review_revoked_enrollment(ledger, home,
                                                operator_token=operator_token)
        reader_actual = review_revoked_enrollment(ledger, reader,
                                                  operator_token=operator_token)
    except Exception:
        raise _held() from None
    _check_approved(home_actual, home_actual)
    _check_approved(reader_actual, reader_actual)
    if home_actual["access_kind"] != "agent_home":
        raise _held()
    if reader_actual["access_kind"] != "context_reader":
        raise _held()
    return home_actual, reader_actual


def renew_pair(ledger, home, reader, *, operator_token, attempt_id,
               review_sha256, reviewed_states, save_home_token,
               save_reader_token, persist_attempt, persist_receipt):
    """Renew the pinned revoked home/reader pair, attempt receipt first.

    The caller must hold the exclusive writer lease, persist/validate the
    actual historical binding receipts and save each new credential into
    newly exclusive protected custody. Any failure stops here with
    PairHeld, preserving emitted receipts/custody; this module never
    revokes, reissues or erases automatically and never retries.
    """
    try:
        # bindings() is the fixed cyony/context-cyony + shared Mesh gate;
        # any refusal from it or from anything below becomes PairHeld.
        pin = bindings(home, reader)
        _check_attempt_id(attempt_id)
        _check_review_sha256(review_sha256)
        _check_callbacks(save_home_token, save_reader_token, persist_attempt,
                         persist_receipt)
        if type(reviewed_states) not in (list, tuple) or len(
                reviewed_states) != 2:
            raise _held()
        approved_home, approved_reader = _review_pair(ledger, home, reader,
                                                      operator_token)
        # Caller-approved reviewed states must match the actual SDK reviews
        # key-by-key BEFORE any renewal; a bad second review therefore
        # prevents the first renewal from ever being issued.
        for approved, supplied in ((approved_home, reviewed_states[0]),
                                   (approved_reader, reviewed_states[1])):
            _check_approved(approved, supplied)
        attempt = {
            "schema": _ATTEMPT_SCHEMA,
            "attemptId": attempt_id,
            "reviewSha256": review_sha256,
            "bindingSha256": pin,
            "storeId": home.store.store_id,
            "reviewedStates": [approved_home, approved_reader],
        }
        if set(attempt) != set(_ATTEMPT_KEYS):
            raise _held()
        _persist(persist_attempt, attempt)
        envelopes = []
        for binding, approved, save in (
                (home, approved_home, save_home_token),
                (reader, approved_reader, save_reader_token)):
            try:
                receipt = renew_revoked_enrollment(
                    ledger, binding, operator_token=operator_token,
                    reviewed_state=approved, save_new_token=save)
            except Exception:
                raise _held() from None
            if type(receipt) is not dict or set(receipt) != set(_RECEIPT_KEYS):
                raise _held()
            envelope = {
                "schema": "onoes-renewed-cloud-enrollment/v1",
                "attemptId": attempt_id,
                "reviewSha256": review_sha256,
                "bindingSha256": pin,
                "renewal": receipt,
            }
            if set(envelope) != set(_ENVELOPE_KEYS):
                raise _held()
            _persist(persist_receipt, envelope)
            envelopes.append(envelope)
        return tuple(envelopes)
    except PairHeld:
        raise
    except Exception:
        raise _held() from None


def _check_renewal_receipt(receipt, pin, attempt_id, review_sha256, home,
                           reader, index):
    """Validate one owner-built renewal envelope against the pinned pair.

    The per-role SDK binding hash is a different representation from the
    pair pin and is deliberately NOT compared to it; the SDK re-validates
    actual per-role binding and state at commit.
    """
    if type(receipt) is not dict or set(receipt) != set(_ENVELOPE_KEYS):
        raise _held()
    for key in ("schema", "attemptId", "reviewSha256", "bindingSha256"):
        if type(receipt[key]) is not str:
            raise _held()
    if receipt["schema"] != "onoes-renewed-cloud-enrollment/v1":
        raise _held()
    if receipt["attemptId"] != attempt_id:
        raise _held()
    if receipt["reviewSha256"] != review_sha256:
        raise _held()
    if receipt["bindingSha256"] != pin:
        raise _held()
    inner = receipt["renewal"]
    if type(inner) is not dict or set(inner) != set(_RECEIPT_KEYS):
        raise _held()
    for key in _RECEIPT_KEYS:
        if key in ("previous_epoch", "credential_epoch"):
            if type(inner[key]) is not int:
                raise _held()
        elif type(inner[key]) is not str:
            raise _held()
    if inner["schema"] != _RENEWAL_SCHEMA:
        raise _held()
    if inner["access_kind"] != _ROLE_ORDER[index]:
        raise _held()
    if inner["principal_id"] != ("cyony" if index == 0 else "context-cyony"):
        raise _held()
    binding = home if index == 0 else reader
    if inner["store_id"] != binding.store.store_id:
        raise _held()
    previous = inner["previous_epoch"]
    current = inner["credential_epoch"]
    if previous < 2:
        raise _held()
    if current != previous + 1:
        raise _held()
    if current >= _MAX_EPOCH:
        raise _held()
    if not _HEX64_RE.match(inner["binding_sha256"]):
        raise _held()
    if not _HEX64_RE.match(inner["state_sha256"]):
        raise _held()
    return inner


def revoke_pair(ledger, home, reader, *, operator_token, attempt_id,
                review_sha256, receipts, persist_revocation):
    """Revoke renewed home (then optionally reader) from pinned receipts.

    All envelopes are validated before any SDK revocation. The two SDK
    commits are separate: a second drift/failure can leave the first
    revoked, so this returns PairHeld and never pretends an atomic pair
    rollback or blindly retries. A callback error after a confirmed SDK
    commit remains unconfirmed owner progress; preserve original evidence.
    """
    try:
        # bindings() is the fixed cyony/context-cyony + shared Mesh gate;
        # any refusal from it or from anything below becomes PairHeld.
        pin = bindings(home, reader)
        _check_attempt_id(attempt_id)
        _check_review_sha256(review_sha256)
        _check_callbacks(persist_revocation)
        if type(receipts) not in (list, tuple) or len(receipts) not in (1, 2):
            raise _held()
        validated = []
        for index, envelope in enumerate(receipts):
            inner = _check_renewal_receipt(envelope, pin, attempt_id,
                                           review_sha256, home, reader, index)
            validated.append(inner)
        completed = []
        for index, inner in enumerate(validated):
            binding = home if index == 0 else reader
            try:
                result = revoke_renewed_enrollment(
                    ledger, binding, operator_token=operator_token,
                    renewal_receipt=inner)
            except Exception:
                raise _held() from None
            if type(result) is not dict:
                raise _held()
            envelope = {
                "schema": "onoes-cloud-renewal-revocation/v1",
                "attemptId": attempt_id,
                "reviewSha256": review_sha256,
                "bindingSha256": pin,
                "revocation": result,
            }
            if set(envelope) != set(_REVOCATION_KEYS):
                raise _held()
            _persist(persist_revocation, envelope)
            completed.append(envelope)
        return tuple(completed)
    except PairHeld:
        raise
    except Exception:
        raise _held() from None
