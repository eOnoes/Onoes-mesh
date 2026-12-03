"""Tests for the synthetic startup-graph fixture builder (TEST-ONLY)."""
import copy
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "catalog_startup_graph_fixture",
    Path(__file__).with_name("catalog_startup_graph_fixture.py"),
)
fixture = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fixture)


def h(seed):
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def make_inputs():
    root = "C:/synthetic/private-root"
    workspace = "C:/synthetic/workspace"
    reader_role_ref = {"path": root + "/reader-role.json", "sha256": h("reader-role")}
    writer_service_ref = {"path": root + "/writer-service.json", "sha256": h("writer-service")}
    capture_sources = {
        "C:/synthetic/src/capture_main.py": h("capture_main"),
        "C:/synthetic/src/capture_util.py": h("capture_util"),
    }
    recovery_sources = {
        "C:/synthetic/src/recovery_main.py": h("recovery_main"),
        "C:/synthetic/src/recovery_util.py": h("recovery_util"),
    }
    startup_sources = {"C:/synthetic/src/startup_main.py": h("startup_main")}
    reader_service_sources = {
        "C:/synthetic/src/reader_service_process_candidate.py": h("rspc"),
        "C:/synthetic/src/recall_process_candidate.py": h("recall"),
    }
    connected = {
        "schema": "onoes-mesh-connected-profile/v1",
        "readerProfile": reader_role_ref["path"],
        "readerProfileSha256": reader_role_ref["sha256"],
        "pythonExecutable": "C:/synthetic/py/python.exe",
        "nodeExecutable": "C:/synthetic/node/node.exe",
        "pythonSha256": h("python-exe"),
        "nodeSha256": h("node-exe"),
        "settings": {"offline": True, "retentionDays": 30},
        "projectSync": {
            "serviceProfile": writer_service_ref["path"],
            "serviceProfileSha256": writer_service_ref["sha256"],
            "approvalPath": root + "/stale-writer-approval.json",
            "source": {"root": "C:/synthetic/project", "kind": "workroom"},
            "links": [{"rel": "notes", "path": "C:/synthetic/project/notes"}],
        },
        "codexDesktopOptions": {"profile": "synthetic-desktop", "disabled": False},
    }
    return {
        "syntheticOnly": True,
        "workspace": workspace,
        "privateRoot": root,
        "pythonSha": h("python-runtime"),
        "pwshSha": h("pwsh-runtime"),
        "connected": connected,
        "readerRole": {
            "runtime": {
                "python": "C:/synthetic/py/python.exe",
                "pwsh": "C:/synthetic/pwsh/pwsh.exe",
                "mindSource": {"root": "C:/synthetic/mind", "channel": "synthetic-stable"},
            },
            "ownerSid": "S-1-5-21-SYNTHETIC-1001",
            "binding": {"store_id": "store-synthetic-01"},
        },
        "readerRoleRef": reader_role_ref,
        "writerServiceRef": writer_service_ref,
        "readerApproval": {
            "schema": "onoes-mesh-reader-approval/v1",
            "authority": {"issuer": "synthetic-issuer", "serial": "RA-0001"},
            "identity": {"thumbprint": h("reader-identity")},
            "actions": ["read_store"],
            "profiles": [h("legacy-reader-profile")],
        },
        "writerApproval": {
            "schema": "onoes-mesh-writer-approval/v1",
            "authority": {"issuer": "synthetic-issuer", "serial": "WA-0001"},
            "identity": {"thumbprint": h("writer-identity")},
            "actions": ["write_project"],
            "profiles": [h("legacy-writer-profile")],
        },
        "sourceHashes": {
            "capture": capture_sources,
            "recovery": recovery_sources,
            "startup": startup_sources,
            "readerService": reader_service_sources,
        },
    }


class StartupGraphFixtureTest(unittest.TestCase):
    def setUp(self):
        self.inputs = make_inputs()
        self.result = fixture.build_startup_graph(self.inputs)
        self.docs = self.result["documents"]
        self.refs = self.result["refs"]

    def test_all_nine_roles_and_exact_hashes(self):
        expected_roles = {
            "connected": "connected-profile.json",
            "capture": "capture-profile.json",
            "capture-approval": "capture-approval.json",
            "reader-service": "managed-reader.json",
            "reader-approval": "reader-approval.json",
            "writer-approval": "writer-approval.json",
            "handoff": "handoff.json",
            "memory": "memory-recovery.json",
            "startup": "startup.json",
        }
        self.assertEqual(set(self.docs), set(expected_roles))
        self.assertEqual(set(self.refs), set(expected_roles))
        for role, name in expected_roles.items():
            expected_path = str(Path(self.inputs["privateRoot"]) / name)
            self.assertEqual(self.refs[role]["path"], expected_path)
            expected_sha = hashlib.sha256(fixture.encode(self.docs[role])).hexdigest()
            self.assertEqual(self.refs[role]["sha256"], expected_sha)
            self.assertEqual(Path(self.refs[role]["path"]).parent,
                             Path(self.inputs["privateRoot"]))

    def test_dependency_sha_chains(self):
        self.assertEqual(self.docs["capture-approval"]["profileSha256"],
                         self.refs["capture"]["sha256"])
        self.assertEqual(self.docs["handoff"]["capture"]["profileSha256"],
                         self.refs["capture"]["sha256"])
        self.assertEqual(self.docs["handoff"]["capture"]["approvalSha256"],
                         self.refs["capture-approval"]["sha256"])
        self.assertEqual(self.docs["handoff"]["connected"]["profileSha256"],
                         self.refs["connected"]["sha256"])
        self.assertEqual(self.docs["handoff"]["connected"]["approvalSha256"],
                         self.refs["reader-approval"]["sha256"])
        self.assertEqual(self.docs["handoff"]["connected"]["projectApprovalSha256"],
                         self.refs["writer-approval"]["sha256"])
        self.assertEqual(self.docs["memory"]["profileSha256"],
                         self.refs["connected"]["sha256"])
        self.assertEqual(self.docs["memory"]["readerServiceSha256"],
                         self.refs["reader-service"]["sha256"])
        self.assertEqual(self.docs["startup"]["handoffApprovalSha256"],
                         self.refs["handoff"]["sha256"])
        self.assertEqual(self.docs["startup"]["memoryApprovalSha256"],
                         self.refs["memory"]["sha256"])

    def test_authority_fields_preserved_and_no_duplicate_appends(self):
        ra = self.docs["reader-approval"]
        wa = self.docs["writer-approval"]
        orig_ra, orig_wa = self.inputs["readerApproval"], self.inputs["writerApproval"]
        for key in orig_ra:
            if key != "profiles":
                self.assertEqual(ra[key], orig_ra[key])
        for key in orig_wa:
            if key != "profiles":
                self.assertEqual(wa[key], orig_wa[key])
        self.assertEqual(ra["profiles"][:1], orig_ra["profiles"])
        self.assertEqual(ra["profiles"][1:], [
            self.inputs["readerRoleRef"]["sha256"],
            self.refs["reader-service"]["sha256"],
            self.refs["connected"]["sha256"],
        ])
        self.assertEqual(wa["profiles"][:1], orig_wa["profiles"])
        self.assertEqual(wa["profiles"][1:], [
            self.inputs["writerServiceRef"]["sha256"],
            self.refs["connected"]["sha256"],
        ])
        self.assertEqual(len(set(ra["profiles"])), len(ra["profiles"]))
        self.assertEqual(len(set(wa["profiles"])), len(wa["profiles"]))
        rerun = fixture.build_startup_graph(make_inputs())
        self.assertEqual(rerun["refs"], self.refs)

    def test_inputs_never_mutated(self):
        snapshot = copy.deepcopy(self.inputs)
        self.docs["connected"]["projectSync"]["source"]["root"] = "C:/tampered"
        self.docs["capture"]["settings"]["retentionDays"] = 999
        self.docs["capture"]["projectCapture"]["links"].append({"rel": "evil"})
        self.docs["reader-approval"]["profiles"].append("injected")
        self.docs["memory"]["sourceHashes"]["extra"] = "deadbeef"
        self.docs["capture"]["runtime"]["mindSource"]["root"] = "C:/tampered-mind"
        self.docs["capture"]["runtime"]["python"] = "C:/tampered/python.exe"
        self.assertEqual(self.inputs, snapshot)

    def test_connected_changes_only_writer_approval_path(self):
        orig = json.loads(json.dumps(self.inputs["connected"]))
        out = self.docs["connected"]
        self.assertEqual(out["projectSync"]["approvalPath"],
                         str(Path(self.inputs["privateRoot"]) / "writer-approval.json"))
        merged = copy.deepcopy(out)
        merged["projectSync"]["approvalPath"] = orig["projectSync"]["approvalPath"]
        self.assertEqual(merged, orig)

    def test_capture_copies_runtime_settings_links_and_optional_desktop_options(self):
        cp, p = self.docs["capture"], self.inputs["connected"]
        self.assertEqual(cp["schema"], "onoes-mesh-native-capture-launch/v1")
        self.assertEqual(cp["pythonExecutable"], p["pythonExecutable"])
        self.assertEqual(cp["nodeExecutable"], p["nodeExecutable"])
        self.assertEqual(cp["pythonSha256"], p["pythonSha256"])
        self.assertEqual(cp["nodeSha256"], p["nodeSha256"])
        self.assertEqual(cp["runtime"], self.inputs["readerRole"]["runtime"])
        self.assertEqual(cp["ownerSid"], self.inputs["readerRole"]["ownerSid"])
        self.assertEqual(cp["pwshSha256"], self.inputs["pwshSha"])
        self.assertEqual(cp["sourceHashes"], self.inputs["sourceHashes"]["capture"])
        self.assertEqual(cp["settings"], p["settings"])
        self.assertEqual(cp["projectCapture"]["schema"],
                         "onoes-mesh-native-project-capture/v1")
        self.assertEqual(cp["projectCapture"]["source"], p["projectSync"]["source"])
        self.assertEqual(cp["projectCapture"]["storeId"],
                         self.inputs["readerRole"]["binding"]["store_id"])
        self.assertEqual(cp["projectCapture"]["links"], p["projectSync"]["links"])
        self.assertEqual(cp["codexDesktopOptions"], p["codexDesktopOptions"])
        without = make_inputs()
        del without["connected"]["codexDesktopOptions"]
        out2 = fixture.build_startup_graph(without)["documents"]
        self.assertNotIn("codexDesktopOptions", out2["capture"])

    def test_memory_source_map_exact(self):
        mem = self.docs["memory"]
        self.assertEqual(mem["schema"], "onoes-mesh-native-recovery-approval/v1")
        self.assertEqual(mem["decision"], "approve_exact_same_grant_memory_recovery")
        expected = dict(self.inputs["sourceHashes"]["recovery"])
        rs_path = "C:/synthetic/src/reader_service_process_candidate.py"
        expected[rs_path] = self.inputs["sourceHashes"]["readerService"][rs_path]
        self.assertEqual(mem["sourceHashes"], expected)
        for path in mem["sourceHashes"]:
            self.assertNotEqual(Path(path).name, "recall_process_candidate.py")

    def test_managed_reader_schema_and_rejections(self):
        rs = self.docs["reader-service"]
        self.assertEqual(rs["schema"], "onoes-mind-reader-service/v1")
        self.assertEqual(rs["readerProfileSha256"],
                         self.inputs["readerRoleRef"]["sha256"])
        self.assertEqual(rs["sourceHashes"],
                         self.inputs["sourceHashes"]["readerService"])

        no_flag = make_inputs()
        no_flag["syntheticOnly"] = False
        with self.assertRaises(ValueError):
            fixture.build_startup_graph(no_flag)

        bad_role_ref = make_inputs()
        bad_role_ref["connected"]["readerProfileSha256"] = h("wrong")
        with self.assertRaises(ValueError):
            fixture.build_startup_graph(bad_role_ref)

        bad_svc = make_inputs()
        bad_svc["connected"]["projectSync"]["serviceProfile"] = "C:/synthetic/other.json"
        with self.assertRaises(ValueError):
            fixture.build_startup_graph(bad_svc)

        missing_src = make_inputs()
        del missing_src["sourceHashes"]["readerService"][
            "C:/synthetic/src/reader_service_process_candidate.py"]
        with self.assertRaises(ValueError):
            fixture.build_startup_graph(missing_src)

        dup_src = make_inputs()
        dup_src["sourceHashes"]["readerService"][
            "C:/synthetic/alternate/reader_service_process_candidate.py"] = h("rspc-alt")
        with self.assertRaises(ValueError):
            fixture.build_startup_graph(dup_src)


if __name__ == "__main__":
    unittest.main()
