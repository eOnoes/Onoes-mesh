"""Exact retained legacy accounting in a separately approved renewal window.

Binds the unchanged canonical policy/accounting to a NEW explicit v3 grant.
Not live permission: renewal execution stays held until a future adapter, and
production retirement stays REQUIRED_SEPARATELY. Fixture helpers are reused
verbatim from the read-only sibling test module.
"""
import copy

import pytest

import cloud_install_entry as entry
import cloud_legacy_case_policy as policy
from cloud_legacy_case_policy import validate_policy as direct_validate_policy
import cloud_phase_runner as runner
from test_cloud_legacy_case_policy import (canonical_hash, fixture_accounting,
                                           fixture_auth, fixture_policy,
                                           validate)

V3_DECISION = "approve_cyony_existing_home_and_mesh_reader_renewal_window"
PLAN_HASH = "b" * 64


def renewal_plan(descriptor="present"):
    plan = {"schema": "onoes-cloud-renewal-window/v1", "agentId": "cyony",
            "readerPrincipal": "context-cyony", "sharedProject": "onoes-mesh",
            "modelCalls": 0, "maintenanceTask": entry.TASK}
    if descriptor == "present":
        # Shape only for the auth helpers; full _test_accounting separately
        # validates real original-attempt references in the master window.
        plan["legacyCasePolicy"] = {"path": "synthetic.json",
                                    "sha256": canonical_hash(fixture_policy()),
                                    "originalAttempts": {}}
    elif descriptor == "none":
        plan["legacyCasePolicy"] = None
    elif descriptor == "malformed":
        plan["legacyCasePolicy"] = {"path": "synthetic.json", "sha256": "z" * 64}
    return plan


LEGACY_CASE_SHA256 = "legacyCaseSha256"


def v3_auth(plan_sha256=PLAN_HASH, policy_sha256=None, extra=False):
    auth = {"schema": "onoes-cloud-install-authorization/v3", "owner": "Eddie",
            "decision": V3_DECISION, "planSha256": plan_sha256}
    if policy_sha256 is not None:
        # Exact 5-key v3 form: legacyCaseSha256 bound to the unchanged
        # canonical policy hash; this helper never translates a v2 grant.
        auth[LEGACY_CASE_SHA256] = policy_sha256
    if extra:
        auth["scope"] = "everything"
    return auth


def test_owner_authorization_accepts_both_exact_v3_forms():
    # The real owner_authorization and NativePhases constructor run unchanged;
    # the constructor itself performs no I/O, so no execute/execute_once mock
    # is needed to prove that.
    plain = v3_auth()
    assert entry.owner_authorization(renewal_plan("absent"), PLAN_HASH, plain) == plain
    auth = v3_auth(policy_sha256=canonical_hash(fixture_policy()))
    assert entry.owner_authorization(renewal_plan(), PLAN_HASH, auth) == auth
    assert runner.NativePhases(renewal_plan(), PLAN_HASH, auth, "evidence").renewal
    assert runner.NativePhases(renewal_plan("absent"), PLAN_HASH, plain, "evidence").renewal


def test_owner_authorization_and_phases_reject_mismatched_binding():
    policy_hash = canonical_hash(fixture_policy())
    bad = [
        (renewal_plan("none"), v3_auth(policy_sha256=policy_hash)),
        (renewal_plan("malformed"), v3_auth(policy_sha256="z" * 64)),
        (renewal_plan(), v3_auth()),
        (renewal_plan("absent"), v3_auth(policy_sha256=policy_hash)),
        (renewal_plan(), v3_auth(policy_sha256="c" * 64)),
        (renewal_plan(), v3_auth(policy_sha256=policy_hash, extra=True)),
        (renewal_plan(), fixture_auth(policy_sha256=policy_hash)),
        (renewal_plan(), {"schema": "onoes-cloud-install-authorization/v1",
                          "owner": "Eddie", "decision": entry.DECISION,
                          "planSha256": PLAN_HASH}),
        (renewal_plan("absent"), fixture_auth(policy_sha256=policy_hash)),
    ]
    for plan, auth in bad:
        with pytest.raises(entry.InstallHeld):
            entry.owner_authorization(plan, PLAN_HASH, auth)
        with pytest.raises(runner.PhaseTransportHeld):
            runner.NativePhases(plan, PLAN_HASH, auth, "evidence")


def test_pure_validator_accepts_v3_and_keeps_v2_positive():
    p, a = fixture_policy(), fixture_accounting()
    ph = canonical_hash(p)
    v2 = validate(p, a, fixture_auth(plan_sha256=PLAN_HASH, policy_sha256=ph),
                  plan_sha256=PLAN_HASH)
    v3 = direct_validate_policy(p, a, v3_auth(policy_sha256=ph),
                                plan_sha256=PLAN_HASH, policy_sha256=ph)
    assert v3 == v2
    assert v3["productionRetirement"] == "REQUIRED_SEPARATELY"
    assert v3["namesReserved"] is True and v3["rerunAllowed"] is False
    assert v3["cleanupAllowed"] is False and "remaining" not in v3
    kept = [dict(x) for x in fixture_accounting()["quarantinedTests"]]
    assert v3["quarantinedTests"] == kept


def test_pure_validator_rejects_bad_v3_grants():
    p, ph = fixture_policy(), canonical_hash(fixture_policy())
    for auth in ({"schema": "onoes-cloud-install-authorization/v3", "owner": "NotEddie",
                  "decision": V3_DECISION, "planSha256": PLAN_HASH, "legacyCaseSha256": ph},
                 {"schema": "onoes-cloud-install-authorization/v2", "owner": "Eddie",
                  "decision": V3_DECISION, "planSha256": PLAN_HASH, "legacyCaseSha256": ph},
                 {"schema": "onoes-cloud-install-authorization/v3", "owner": "Eddie",
                  "decision": policy.AUTH_DECISION, "planSha256": PLAN_HASH, "legacyCaseSha256": ph},
                 {"schema": "onoes-cloud-install-authorization/v3", "owner": "Eddie",
                  "decision": V3_DECISION, "planSha256": "d" * 64, "legacyCaseSha256": ph},
                 v3_auth(policy_sha256=ph, extra=True)):
        with pytest.raises(policy.PolicyHeld):
            validate(p, fixture_accounting(), auth, plan_sha256=PLAN_HASH, policy_sha256=ph)


@pytest.mark.parametrize("path,value", [
    ("0.retirement", "RETIRED"),
    ("0.originalAttemptSha256", "0" * 64),
    ("0.cleanupAllowed", True),
    ("1.observedOutcome", "SUCCESS"),
])
def test_mutated_case_rejected_even_with_recomputed_hash_and_v3_auth(path, value):
    p = fixture_policy()
    p["actors"][int(path.partition(".")[0])][path.partition(".")[2]] = value
    ph = canonical_hash(p)
    auth = v3_auth(policy_sha256=ph)
    with pytest.raises(policy.PolicyHeld):
        validate(p, fixture_accounting(), auth, plan_sha256=PLAN_HASH, policy_sha256=ph)


def test_mutated_residual_assumption_rejected_even_with_v3_auth():
    p = fixture_policy()
    extra = list(policy.REQUIRED_ASSUMPTIONS) + ["retirement_implied"]
    p["residualAssumptionsAccepted"] = extra
    ph = canonical_hash(p)
    auth = v3_auth(policy_sha256=ph)
    with pytest.raises(policy.PolicyHeld):
        validate(p, fixture_accounting(), auth, plan_sha256=PLAN_HASH, policy_sha256=ph)


def test_validator_inputs_never_mutated():
    p, a = fixture_policy(), fixture_accounting()
    p_before, a_before = copy.deepcopy(p), copy.deepcopy(a)
    ph = canonical_hash(p)
    auth = v3_auth(policy_sha256=ph)
    auth_before = copy.deepcopy(auth)
    assert validate(p, a, auth, plan_sha256=PLAN_HASH, policy_sha256=ph)
    assert p == p_before and a == a_before and auth == auth_before
