"""Old-generation synthetic copied-workspace transition fixture (TEST-ONLY).

Prepares the OLD generation of a supervised synthetic COPIED workspace by
reusing the existing baseline test and its existing native assertions
unchanged, then publishes the baseline-owned gateway and materialises the
synthetic startup graph for the transition rehearsal.

Rules honoured here:
- Opt-in only: MESH_CATALOG_TRANSITION_WORKSPACE must name a resolved
  workspace whose parent folder is the pinned catalog201-r1 pilot folder.
- Native candidate modules are imported INSIDE prepare_old_generation,
  after the opt-in check. This module has no import-time side effects.
- No live/app/task/permissions/engine/model change, no source install, no
  actor retirement, no retries, no module-cache tricks, no chmod/delete/ACL
  changes, no issuance. Native validators remain the final authority.
- Original authority documents (the originals on disk) are never rewritten
  to make native validators accept; only the synthetic copied workspace is
  written. No token or private document content is printed.
"""
import contextlib
import hashlib
import json
import os
import socket
import sqlite3
import sys
import unittest.mock
from pathlib import Path

__all__ = ["prepare_old_generation", "outbox_rows"]


def _read_json(path):
    with open(str(path), "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def _reader_service_source_map():
    """The exact native two-file map for the reader service candidate."""
    module_path = Path(reader_service.__file__).resolve()
    here = Path(reader_service.HERE)
    companion = here / "recall_process_candidate.py"
    out = {}
    for path in (module_path, companion):
        out[str(path)] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return out


def _state_values(state):
    """Read (pid, creationTicks, ready, processLive) from a native service
    state using the documented actual field names."""
    if isinstance(state, dict):
        return (state["pid"], state["creationTicks"], state["ready"],
                state["processLive"])
    return (getattr(state, "pid"), getattr(state, "creationTicks"),
            getattr(state, "ready"), getattr(state, "processLive"))


def prepare_old_generation():
    """Build the OLD generation in the supervised synthetic copied workspace.

    Returns the dict documented in the task: case, graph, inputs,
    managed_args, writer_args, gateway, protectedHashes, events and
    sourceDatabase. The caller retains every child handle and performs the
    next phase separately; case.doCleanups() remains registered for the
    failure path only.
    """
    global launch, roles, reader_service, writer_service, fixtures
    global recovery, startup, MeshLauncherWindow, factory, qualify_private_storage

    opt_in = os.environ.get("MESH_CATALOG_TRANSITION_WORKSPACE")
    if not isinstance(opt_in, str) or not opt_in:
        raise AssertionError(
            "MESH_CATALOG_TRANSITION_WORKSPACE must be set to the synthetic "
            "copied workspace; this fixture is opt-in only")
    workspace = Path(opt_in).resolve()
    if str(workspace) != str(Path(opt_in)):
        raise AssertionError("MESH_CATALOG_TRANSITION_WORKSPACE must already be resolved")
    if workspace.resolve() != workspace:
        raise AssertionError("workspace must be its own resolution")
    if workspace.parent.name != "mesh-native-memory-catalog201-r1":
        raise AssertionError("workspace.parent.name must be mesh-native-memory-catalog201-r1")

    # Opt-in and path checks precede every native import.
    import mesh_launch_candidate as launch
    import recall_process_candidate as roles
    import reader_service_process_candidate as reader_service
    import project_service_process_candidate as writer_service
    import test_project_mesh_input_candidate as fixtures
    import mesh_recovery_candidate as recovery
    import mesh_startup_candidate as startup
    from mesh_launcher_window import MeshLauncherWindow
    import catalog_startup_graph_fixture as factory
    from onoes_mind.enrollment_store import qualify_private_storage

    if str(workspace) != str(launch.ROOT):
        raise AssertionError("MESH_CATALOG_TRANSITION_WORKSPACE must equal launch.ROOT")
    receipt = workspace.parent / "workroom-ab-preview-process.json"
    if receipt.exists():
        raise AssertionError("receipt %s must be absent (supervised synthetic "
                             "copied workspace, never live)" % receipt)

    (workspace / "data").mkdir(exist_ok=True)

    case = fixtures.ProjectMeshLauncherTests()
    case.setUp()
    try:
        result = _build(case, workspace)
    except BaseException:
        case.doCleanups()
        raise
    return result


def _build(case, workspace):
    root = Path(case.root)
    reader_data = case.reader.reader_data

    def write_exact(path, doc):
        path = Path(path)
        if path.parent != root:
            raise AssertionError("write_exact only accepts direct children of case.root")
        qualify_private_storage(path.parent)
        data = factory.encode(doc)
        if path.exists():
            if path.read_bytes() != data:
                raise AssertionError("refusing to overwrite existing bytes at %s" % path)
        else:
            with open(str(path), "xb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        qualify_private_storage(path, kind='file')
        if roles.digest(path) != hashlib.sha256(data).hexdigest():
            raise AssertionError("native digest mismatch for %s" % path)
        return data

    # Keep the existing baseline fixture write contract: the attempt path is
    # set BEFORE the baseline so existing writes retain it.
    case.fixture.value["attemptPath"] = str(root / "fixture-service-attempt.json")

    original_launch = launch.launch_mesh
    managed_args = None
    gateway_port = None
    new_sha = None

    def managed_reader(profile, sha, approval):
        nonlocal managed_args
        if str(profile) != str(case.reader.reader) or sha != case.reader.reader_sha \
                or str(approval) != str(case.reader.approval):
            raise AssertionError("managed_reader saw unexpected arguments")
        mpath = root / "managed-reader.json"
        if reader_service.SCHEMA != "onoes-mind-reader-service/v1":
            raise AssertionError("unexpected native reader-service schema")
        body = {
            "schema": reader_service.SCHEMA,
            "sourceHashes": _reader_service_source_map(),
            "readerProfilePath": str(profile),
            "readerProfileSha256": sha,
            "attemptPath": str(root / "managed-reader-attempt.json"),
            "stopPath": str(root / "managed-reader-stop"),
        }
        write_exact(mpath, body)
        msha = roles.digest(mpath)
        decision = _read_json(case.reader.approval)
        profiles = decision.setdefault("profiles", [])
        if msha not in profiles:
            profiles.append(msha)
        with open(str(case.reader.approval), "wb") as handle:
            handle.write(factory.encode(decision))
            handle.flush()
            os.fsync(handle.fileno())
        qualify_private_storage(case.reader.approval, kind='file')
        managed_args = (str(mpath), msha, str(approval))
        try:
            child, stamp = reader_service.launch_service(str(mpath), msha, str(approval))
        except reader_service.LaunchUnknown as exc:
            case.reader.children.append(exc.child)
            raise
        return child, stamp

    def fixed_gateway(profile, sha, approval):
        nonlocal gateway_port, new_sha
        if Path(profile) != root / "mesh-launch.json":
            raise AssertionError("fixed_gateway must operate on the supplied profile")
        p = _read_json(profile)
        reservation = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        finally:
            reservation.close()
        p["settings"]["MESH_PREVIEW_PORT"] = str(port)
        p["projectSync"]["approvalPath"] = str(root / "writer-approval.json")
        with open(str(profile), "wb") as handle:
            handle.write(factory.encode(p))
            handle.flush()
            os.fsync(handle.fileno())
        qualify_private_storage(profile, kind='file')
        new_sha = roles.digest(profile)
        for approval_path in (case.reader.approval, case.fixture.base.approval):
            decision = _read_json(approval_path)
            profiles = decision.setdefault("profiles", [])
            if new_sha not in profiles:
                profiles.append(new_sha)
            with open(str(approval_path), "wb") as handle:
                handle.write(factory.encode(decision))
                handle.flush()
                os.fsync(handle.fileno())
            qualify_private_storage(approval_path, kind='file')
        write_exact(root / "writer-approval.json", _read_json(case.fixture.base.approval))
        return original_launch(profile, new_sha, approval)

    with unittest.mock.patch.object(roles, "launch_reader", managed_reader), \
            unittest.mock.patch.object(launch, "launch_mesh", fixed_gateway):
        case.test_exact_profiles_preflight_then_owned_gateway_delivers_only_approved_fields()

    # --- after the single baseline call ------------------------------------
    p = _read_json(root / "mesh-launch.json")
    reader_role = _read_json(case.reader.reader)

    pwsh = Path(reader_role["runtime"]["pwsh"])
    capture_paths = list(launch.capture_source_paths(reader_role["runtime"]))
    integrations = workspace / "integrations"
    inputs = {
        "syntheticOnly": True,
        "workspace": str(workspace),
        "privateRoot": str(root),
        "connected": p,
        "readerRole": reader_role,
        "readerRoleRef": {"path": str(case.reader.reader),
                          "sha256": case.reader.reader_sha},
        "writerServiceRef": {"path": str(case.fixture.profile),
                             "sha256": case.fixture.sha},
        "readerApproval": _read_json(case.reader.approval),
        "writerApproval": _read_json(case.fixture.base.approval),
        "pythonSha": roles.digest(sys.executable),
        "pwshSha": roles.digest(pwsh),
        "sourceHashes": {
            "capture": {str(Path(path)): roles.digest(path) for path in capture_paths},
            "recovery": {str(integrations / name): roles.digest(integrations / name)
                         for name in recovery.FILES},
            "startup": {str(integrations / name): roles.digest(integrations / name)
                        for name in startup.SOURCES},
            "readerService": _reader_service_source_map(),
        },
    }
    graph = factory.build_startup_graph(inputs)
    docs = graph["documents"]
    refs = graph["refs"]

    if refs["reader-service"]["sha256"] != managed_args[1]:
        raise AssertionError("graph reader-service sha does not match the managed reader sha")

    for role_name, ref in refs.items():
        write_exact(ref["path"], docs[role_name])
        if roles.digest(ref["path"]) != ref["sha256"]:
            raise AssertionError("graph ref digest mismatch for %s" % role_name)

    connected_document = _read_json(refs["connected"]["path"])
    if connected_document != p:
        raise AssertionError("graph connected document does not equal the baseline profile")

    # --- native qualification through the actual (unpatched) methods -------
    approved, handoff, memory, recovery_state = startup.checked_startup(
        refs["startup"]["path"], refs["startup"]["sha256"])
    selected = startup.profiles(handoff)

    launch.checked_launch(refs["capture"]["path"], refs["capture"]["sha256"],
                          refs["capture-approval"]["path"])
    launch.checked_launch(refs["connected"]["path"], refs["connected"]["sha256"],
                          refs["reader-approval"]["path"])

    reader_service.checked_profile(refs["reader-service"]["path"],
                                   refs["reader-service"]["sha256"],
                                   refs["reader-approval"]["path"])
    writer_service.checked_profile(case.fixture.profile, case.fixture.sha,
                                   refs["writer-approval"]["path"])

    reader_state = reader_service.service_state(refs["reader-service"]["path"],
                                                refs["reader-service"]["sha256"],
                                                refs["reader-approval"]["path"])
    writer_state = writer_service.service_state(case.fixture.profile,
                                                case.fixture.sha,
                                                refs["writer-approval"]["path"])

    rpid, rcreation, rready, rlive = _state_values(reader_state)
    wpid, wcreation, wready, wlive = _state_values(writer_state)
    if not (rready and rlive and wready and wlive):
        raise AssertionError("native service_state must report ready and processLive")

    # --- outbox: read-only wait on the existing baseline database ----------
    database = Path(case.data) / "tasks.sqlite"

    def saved_rows():
        rows = outbox_rows(database)
        if len(rows) >= 2 and all(row[2] == "saved" for row in rows):
            return rows
        return None

    case.wait_for(saved_rows, case.mesh, 100)
    events = outbox_rows(database)
    if len(events) != 2 or any(row[2] != "saved" for row in events):
        raise AssertionError("expected two saved outbox rows after the baseline")

    # --- protected originals: digests only, contents never printed ---------
    original_writer_value = case.fixture.base.value
    protected_sources = {
        "readerCredential": reader_data["credentialPath"],
        "readerOutcome": reader_data["outcomePath"],
        "readerTerminal": reader_data["terminalPath"],
        "writerCredential": original_writer_value["credentialPath"],
        "writerOutcome": original_writer_value["outcomePath"],
        "writerTerminal": original_writer_value["terminalPath"],
        "writerKeyEnrollment": original_writer_value["keyEnrollmentPath"],
        "readerOperator": case.reader.operator,
        "writerOperator": case.fixture.base.profile,
        "readerApprovalOriginal": case.reader.approval,
        "writerApprovalOriginal": case.fixture.base.approval,
    }
    protectedHashes = {}
    for name, path in protected_sources.items():
        path = Path(path)
        if not path.is_file():
            raise AssertionError("protected original missing: %s" % name)
        protectedHashes[str(path)] = roles.digest(path)

    # --- publish the EXISTING baseline-owned gateway -----------------------
    restart_script = workspace / "integrations" / "restart-workroom-preview.ps1"
    with MeshLauncherWindow(workspace,
                            roles.digest(restart_script)) as window:
        window.publish_native_owner(case.mesh,
                                    roles.creation_ticks(case.mesh._handle),
                                    refs['connected']['path'],
                                    refs['connected']['sha256'],
                                    previous_sha256=None)

        owner = startup.owner_record(window, handoff, selected, roles)
        if owner['mode'] != 'connected':
            raise AssertionError("owner_record mode must be connected")
        if owner['live'] is not True:
            raise AssertionError("owner_record must report live")
        if owner['record']['pid'] != case.mesh.pid:
            raise AssertionError("owner_record pid must equal the baseline gateway pid")

    gateway = {
        "pid": int(case.mesh.pid),
        "creationTicks": int(roles.creation_ticks(case.mesh._handle)),
        "port": int(p["settings"]["MESH_PREVIEW_PORT"]),
        "writer": {"pid": wpid, "creationTicks": wcreation},
        "reader": {"pid": rpid, "creationTicks": rcreation},
    }

    return {
        "case": case,
        "graph": graph,
        "inputs": inputs,
        "managed_args": (refs["reader-service"]["path"],
                         refs["reader-service"]["sha256"],
                         refs["reader-approval"]["path"]),
        "writer_args": (case.fixture.profile, case.fixture.sha,
                        refs["writer-approval"]["path"]),
        "gateway": gateway,
        "protectedHashes": protectedHashes,
        "events": events,
        "sourceDatabase": str(database),
    }


def outbox_rows(database):
    """Read-only snapshot of the project outbox; never writes."""
    uri = Path(database).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        with contextlib.closing(connection) as handle:
            handle.execute("PRAGMA query_only=ON;")
            with contextlib.closing(handle.cursor()) as cursor:
                rows = list(cursor.execute(
                    "SELECT eventId,payloadHash,state,receipt "
                    "FROM mind_project_outbox ORDER BY sequence"))
    finally:
        connection.close()
    return [tuple(row) for row in rows]
