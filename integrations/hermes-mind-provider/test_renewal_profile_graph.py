"""Synthetic closed profile graph retargeting; no live metadata."""

import copy
import hashlib

import pytest

import renewal_profile_graph as rpg
from renewal_profile_graph import ProfileDraftHeld, canonical, retarget

ROLES = rpg.ROLES
OLD_SDK = "/old-sdk"
NEW_SDK = "/new-sdk"
ADDED = {m: chr(97 + i) * 64 for i, m in enumerate(rpg.SDK_MODULES)}
POSIX_PINS = [NEW_SDK + "/" + m for m in rpg.SDK_MODULES]


def sha(v):
    return hashlib.sha256(canonical(v)).hexdigest()


def body(role, **extra):
    b = {"schema": "draft/1", "credentialPath": "/secrets/cred.key",
         "actions": ["renew"], "settings": {"ttl": 10},
         "reviewRef": "rev-" + role,
         "sourceHashes": {OLD_SDK + "/onoes_mind/__init__.py": "a" * 64},
         "roleMarker": role}
    b.update(extra)
    return b


def fixture():
    profiles = {r: {"target": "/p/" + r, "body": body(r)} for r in ROLES}
    runtime = sha(profiles["runtime"]["body"])
    profiles["runtime"]["body"]["sdkOld"] = "/old-sdk/lib.py"
    runtime = sha(profiles["runtime"]["body"])
    profiles["service"]["body"]["serviceRuntimeProfilePath"] = "/p/runtime"
    profiles["service"]["body"]["serviceRuntimeProfileSha256"] = runtime
    service = sha(profiles["service"]["body"])
    profiles["writer-approval"]["body"]["profiles"] = [service]
    writer = sha(profiles["writer-approval"]["body"])
    profiles["connected"]["body"]["projectSync"] = {
        "path": "/p/writer-approval", "hash": writer}
    connected = sha(profiles["connected"]["body"])
    profiles["memory"]["body"]["profileSha256"] = connected
    memory = sha(profiles["memory"]["body"])
    profiles["startup"]["body"]["memoryApprovalSha256"] = memory
    path_map = {"/p/" + r: "/n/" + r for r in ROLES}
    path_map["/p/known-extra"] = "/n/known-extra"
    return profiles, path_map


def call(profiles, path_map, old=OLD_SDK, new=NEW_SDK, added=None):
    return retarget(profiles, path_map=path_map, old_sdk=old, new_sdk=new,
                    added_sdk_sources=ADDED if added is None else added)


def test_happy_path_links_and_pins():
    profiles, path_map = fixture()
    before = copy.deepcopy(profiles)
    out = call(profiles, path_map)
    assert set(out) == set(ROLES)
    assert profiles == before  # input never mutated
    new_runtime = out["runtime"]["sha256"]
    assert out["service"]["body"]["serviceRuntimeProfilePath"] == "/n/runtime"
    assert out["service"]["body"]["serviceRuntimeProfileSha256"] == new_runtime
    assert out["writer-approval"]["body"]["profiles"] == [out["service"]["sha256"]]
    assert out["connected"]["body"]["projectSync"] == {
        "path": "/n/writer-approval", "hash": out["writer-approval"]["sha256"]}
    assert out["memory"]["body"]["profileSha256"] == out["connected"]["sha256"]
    assert out["startup"]["body"]["memoryApprovalSha256"] == out["memory"]["sha256"]
    assert (out["service"]["body"]["serviceRuntimeProfileSha256"]
            == sha(out["runtime"]["body"]))
    assert (out["writer-approval"]["body"]["profiles"]
            == [sha(out["service"]["body"])])
    assert (out["connected"]["body"]["projectSync"]["hash"]
            == sha(out["writer-approval"]["body"]))
    assert (out["memory"]["body"]["profileSha256"]
            == sha(out["connected"]["body"]))
    assert (out["startup"]["body"]["memoryApprovalSha256"]
            == sha(out["memory"]["body"]))
    for role in ROLES:
        assert out[role]["target"] == "/n/" + role
        assert out[role]["sha256"] == sha(out[role]["body"])
        for key in ("credentialPath", "actions", "settings"):
            assert out[role]["body"][key] == before[role]["body"][key]
        pins = {k: v for k, v in out[role]["body"]["sourceHashes"].items()
                if k.startswith(NEW_SDK)}
        # original 1 pin retained + exactly 3 added full module paths
        assert len(out[role]["body"]["sourceHashes"]) == 4
        assert sorted(pins) == sorted(POSIX_PINS + [NEW_SDK + "/onoes_mind/__init__.py"])
        assert {m: pins[NEW_SDK + "/" + m] for m in rpg.SDK_MODULES} == ADDED
        assert (out["runtime"]["body"]["sdkOld"] == "/new-sdk/lib.py")


def test_windows_sdk_prefix_and_join():
    profiles, path_map = fixture()
    old_win = "C:\\old-sdk"
    new_win = "C:\\new-sdk"
    b = profiles["capture"]["body"]
    b["sourceHashes"][old_win + "\\onoes_mind\\__init__.py"] = "e" * 64
    b["winPath"] = old_win + "\\sub\\mod.py"
    out = call(profiles, path_map, old=old_win, new=new_win)
    assert out["capture"]["body"]["winPath"] == new_win + "\\sub\\mod.py"
    pins = {k for k in out["capture"]["body"]["sourceHashes"]
            if k.startswith(new_win)}
    assert pins == {new_win + "\\onoes_mind\\__init__.py",
                    new_win + "\\onoes_mind\\enrollment_review.py",
                    new_win + "\\onoes_mind\\enrollment_renewal.py",
                    new_win + "\\onoes_mind\\enrollment_revocation.py"}
    assert out["capture"]["body"]["sourceHashes"][new_win + "\\onoes_mind\\enrollment_review.py"] == ADDED[rpg.SDK_MODULES[0]]
    # POSIX old key is not a Windows-root pin: untouched
    assert (OLD_SDK + "/onoes_mind/__init__.py") in out["capture"]["body"]["sourceHashes"]


def test_sdk_key_matching_pin_permitted_mismatch_holds():
    profiles, path_map = fixture()
    match = dict(ADDED)
    key = NEW_SDK + "/" + rpg.SDK_MODULES[0]
    profiles["capture"]["body"]["sourceHashes"][key] = match[rpg.SDK_MODULES[0]]
    out = call(profiles, path_map, added=match)
    assert out["capture"]["body"]["sourceHashes"][key] == match[rpg.SDK_MODULES[0]]
    assert len(out["capture"]["body"]["sourceHashes"]) == 4

    profiles, path_map = fixture()
    profiles["capture"]["body"]["sourceHashes"][key] = "9" * 64
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map)


def test_lookalike_prefix_unrelated_hex_and_plain_hashes_untouched():
    profiles, path_map = fixture()
    b = profiles["handoff"]["body"]
    b["lookalike"] = "/old-sdk-other/x.py"
    b["unrelated"] = "f" * 64
    b["sourceHashes"] = {"/elsewhere/init.py": "b" * 64}
    out = call(profiles, path_map)
    assert out["handoff"]["body"]["lookalike"] == "/old-sdk-other/x.py"
    assert out["handoff"]["body"]["unrelated"] == "f" * 64
    assert out["handoff"]["body"]["sourceHashes"] == {"/elsewhere/init.py": "b" * 64}


def test_dict_key_that_looks_like_role_digest_is_not_dependency():
    profiles, path_map = fixture()
    runtime = sha(profiles["runtime"]["body"])
    profiles["capture"]["body"]["sourceHashes"][runtime] = "c" * 64
    out = call(profiles, path_map)
    # key rewritten only via path map/SDK prefix; the digest value survives
    assert runtime in out["capture"]["body"]["sourceHashes"]
    assert out["capture"]["body"]["sourceHashes"][runtime] == "c" * 64


@pytest.mark.parametrize("mutate", [
    lambda p: p.pop("memory"),
    lambda p: p.update({"extra-role": {"target": "/p/x", "body": {}}}),
    lambda p: p["memory"].pop("body"),
    lambda p: p["memory"].update({"target": ""}),
])
def test_malformed_roles(mutate):
    profiles, path_map = fixture()
    mutate(profiles)
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map)


def test_missing_target_mapping_and_duplicate_target():
    profiles, path_map = fixture()
    bad = dict(path_map)
    del bad["/p/memory"]
    with pytest.raises(ProfileDraftHeld):
        call(profiles, bad)
    dup = dict(path_map)
    dup["/p/memory"] = dup["/p/handoff"]
    with pytest.raises(ProfileDraftHeld):
        call(profiles, dup)


@pytest.mark.parametrize("added", [
    {**ADDED, "onoes_mind/enrollment_renewal.py": "z" * 64},
    {**ADDED, "onoes_mind/enrollment_renewal.py": True},
    {k: v for k, v in ADDED.items() if k != "onoes_mind/enrollment_renewal.py"},
])
def test_bad_module_hash_or_missing_module(added):
    profiles, path_map = fixture()
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map, added=added)


def test_uppercase_hex_module_hash_denied():
    profiles, path_map = fixture()
    bad = dict(ADDED)
    bad[rpg.SDK_MODULES[1]] = "A" * 64
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map, added=bad)


def test_non_dict_path_map_denied():
    profiles, _pm = fixture()
    with pytest.raises(ProfileDraftHeld):
        call(profiles, ["/p/runtime"])


def test_normalized_equal_roots_denied():
    profiles, path_map = fixture()
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map, old="/old-sdk/", new="/old-sdk")
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map, old="/", new="/x")


def test_path_key_collision_holds():
    profiles, path_map = fixture()
    path_map["/p/cap"] = path_map["/p/capture"]
    profiles["handoff"]["body"]["sourceHashes"] = {
        "/p/cap": "c" * 64, "/p/capture": "d" * 64}
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map)


def test_protected_credential_path_mapping_denied():
    profiles, path_map = fixture()
    path_map["/secrets/cred.key"] = "/secrets/new-cred.key"
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map)


def test_protected_nested_binding_mapping_denied():
    profiles, path_map = fixture()
    profiles["handoff"]["body"]["binding"] = {"path": "/p/capture",
                                              "sha": "a" * 64}
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map)


def test_duplicate_original_body_digests_hold():
    profiles, path_map = fixture()
    profiles["handoff"]["body"] = copy.deepcopy(profiles["capture"]["body"])
    with pytest.raises(ProfileDraftHeld):
        call(profiles, path_map)
