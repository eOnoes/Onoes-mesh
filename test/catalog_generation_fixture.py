"""Pure synthetic generation-rename fixture (TEST-ONLY).

Namespaces the already-prepared nine synthetic startup-graph documents and
refs under a generation prefix so new-generation fixture files never
overwrite old-generation ones. No filesystem access, no native code, no
credentials. Native validators remain the final authority.

rename_graph does NOT choose or rebind package source, issue grants, modify
scopes, launch actors or write files.
"""
import copy
import hashlib
import json
import re
from pathlib import Path

ROLES = (
    "connected",
    "capture",
    "capture-approval",
    "reader-service",
    "reader-approval",
    "writer-approval",
    "handoff",
    "memory",
    "startup",
)

# Deterministic dependency order: every role appears after the roles whose
# refs it embeds, so hash rewriting is unambiguous.
DEPENDENCY_ORDER = (
    "connected",
    "capture",
    "capture-approval",
    "reader-service",
    "reader-approval",
    "writer-approval",
    "handoff",
    "memory",
    "startup",
)

# Exact actor-path STRING values in the ORIGINAL documents that get the same
# prefix namespace as the nine profile refs.
ACTOR_PATH_FIELDS = {
    "capture": ("attemptPath", "stdoutPath", "stderrPath"),
    "connected": ("attemptPath", "stdoutPath", "stderrPath"),
    "reader-service": ("attemptPath", "stopPath"),
}

_PREFIX_RE = re.compile(r"\A[a-z][a-z0-9-]{0,31}\Z")
_SHA_RE = re.compile(r"\A[0-9a-f]{64}\Z")


def encode(value):
    """Exact encoding used by the context factory's encode helper."""
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2)
            + "\n").encode("utf-8")


def _sha256_of(doc):
    return hashlib.sha256(encode(doc)).hexdigest()


def _check_prefix(prefix):
    if not isinstance(prefix, str) or _PREFIX_RE.match(prefix) is None:
        raise ValueError("prefix must match [a-z][a-z0-9-]{0,31}")


def _validate_graph(graph):
    if not isinstance(graph, dict):
        raise ValueError("graph must be a dict with 'documents' and 'refs'")
    if set(graph) != {"documents", "refs"}:
        raise ValueError("graph must have exactly 'documents' and 'refs'")
    docs = graph["documents"]
    refs = graph["refs"]
    if not isinstance(docs, dict) or not isinstance(refs, dict):
        raise ValueError("graph 'documents' and 'refs' must be dicts")
    if set(docs) != set(ROLES):
        raise ValueError("documents must contain exactly the nine roles")
    if set(refs) != set(ROLES):
        raise ValueError("refs must contain exactly the nine roles")
    for role in ROLES:
        doc = docs[role]
        if not isinstance(doc, dict):
            raise ValueError("document for role %s must be a dict" % role)
        ref = refs[role]
        if not isinstance(ref, dict) or set(ref) != {"path", "sha256"}:
            raise ValueError("ref for role %s must have exactly path and sha256"
                             % role)
        if not isinstance(ref["path"], str) or not ref["path"]:
            raise ValueError("ref path for role %s must be a non-empty string"
                             % role)
        if not isinstance(ref["sha256"], str) or not _SHA_RE.match(ref["sha256"]):
            raise ValueError("ref sha256 for role %s must be 64 lowercase hex"
                             % role)
        if _sha256_of(doc) != ref["sha256"]:
            raise ValueError("ref sha256 for role %s does not match the "
                             "encoded document" % role)


def _norm(p):
    return Path(str(p).replace("\\", "/"))


def _sibling(parent, name):
    """Lexical join under parent without touching the filesystem."""
    s = str(parent).replace("\\", "/").rstrip("/")
    return Path(s + "/" + name)


def _replacement_maps(prefix, docs, refs):
    # Validate Windows path identities, but replace exact original strings.
    original_profiles = [Path(refs[role]["path"]) for role in ROLES]
    if not all(p.is_absolute() for p in original_profiles):
        raise ValueError("profile paths must be absolute")
    if len(set(original_profiles)) != len(ROLES):
        raise ValueError("duplicate original profile path")
    parents = {p.parent for p in original_profiles}
    if len(parents) != 1:
        raise ValueError("all profile paths must share one parent")
    parent = parents.pop()
    path_map = {}
    originals = set(original_profiles)
    new_paths = set()
    for role in ROLES:
        raw_path = refs[role]["path"]
        old = Path(raw_path)
        new = parent / (prefix + "-" + old.name)
        path_map[raw_path] = str(new)
        new_paths.add(new)
    for role, fields in ACTOR_PATH_FIELDS.items():
        for field in fields:
            raw_path = docs[role].get(field)
            if not isinstance(raw_path, str) or not raw_path:
                raise ValueError("missing actor path")
            old = Path(raw_path)
            if not old.is_absolute() or old.parent != parent:
                raise ValueError("actor path must be absolute in profile parent")
            if old in originals:
                raise ValueError("duplicate actor or profile path")
            originals.add(old)
            new = parent / (prefix + "-" + old.name)
            path_map[raw_path] = str(new)
            new_paths.add(new)
    if len(new_paths) != 17 or len(originals) != 17:
        raise ValueError("all seventeen paths must be distinct")
    if new_paths & originals:
        raise ValueError("new paths must not overlap any old paths")
    return path_map, parent


def _replace(value, path_map, hash_map):
    if isinstance(value, dict):
        return {k: _replace(v, path_map, hash_map) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace(v, path_map, hash_map) for v in value]
    if isinstance(value, str):
        if value in path_map:
            return path_map[value]
        if value in hash_map:
            return hash_map[value]
        return value
    return copy.deepcopy(value)


def rename_graph(graph, prefix):
    """Namespace a prepared nine-role graph under ``prefix``.

    Returns a SAME-shape {"documents", "refs"} result with fresh path names
    (same parent, prefix-prefixed file names) and recomputed dependent SHAs.
    The input graph is never mutated or aliased into the output.
    """
    _check_prefix(prefix)
    _validate_graph(graph)

    docs = graph["documents"]
    refs = graph["refs"]

    seen = {}
    for role in ROLES:
        sha = refs[role]["sha256"]
        if sha in seen:
            raise ValueError("duplicate original sha256 for roles %s and %s"
                             % (seen[sha], role))
        seen[sha] = role

    path_map, _parent = _replacement_maps(prefix, docs, refs)

    hash_map = {}
    new_docs = {}
    new_refs = {}
    for role in DEPENDENCY_ORDER:
        new_doc = _replace(docs[role], path_map, hash_map)
        new_docs[role] = new_doc
        old_ref = refs[role]
        new_sha = _sha256_of(new_doc)
        new_refs[role] = {"path": path_map[old_ref["path"]],
                          "sha256": new_sha}
        hash_map[old_ref["sha256"]] = new_sha

    return {"documents": new_docs, "refs": new_refs}
