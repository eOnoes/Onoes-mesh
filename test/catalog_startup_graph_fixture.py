"""Pure synthetic startup-graph fixture builder (TEST-ONLY).

Builds nine JSON profile documents and refs for a synthetic two-source-root
installation/rollback rehearsal. No filesystem operations, no native code,
no credentials. Native validators remain the final authority.
"""
import copy
import hashlib
import json
from pathlib import Path


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2)
            + "\n").encode("utf-8")


def build_startup_graph(inputs):
    if inputs.get("syntheticOnly") is not True:
        raise ValueError("build_startup_graph requires inputs['syntheticOnly'] to be True")

    docs = {}
    refs = {}

    def add(role, doc):
        docs[role] = doc
        name = {
            "connected": "connected-profile.json",
            "capture": "capture-profile.json",
            "capture-approval": "capture-approval.json",
            "reader-service": "managed-reader.json",
            "reader-approval": "reader-approval.json",
            "writer-approval": "writer-approval.json",
            "handoff": "handoff.json",
            "memory": "memory-recovery.json",
            "startup": "startup.json",
        }[role]
        p = Path(inputs["privateRoot"]) / name
        refs[role] = {"path": str(p), "sha256": hashlib.sha256(encode(doc)).hexdigest()}

    root = Path(inputs["privateRoot"])
    workspace = inputs["workspace"]
    reader_role = inputs["readerRole"]
    reader_role_ref = inputs["readerRoleRef"]
    writer_service_ref = inputs["writerServiceRef"]
    source_hashes = inputs["sourceHashes"]

    reader_service_sources = [
        (path, sha) for path, sha in source_hashes["readerService"].items()
        if Path(path).name == "reader_service_process_candidate.py"
    ]
    if len(reader_service_sources) != 1:
        raise ValueError("expected exactly one reader_service_process_candidate.py entry, "
                         "got %d" % len(reader_service_sources))
    rs_path, rs_sha = reader_service_sources[0]

    # 1 connected
    p = copy.deepcopy(inputs["connected"])
    if p.get("readerProfile") != reader_role_ref["path"] or \
            p.get("readerProfileSha256") != reader_role_ref["sha256"]:
        raise ValueError("connected reader profile binding does not match readerRoleRef")
    ps = p["projectSync"]
    if ps.get("serviceProfile") != writer_service_ref["path"] or \
            ps.get("serviceProfileSha256") != writer_service_ref["sha256"]:
        raise ValueError("connected projectSync service binding does not match writerServiceRef")
    ps["approvalPath"] = str(root / "writer-approval.json")
    add("connected", p)

    # 2 capture
    cp = {
        "schema": "onoes-mesh-native-capture-launch/v1",
        "workspace": workspace,
        "pythonExecutable": p["pythonExecutable"],
        "nodeExecutable": p["nodeExecutable"],
        "pythonSha256": p["pythonSha256"],
        "nodeSha256": p["nodeSha256"],
        "runtime": copy.deepcopy(reader_role["runtime"]),
        "ownerSid": reader_role["ownerSid"],
        "pwshSha256": inputs["pwshSha"],
        "sourceHashes": copy.deepcopy(source_hashes["capture"]),
        "settings": copy.deepcopy(p["settings"]),
        "attemptPath": str(root / "capture-attempt.json"),
        "stdoutPath": str(root / "capture-out.log"),
        "stderrPath": str(root / "capture-err.log"),
        "projectCapture": {
            "schema": "onoes-mesh-native-project-capture/v1",
            "source": copy.deepcopy(ps["source"]),
            "storeId": reader_role["binding"]["store_id"],
            "links": copy.deepcopy(ps["links"]),
        },
    }
    if "codexDesktopOptions" in p:
        cp["codexDesktopOptions"] = copy.deepcopy(p["codexDesktopOptions"])
    add("capture", cp)

    # 3 capture-approval
    add("capture-approval", {
        "schema": "onoes-mesh-offline-capture-approval/v1",
        "decision": "approve_exact_workroom_offline_capture",
        "ownerSid": cp["ownerSid"],
        "workspace": workspace,
        "profileSha256": refs["capture"]["sha256"],
    })

    # 4 reader-service
    add("reader-service", {
        "schema": "onoes-mind-reader-service/v1",
        "sourceHashes": copy.deepcopy(source_hashes["readerService"]),
        "readerProfilePath": reader_role_ref["path"],
        "readerProfileSha256": reader_role_ref["sha256"],
        "attemptPath": str(root / "managed-reader-attempt.json"),
        "stopPath": str(root / "managed-reader-stop"),
    })

    # 5 reader-approval
    ra = copy.deepcopy(inputs["readerApproval"])
    ra["profiles"] = list(ra.get("profiles", []))
    for sha in (reader_role_ref["sha256"], refs["reader-service"]["sha256"],
                refs["connected"]["sha256"]):
        if sha not in ra["profiles"]:
            ra["profiles"].append(sha)
    add("reader-approval", ra)

    # 6 writer-approval
    wa = copy.deepcopy(inputs["writerApproval"])
    wa["profiles"] = list(wa.get("profiles", []))
    for sha in (writer_service_ref["sha256"], refs["connected"]["sha256"]):
        if sha not in wa["profiles"]:
            wa["profiles"].append(sha)
    add("writer-approval", wa)

    # 7 handoff
    add("handoff", {
        "schema": "onoes-mesh-capture-handoff-approval/v1",
        "decision": "approve_exact_capture_to_connected_handoff",
        "workspace": workspace,
        "ownerSid": cp["ownerSid"],
        "pythonSha256": inputs["pythonSha"],
        "sourceHashes": copy.deepcopy(source_hashes["recovery"]),
        "capture": {
            "profilePath": refs["capture"]["path"],
            "profileSha256": refs["capture"]["sha256"],
            "approvalPath": refs["capture-approval"]["path"],
            "approvalSha256": refs["capture-approval"]["sha256"],
        },
        "connected": {
            "profilePath": refs["connected"]["path"],
            "profileSha256": refs["connected"]["sha256"],
            "approvalPath": refs["reader-approval"]["path"],
            "approvalSha256": refs["reader-approval"]["sha256"],
            "projectApprovalPath": refs["writer-approval"]["path"],
            "projectApprovalSha256": refs["writer-approval"]["sha256"],
        },
    })

    # 8 memory
    memory_sources = dict(source_hashes["recovery"])
    memory_sources[rs_path] = rs_sha
    add("memory", {
        "schema": "onoes-mesh-native-recovery-approval/v1",
        "decision": "approve_exact_same_grant_memory_recovery",
        "ownerSid": cp["ownerSid"],
        "workspace": workspace,
        "profilePath": refs["connected"]["path"],
        "profileSha256": refs["connected"]["sha256"],
        "pythonSha256": inputs["pythonSha"],
        "readerServiceProfile": refs["reader-service"]["path"],
        "readerServiceSha256": refs["reader-service"]["sha256"],
        "sourceHashes": memory_sources,
    })

    # 9 startup
    add("startup", {
        "schema": "onoes-mesh-capture-first-approval/v1",
        "decision": "approve_exact_capture_first_recovery",
        "workspace": workspace,
        "ownerSid": cp["ownerSid"],
        "pythonSha256": inputs["pythonSha"],
        "sourceHashes": copy.deepcopy(source_hashes["startup"]),
        "handoffApprovalPath": refs["handoff"]["path"],
        "handoffApprovalSha256": refs["handoff"]["sha256"],
        "memoryApprovalPath": refs["memory"]["path"],
        "memoryApprovalSha256": refs["memory"]["sha256"],
    })

    return {"documents": docs, "refs": refs}
