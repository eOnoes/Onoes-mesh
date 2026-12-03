"""DRAFT-ONLY runtime source rebind candidate transformation.

This module performs a pure, in-memory metadata transformation intended for a
reviewed runtime code update. It is NOT activation, NOT approval, and NOT an
authority or credential claim. It performs no IO, no filesystem access, no
network, no subprocess, no environment access and no credential handling. Only
the Python standard library (copy, re, pathlib.PureWindowsPath) is used.

The actual required profile shape is fixed by contract:

* ``profile['runtime']`` has EXACTLY the keys ``python``, ``pwsh`` and
  ``mindSource``, each a string, and ``mindSource`` equals the ``old_root``
  string exactly.
* ``profile['sourceHashes']`` is a top-level dict of absolute source pins to
  lowercase-64-hex digests.

The transformation validates a proposed source-hash manifest (before/after) and
rewrites only the package-file pins under ``<old_root>/onoes_mind`` plus
``runtime['mindSource']`` itself. Every other profile field — credentials,
binding, scope/owner/epoch/outcome/terminal/operation/permissions, the runtime
python/pwsh pins and every non-package source pin (exact original spelling and
digest) — is preserved deep-copy equal. The same-grant identity is preserved;
the caller remains responsible for source qualification and owner
authorization. Path validation here is a pure lexical proposal check: native
validators must still verify actual canonical files, hashes, private custody
and owner approval before any run. Existing guards are neither bypassed nor
weakened.

Key canonicalization is consistent everywhere: a canonical package-relative
key is a lowercase backslash-joined string (``onoes_mind\\core\\alpha.py``).
Canonicalization is used for identity/alias detection only — never to merge
distinct pins and never to rewrite preserved key spelling. Raw inputs are
validated before any normalization: raw manifest segments (no PureWindowsPath
pre-collapsing of ``.``/``..``), raw dot/dotdot segments, forbidden filename
characters, drive-anchored absolute roots/pins, ``D:`` short roots and UNC
paths.

All rejected inputs raise ``ValueError('Invalid source rebind draft')`` with no
secrets or internals in the message.
"""

import copy
import re
from pathlib import PureWindowsPath

__all__ = ["rebind_runtime_source"]

_INVALID = "Invalid source rebind draft"

_PACKAGE_PREFIX = "onoes_mind"

_DRIVE_LEAD = re.compile(r"^[A-Za-z]:")
_HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_FORBIDDEN_FILENAME_CHARS = re.compile(r"[<>:\"|?*]")


def _fail():
    raise ValueError(_INVALID)


def _is_plain_str(text):
    return isinstance(text, str) and _CONTROL_CHARS.search(text) is None


def _raw_path_segments(raw):
    """Lexical drive/root split into raw segments; no filesystem access and no
    PureWindowsPath pre-normalization, so raw dot/dotdot segments survive for
    explicit rejection."""
    if not _is_plain_str(raw) or not raw:
        _fail()
    if raw.startswith("\\\\") or raw.startswith("//"):
        _fail()  # UNC rejected
    if not _DRIVE_LEAD.match(raw) or len(raw) < 3 or raw[2] not in ("/", "\\"):
        _fail()  # drive-anchored absolute paths only ("D:", "D:dir" included)
    drive = raw[0].upper() + ":"
    segments = [seg for seg in re.split(r"[\\/]+", raw[3:]) if seg != ""]
    return drive, segments


def _validate_root(raw):
    """Nonempty absolute local Windows root: drive-anchored, no UNC, at least
    one nonempty segment, no raw dot/dotdot segments, no forbidden filename
    characters, no control characters."""
    drive, segments = _raw_path_segments(raw)
    if not segments:
        _fail()  # drive root is not an acceptable package root here
    for segment in segments:
        if segment in (".", ".."):
            _fail()
        if _FORBIDDEN_FILENAME_CHARS.search(segment):
            _fail()
    return drive, tuple(segments)


def _validate_source_pin(raw):
    """Absolute local Windows filename with the same raw validation as roots;
    it must sit inside at least one directory."""
    drive, segments = _raw_path_segments(raw)
    if len(segments) < 2:
        _fail()
    for segment in segments:
        if segment in (".", ".."):
            _fail()
        if _FORBIDDEN_FILENAME_CHARS.search(segment):
            _fail()
    return drive, tuple(segments)


def _validate_digest(value):
    if not isinstance(value, str) or _HEX64.match(value) is None:
        _fail()
    return value


def _canonical_relkey(segments):
    """ONE canonical relative key type everywhere: lowercase backslash string."""
    return "\\".join(segments).lower()


def _validate_manifest(manifest):
    """Exact nonempty dict of package-relative paths -> lowercase64hex digests.
    Raw segments are split lexically (never pre-collapsed through
    PureWindowsPath), must be relative with the package prefix, and
    case/separator alias duplicates are rejected instead of merged."""
    if not isinstance(manifest, dict) or not manifest:
        _fail()
    canonical = {}
    for key, digest in manifest.items():
        if not _is_plain_str(key) or not key:
            _fail()
        if key.startswith(("\\", "/")):
            _fail()  # UNC-shaped relative key, checked before any splitting
        if _DRIVE_LEAD.match(key):
            _fail()  # drive-anchored relative key
        segments = [seg for seg in re.split(r"[\\/]+", key) if seg != ""]
        if not segments or segments[0].lower() != _PACKAGE_PREFIX:
            _fail()  # rooted/leading-separator key that is not package-rooted
        for segment in segments:
            if segment in (".", "..") or _FORBIDDEN_FILENAME_CHARS.search(segment):
                _fail()  # reject before normalization
        if len(segments) < 2:
            _fail()  # a file inside the package directory, at minimum
        rel = _canonical_relkey(segments)
        if rel in canonical:
            _fail()  # case/separator alias duplicate
        canonical[rel] = _validate_digest(digest)
    return canonical


def _under(drive, segments, parent_drive, parent_segments):
    if drive != parent_drive or len(segments) <= len(parent_segments):
        return False
    for mine, theirs in zip(segments, parent_segments):
        if mine.lower() != theirs.lower():
            return False
    return True


def _rel_under(segments, parent_segments):
    return tuple(segments[len(parent_segments):])


def rebind_runtime_source(profile, *, old_root, new_root, before, after):
    """Produce a DRAFT-ONLY rebound profile copy.

    Only ``profile['runtime']['mindSource']`` and the package pins inside
    top-level ``profile['sourceHashes']`` change. ``runtime`` must have exactly
    the keys python, pwsh and mindSource; python and pwsh are preserved
    verbatim. All other fields, including every credential/binding/scope/owner/
    epoch/outcome/terminal/operation/permission value and every non-package
    source pin (exact original key spelling and digest), are deep-copy
    preserved and the same-grant identity is preserved. The caller is
    responsible for source qualification and owner authorization; nothing here
    activates, approves or issues authority. Raises
    ValueError('Invalid source rebind draft') for any invalid input. The
    original profile is never modified.
    """
    if not isinstance(profile, dict):
        _fail()
    if not _is_plain_str(old_root) or not _is_plain_str(new_root):
        _fail()
    old_drive, old_segments = _validate_root(old_root)
    new_drive, new_segments = _validate_root(new_root)
    old_canon = _canonical_relkey((old_drive,) + old_segments)
    new_canon = _canonical_relkey((new_drive,) + new_segments)
    if old_canon == new_canon:
        _fail()  # roots must differ

    # Root isolation: neither root may be the other or an ancestor/descendant.
    if _under(old_drive, old_segments, new_drive, new_segments):
        _fail()
    if _under(new_drive, new_segments, old_drive, old_segments):
        _fail()

    before_map = _validate_manifest(before)
    after_map = _validate_manifest(after)
    if set(before_map) != set(after_map):
        _fail()  # matched relative set must cover one whole manifest
    matched = frozenset(before_map)
    if not matched:
        _fail()

    # Contract-fixed runtime: EXACTLY python, pwsh, mindSource, all strings.
    runtime = profile.get("runtime")
    if not isinstance(runtime, dict) or set(runtime.keys()) != {
        "python",
        "pwsh",
        "mindSource",
    }:
        _fail()
    for key in ("python", "pwsh", "mindSource"):
        if not isinstance(runtime[key], str):
            _fail()
    if runtime["mindSource"] != old_root:
        _fail()  # mindSource must equal the old_root string exactly

    # TOP-LEVEL sourceHashes: absolute pins -> lowercase64hex digests.
    source_hashes = profile.get("sourceHashes")
    if not isinstance(source_hashes, dict):
        _fail()

    pins = []            # per input pin, in original order
    package_entries = {} # canonical rel key -> (original key, digest)
    external_canon = set()
    for key, digest in source_hashes.items():
        pin_drive, pin_segments = _validate_source_pin(key)
        _validate_digest(digest)
        if (_under(pin_drive, pin_segments, old_drive, old_segments)
                and pin_segments[len(old_segments)].lower() == _PACKAGE_PREFIX):
            rel = _rel_under(pin_segments, old_segments)
            rel_key = _canonical_relkey(rel)
            if rel_key in package_entries:
                _fail()  # canonical alias duplicate among package pins
            package_entries[rel_key] = (key, digest)
            pins.append((key, True, rel_key, pin_drive, pin_segments))
        else:
            pin_canon = _canonical_relkey((pin_drive,) + pin_segments)
            if pin_canon in external_canon:
                _fail()  # duplicate external pin canonicalized across case/slash
            external_canon.add(pin_canon)
            pins.append((key, False, None, pin_drive, pin_segments))

    if set(package_entries) != matched:
        _fail()  # no silently omitted or extra package files
    for rel_key, (_, digest) in package_entries.items():
        if before_map[rel_key] != digest:
            _fail()  # current digest must equal the before entry

    # Reject any non-package pin equal to the new root or under it.
    new_root_pin = _canonical_relkey((new_drive,) + new_segments)
    for key, is_package, _, pin_drive, pin_segments in pins:
        if is_package:
            continue
        pin_canon = _canonical_relkey((pin_drive,) + pin_segments)
        if pin_canon == new_root_pin or _under(
            pin_drive, pin_segments, new_drive, new_segments
        ):
            _fail()

    new_hashes = {}
    for key, is_package, rel_key, _, _ in pins:
        digest = source_hashes[key]
        if is_package:
            new_path = PureWindowsPath(new_root)
            for segment in rel_key.split("\\"):
                new_path = new_path / segment
            new_hashes[str(new_path)] = after_map[rel_key]
        else:
            new_hashes[key] = digest  # exact original spelling and value

    result = copy.deepcopy(profile)
    result["runtime"]["mindSource"] = new_root
    result["sourceHashes"] = new_hashes
    return result
