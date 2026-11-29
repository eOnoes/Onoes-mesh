"""Pure twelve-profile renewal draft transformation; no activation or I/O."""

import copy
import hashlib
import json

ROLES = (
    "capture-approval", "capture", "connected-approval", "connected",
    "handoff", "memory", "reader-runtime", "reader-service", "runtime",
    "service", "startup", "writer-approval",
)
SDK_MODULES = (
    "onoes_mind/enrollment_review.py",
    "onoes_mind/enrollment_renewal.py",
    "onoes_mind/enrollment_revocation.py",
)
HEXCHARS = set("0123456789abcdef")
PROTECTED = (
    "schema", "ownerSid", "binding", "agentHomeBindings", "handoffBinding",
    "projectReaderBindings", "projects", "projectReads", "agentHomes",
    "handoffRefresh", "scopeId", "storeId", "reviewRef",
    "operatorProfilePath", "operatorProfileSha256", "credentialPath",
    "operationId", "actions", "settings", "codexDesktopOptions",
)


class ProfileDraftHeld(ValueError):
    """Fixed generic hold error for any invalid or unresolvable draft."""


def canonical(value):
    try:
        text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError):
        raise ProfileDraftHeld("renewal draft cannot be canonicalized")
    return text.encode("utf-8")


def _sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _nonempty_str(v):
    return isinstance(v, str) and v != ""


def _exact_dict(value, keys):
    return (type(value) is dict and set(value.keys()) == set(keys)
            and all(_nonempty_str(k) for k in value.keys()))


def _is_hex64(v):
    return isinstance(v, str) and len(v) == 64 and set(v) <= HEXCHARS


def _normalize_roots(old_sdk, new_sdk):
    """Strip SDK roots; empty or equal normalized roots are invalid."""
    if not _nonempty_str(old_sdk) or not _nonempty_str(new_sdk):
        raise ProfileDraftHeld("renewal draft is invalid")
    old_root = old_sdk.rstrip("/\\")
    new_root = new_sdk.rstrip("/\\")
    if not old_root or not new_root or old_root == new_root:
        raise ProfileDraftHeld("renewal draft is invalid")
    return old_root, new_root


def _has_old_sdk_key(d, old_root):
    for k in d.keys():
        if (isinstance(k, str)
                and (k == old_root
                     or (k.startswith(old_root)
                         and k[len(old_root):len(old_root) + 1] in "/\\"))):
            return True
    return False


def _map_path(s, path_map, old_root, new_root):
    """Apply path_map / old-SDK-root prefix rewriting to one path-like string."""
    if s in path_map:
        return path_map[s]
    if s == old_root or (s.startswith(old_root)
                         and s[len(old_root)] in "/\\"):
        return new_root + s[len(old_root):]
    return s


def _walk_strings(value):
    """Yield string VALUES only: dictionary keys are never hash dependencies."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            for s in _walk_strings(v):
                yield s
    elif isinstance(value, list):
        for item in value:
            for s in _walk_strings(item):
                yield s


def _transform_body(value, role, sha_to_role, new_sha, path_map, old_root,
                    new_root, added, old_sdk):
    """Rewrite one value AND append SDK pins to eligible sourceHashes maps.

    Dict recursion pairs the ORIGINAL value for the ORIGINAL key, so pin
    eligibility is decided against pre-rewrite structure.  Each dict is
    returned alongside its own processed ORIGINAL value, so an outer list can
    pair items positionally without any global state.
    """
    if isinstance(value, str):
        if value in sha_to_role:
            target = sha_to_role[value]
            if target == role:
                raise ProfileDraftHeld("renewal draft self hash reference")
            if target not in new_sha:
                raise ProfileDraftHeld("renewal draft dependency cycle")
            return new_sha[target], value
        return _map_path(value, path_map, old_root, new_root), value
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            nk = _map_path(k, path_map, old_root, new_root) if isinstance(k, str) else k
            if nk in out:
                raise ProfileDraftHeld("renewal draft path key collision")
            out[nk], ov = _transform_body(v, role, sha_to_role, new_sha,
                                          path_map, old_root, new_root,
                                          added, old_sdk)
            if (k == "sourceHashes" and type(v) is dict
                    and _has_old_sdk_key(v, old_root)):
                _pin_sdk_modules(out[nk], v, added, old_sdk, new_root)
        return out, value
    if isinstance(value, list):
        items = []
        for item in value:
            nv, _ov = _transform_body(item, role, sha_to_role, new_sha,
                                      path_map, old_root, new_root,
                                      added, old_sdk)
            items.append(nv)
        return items, value
    return copy.deepcopy(value), value


def _pin_sdk_modules(pin_map, orig_map, added, old_sdk, new_root):
    """Add the three new SDK module pins into an eligible sourceHashes map."""
    if type(pin_map) is not dict or type(orig_map) is not dict:
        raise ProfileDraftHeld("renewal draft SDK pin mismatch")
    # Eligibility was established against the original map by the caller.
    sep = "\\" if "\\" in new_root else "/"
    for rel in SDK_MODULES:
        key = new_root + sep + rel.replace("/", sep)
        if key in pin_map:
            if pin_map[key] != added[rel]:
                raise ProfileDraftHeld("renewal draft SDK pin mismatch")
        else:
            pin_map[key] = added[rel]


def _protected_ok(old_body, new_body):
    """Protected top-level values must be byte-identical under canonical form."""
    for key in PROTECTED:
        if key in old_body:
            if key not in new_body:
                raise ProfileDraftHeld("renewal draft protected value changed")
            if canonical(old_body[key]) != canonical(new_body[key]):
                raise ProfileDraftHeld("renewal draft protected value changed")
    return True


def retarget(profiles, *, path_map, old_sdk, new_sdk, added_sdk_sources):
    if not _exact_dict(profiles, ROLES):
        raise ProfileDraftHeld("renewal draft is invalid")
    for role in ROLES:
        entry = profiles[role]
        if not _exact_dict(entry, ("target", "body")):
            raise ProfileDraftHeld("renewal draft is invalid")
        if not _nonempty_str(entry["target"]) or type(entry["body"]) is not dict:
            raise ProfileDraftHeld("renewal draft is invalid")
    if type(path_map) is not dict:
        raise ProfileDraftHeld("renewal draft is invalid")
    if not _exact_dict(path_map, path_map.keys()):
        raise ProfileDraftHeld("renewal draft is invalid")
    if not all(_nonempty_str(k) and _nonempty_str(v) for k, v in path_map.items()):
        raise ProfileDraftHeld("renewal draft is invalid")
    if any(profiles[r]["target"] not in path_map for r in ROLES):
        raise ProfileDraftHeld("renewal draft is invalid")
    old_root, new_root = _normalize_roots(old_sdk, new_sdk)
    if not _exact_dict(added_sdk_sources, SDK_MODULES):
        raise ProfileDraftHeld("renewal draft is invalid")
    if any(not _is_hex64(h) for h in added_sdk_sources.values()):
        raise ProfileDraftHeld("renewal draft is invalid")

    old_targets = [profiles[r]["target"] for r in ROLES]
    new_targets = [path_map[profiles[r]["target"]] for r in ROLES]
    if len(set(new_targets)) != len(new_targets):
        raise ProfileDraftHeld("renewal draft is invalid")
    if any(t in new_targets for t in old_targets):
        raise ProfileDraftHeld("renewal draft is invalid")

    orig = {r: copy.deepcopy(profiles[r]["body"]) for r in ROLES}
    old_sha = {}
    for r in ROLES:
        digest = _sha(orig[r])
        if digest in old_sha.values():
            raise ProfileDraftHeld("renewal draft is invalid")
        old_sha[r] = digest
    sha_to_role = {v: k for k, v in old_sha.items()}
    new_sha = {}

    # Dependencies come from original JSON STRING VALUES ONLY (never keys).
    deps = {}
    for r in ROLES:
        found = set()
        for s in _walk_strings(orig[r]):
            if s in sha_to_role:
                found.add(sha_to_role[s])  # self-dependencies count too
        deps[r] = found

    pending = set(ROLES)
    for _ in range(len(ROLES)):  # finite no-progress guard
        if not pending:
            break
        ready = [r for r in pending if deps[r] <= set(new_sha)]
        if not ready:
            raise ProfileDraftHeld("renewal draft dependency cycle")
        for r in ready:
            body, _old = _transform_body(orig[r], r, sha_to_role, new_sha,
                                         path_map, old_root, new_root,
                                         added_sdk_sources, old_sdk)
            if not _protected_ok(orig[r], body):
                raise ProfileDraftHeld("renewal draft protected value changed")
            # Digest is computed AFTER this role's SDK pins were added, so any
            # downstream reference equals exactly the returned digest.
            new_sha[r] = _sha(body)
            pending.discard(r)
    if pending:
        raise ProfileDraftHeld("renewal draft dependency cycle")

    result = {}
    for r in ROLES:
        body, _old = _transform_body(orig[r], r, sha_to_role, new_sha,
                                     path_map, old_root, new_root,
                                     added_sdk_sources, old_sdk)
        if not _protected_ok(orig[r], body):
            raise ProfileDraftHeld("renewal draft protected value changed")
        result[r] = {"target": path_map[profiles[r]["target"]],
                     "body": body, "sha256": new_sha[r]}
    return result
