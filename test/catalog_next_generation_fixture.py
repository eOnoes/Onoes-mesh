"""TEST-ONLY synthetic next-generation catalog fixture preparer.

Pure draft preparation for a synthetic old->new catalog generation transition:
verify manifests against actual bytes, build rebind-drafted profiles, build and
namespace the nine-role startup graph, write only fresh extras into the
private case root. It never activates, authorizes, installs or launches
anything; native validators and the caller remain the final authority.
"""
import copy
import hashlib
import json
import os
import re
from pathlib import Path

_CHANGED_JS = ("lib/mind-recall.mjs", "public/mind-workspace.mjs", "server.mjs")
_FAILED = "next-generation guard rejected the request"
_JS_SET = frozenset(_CHANGED_JS)


def _sha_file(path):
    with open(str(path), "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _snapshot(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def _fail():
    raise ValueError(_FAILED)


def _load_sibling(name):
    import importlib.util
    folder = Path(__file__).resolve().parent
    if name == "catalog_source_rebind_candidate":
        path = folder.parent / "integrations" / (name + ".py")
    elif name in ("catalog_startup_graph_fixture", "catalog_generation_fixture"):
        path = folder / (name + ".py")
    else:
        _fail()
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare_next_generation(ctx, source_manifest, mesh_manifest,
                            prefix="catalog-next"):
    # --- basic guards, BEFORE any native import: no action on guard failure --
    try:
        workspace = Path(ctx["inputs"]["workspace"])
        case_root = Path(ctx["case"].root)
        reader_environment = ctx["case"].reader.environment
        synthetic_only = ctx["inputs"]["syntheticOnly"]
        env_workspace = os.environ["MESH_CATALOG_TRANSITION_WORKSPACE"]
        inputs_snapshot = _snapshot(ctx["inputs"])
        graph_snapshot = _snapshot(ctx["graph"])
    except Exception:
        raise ValueError(_FAILED)
    if not isinstance(source_manifest, dict) or not isinstance(mesh_manifest, dict):
        raise ValueError(_FAILED)
    for key in ("baseSource", "candidateRoot", "sourceHashes"):
        if key not in source_manifest:
            _fail()
    for key in ("root", "changedSourceFiles", "beforeSourceHashes",
                "afterSourceHashes"):
        if key not in mesh_manifest:
            _fail()
    if not isinstance(prefix, str) or re.fullmatch(r"[a-z][a-z0-9-]{0,31}", prefix) is None:
        _fail()
    if not workspace.is_absolute() or workspace.resolve() != workspace:
        _fail()
    if workspace.parent.name != "mesh-native-memory-catalog201-r1":
        _fail()
    if env_workspace != str(workspace):
        _fail()  # env must resolve to the EXACT canonical workspace
    if Path(env_workspace).resolve() != workspace:
        _fail()
    if synthetic_only is not True:
        _fail()
    if reader_environment != "synthetic-process-handoff":
        _fail()
    if not case_root.is_absolute() or case_root.resolve() != case_root:
        _fail()
    if workspace == case_root or workspace in case_root.parents:
        _fail()  # private folder must sit OUTSIDE the canonical workspace

    # --- native imports, pinned by caller; old Mind source stays in play ----
    from onoes_mind.enrollment_store import qualify_private_storage
    import project_service_process_candidate as writer_service
    rebind = _load_sibling("catalog_source_rebind_candidate").rebind_runtime_source
    factory = _load_sibling("catalog_startup_graph_fixture")
    namespace = _load_sibling("catalog_generation_fixture")

    old = Path(source_manifest["baseSource"])
    new = Path(source_manifest["candidateRoot"])
    mesh_root = Path(mesh_manifest["root"])
    for p in (old, new, mesh_root):
        if not p.is_absolute() or p.resolve() != p:
            _fail()
        if not p.is_dir():
            _fail()
    if old == new:
        _fail()
    if case_root in old.parents or case_root in new.parents:
        _fail()  # private folder outside both source roots too
    changed = mesh_manifest["changedSourceFiles"]
    if not isinstance(changed, list) or len(changed) != 3 or frozenset(changed) != _JS_SET:
        _fail()
    before_map = mesh_manifest["beforeSourceHashes"]
    after_map = mesh_manifest["afterSourceHashes"]
    if not isinstance(before_map, dict) or not isinstance(after_map, dict):
        _fail()
    for rel in _CHANGED_JS:
        if rel not in before_map or rel not in after_map:
            _fail()
        if before_map[rel] == after_map[rel]:
            _fail()
    pins = source_manifest["sourceHashes"]
    if not isinstance(pins, dict) or len(pins) != 60:
        _fail()
    for pin, digest in pins.items():
        if Path(pin).resolve() != Path(pin) or not Path(pin).is_file() or not Path(pin).is_relative_to(new / "onoes_mind"):
            _fail()
        if _sha_file(pin) != digest:
            _fail()  # every new package pin must match actual bytes
    for rel in _CHANGED_JS:
        if _sha_file(workspace / rel) != before_map[rel]:
            _fail()  # workspace copy still holds the before bytes
        if _sha_file(mesh_root / rel) != after_map[rel]:
            _fail()  # mirror holds the after bytes; nothing installed here

    protected = ctx["protectedHashes"]
    if not isinstance(protected, dict) or not protected:
        _fail()
    protected_before = {}
    for path, digest in protected.items():
        if _sha_file(path) != digest:
            _fail()
        protected_before[path] = digest

    # --- original runtimes must still be the old base source ------------------
    try:
        reader_role = ctx["inputs"]["readerRole"]
        original_view = ctx["case"].fixture.base.value
        original_svc = ctx["case"].fixture.value
        old_writer_approval = ctx["inputs"]["writerApproval"]
        old_reader_approval = ctx["inputs"]["readerApproval"]
        original_capture = copy.deepcopy(ctx["inputs"]["sourceHashes"]["capture"])
    except Exception:
        _fail()
    if reader_role["runtime"]["mindSource"] != str(old):
        _fail()
    if original_view["runtime"]["mindSource"] != str(old):
        _fail()

    # --- EXACT rebind against actual old and new package bytes ---------------
    def package_pins(profile):
        rels = []
        for key in profile["sourceHashes"]:
            pin = Path(key)
            try:
                rel = pin.relative_to(old)
            except ValueError:
                continue
            if rel.parts and rel.parts[0] == "onoes_mind":
                rels.append((key, rel))
        return rels

    def rebind_profile(profile):
        rels = package_pins(profile)
        if len(rels) != 60:
            _fail()
        before, after = {}, {}
        for key, rel in rels:
            if _sha_file(key) != profile["sourceHashes"][key]:
                _fail()  # existing pin must match the actual old file
            before[rel.as_posix()] = _sha_file(key)
            new_pin = str(new / rel)
            if new_pin not in pins:
                _fail()
            if _sha_file(new_pin) != pins[new_pin]:
                _fail()  # actual new bytes must match the manifest pin
            after[rel.as_posix()] = pins[new_pin]
        return rebind(profile, old_root=str(old), new_root=str(new),
                      before=before, after=after)

    # --- three fresh extras in the private case root -------------------------
    root = case_root
    reader_role_path = root / (prefix + "-reader-role.json")
    # The original writer OPERATOR body is untouched here: mode, binding,
    # credentials, terminal, outcome, epoch, projects and owner are preserved
    # by the rebind helper, which changes only runtime.mindSource and pins.
    new_reader = rebind_profile(reader_role)
    if new_reader["runtime"]["mindSource"] != str(new):
        _fail()
    new_reader["readyPath"] = str(root / (prefix + "-reader-ready.json"))
    new_reader["stopPath"] = str(root / (prefix + "-reader-stop.json"))
    reader_sha = hashlib.sha256(factory.encode(new_reader)).hexdigest()

    view_path = root / (prefix + "-writer-view.json")
    new_view = rebind_profile(copy.deepcopy(original_view))
    view_sha = hashlib.sha256(factory.encode(new_view)).hexdigest()

    svc_path = root / (prefix + "-writer-service.json")
    new_svc = copy.deepcopy(original_svc)
    new_svc["schema"] = writer_service.REVIEWED_RELEASE_SCHEMA
    if not new_svc["schema"].endswith("/v3"):
        _fail()  # v3 permits same-grant SOURCE replacement
    new_svc["serviceRuntimeProfilePath"] = str(view_path)
    new_svc["serviceRuntimeProfileSha256"] = view_sha
    new_svc["attemptPath"] = str(root / (prefix + "-writer-service-attempt.json"))
    new_svc["readyPath"] = str(root / (prefix + "-writer-service-ready.json"))
    new_svc["stopPath"] = str(root / (prefix + "-writer-service-stop.json"))
    svc_sha = hashlib.sha256(factory.encode(new_svc)).hexdigest()

    reader_ref = {"path": str(reader_role_path), "sha256": reader_sha}
    svc_ref = {"path": str(svc_path), "sha256": svc_sha}

    # --- new inputs (deep copy; old ctx inputs stay untouched) ---------------
    new_inputs = copy.deepcopy(ctx["inputs"])
    new_inputs["readerRole"] = new_reader
    new_inputs["readerRoleRef"] = reader_ref
    new_inputs["writerServiceRef"] = svc_ref

    def future_js_pins(mapping):
        for key in list(mapping):
            try:
                rel = Path(key).relative_to(workspace).as_posix()
            except ValueError:
                continue
            if rel in _JS_SET:
                if mapping[key] != before_map[rel]:
                    _fail()
                mapping[key] = after_map[rel]

    connected = new_inputs["connected"]
    connected["readerProfile"] = reader_ref["path"]
    connected["readerProfileSha256"] = reader_ref["sha256"]
    connected["projectSync"]["serviceProfile"] = svc_ref["path"]
    connected["projectSync"]["serviceProfileSha256"] = svc_ref["sha256"]
    if package_pins({"sourceHashes": connected["sourceHashes"]}):
        _fail()  # connected sourceHash keys contain NO old package pins
    future_js_pins(connected["sourceHashes"])

    capture = new_inputs["sourceHashes"]
    capture["capture"] = rebind_profile(
        {"runtime": copy.deepcopy(reader_role["runtime"]),
         "sourceHashes": capture["capture"]})["sourceHashes"]
    future_js_pins(capture["capture"])
    # sourceHashes.recovery/startup/readerService remain EXACT original
    # (unchanged Python helpers) and are NOT package-rebind targets.

    writer_approval = copy.deepcopy(old_writer_approval)
    writer_approval["actions"] = ["run_service", "run_mesh_sync"]
    writer_approval["profiles"] = [svc_sha]
    new_inputs["writerApproval"] = writer_approval
    new_inputs["readerApproval"] = copy.deepcopy(old_reader_approval)

    raw_graph = factory.build_startup_graph(new_inputs)
    graph = namespace.rename_graph(raw_graph, prefix)

    # --- fresh-target checks, then write EXACTLY 3 extras + 9 graph docs -----
    write_targets = [reader_role_path, view_path, svc_path]
    write_targets.extend(Path(graph["refs"][role]["path"]) for role in namespace.ROLES)
    if len(set(write_targets)) != 12 or any(p.parent != root for p in write_targets):
        _fail()
    if set(write_targets) & {Path(p) for p in protected_before}:
        _fail()
    managed = graph["documents"]["reader-service"]
    fresh_targets = [Path(new_reader[name]) for name in ("readyPath", "stopPath")]
    fresh_targets += [Path(managed[name]) for name in ("attemptPath", "stopPath")]
    fresh_targets += [Path(new_svc[name]) for name in ("attemptPath", "readyPath", "stopPath")]
    if len(set(fresh_targets)) != 7 or set(fresh_targets) & set(write_targets):
        _fail()
    if any(p.parent != root or os.path.lexists(p) for p in fresh_targets):
        _fail()

    def write_exact(path, doc):
        path = Path(path)
        if path.parent != case_root:
            _fail()  # only inside the qualified private case root
        qualify_private_storage(str(path.parent))
        data = factory.encode(doc)
        expected = hashlib.sha256(data).hexdigest()
        if os.path.lexists(str(path)):
            with open(str(path), "rb") as handle:
                if handle.read() != data:
                    _fail()  # never overwrite different existing bytes
        else:
            with open(str(path), "xb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        qualify_private_storage(str(path), kind="file")
        if _sha_file(path) != expected:
            _fail()

    write_exact(reader_role_path, new_reader)
    write_exact(view_path, new_view)
    write_exact(svc_path, new_svc)
    for role in namespace.ROLES:
        write_exact(graph["refs"][role]["path"], graph["documents"][role])

    # --- final preservation asserts ------------------------------------------
    if _snapshot(ctx["inputs"]) != inputs_snapshot:
        _fail()  # old inputs must be deep-equal to the original snapshot
    if _snapshot(ctx["graph"]) != graph_snapshot:
        _fail()  # old graph must be untouched
    for path, digest in protected_before.items():
        if _sha_file(path) != digest:
            _fail()  # every protected original file digest unchanged
    if reader_role["runtime"]["mindSource"] != str(old):
        _fail()
    if original_view["runtime"]["mindSource"] != str(old):
        _fail()
    if ctx["inputs"]["sourceHashes"]["capture"] != original_capture:
        _fail()  # the OLD capture source map must remain unchanged
    if package_pins({"sourceHashes": new_inputs["sourceHashes"]["capture"]}):
        _fail()  # the NEW capture map must not retain old package pins
    for pin, digest in pins.items():
        if new_inputs["sourceHashes"]["capture"].get(pin) != digest:
            _fail()
    if package_pins({"sourceHashes": new_inputs["connected"]["sourceHashes"]}):
        _fail()  # new connected still carries no old package pins
    for pin, digest in pins.items():
        if _sha_file(pin) != digest:
            _fail()  # new package bytes unchanged through the whole function

    return {
        "status": "DRAFT_NEW_GENERATION",
        "graph": graph,
        "inputs": new_inputs,
        "readerRoleRef": reader_ref,
        "writerViewRef": {"path": str(view_path), "sha256": view_sha},
        "writerServiceRef": svc_ref,
        "managed_args": (graph["refs"]["reader-service"]["path"],
                         graph["refs"]["reader-service"]["sha256"],
                         graph["refs"]["reader-approval"]["path"]),
        "writer_args": (str(svc_path), svc_sha,
                        graph["refs"]["writer-approval"]["path"]),
        "newMindRoot": str(new),
    }
