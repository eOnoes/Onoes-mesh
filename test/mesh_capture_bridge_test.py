"""Synthetic-fixture tests for the guarded cold-capture bridge.

Fakes simulate the existing native adapters; no real process, service or
private path is touched. Run: python test/mesh_capture_bridge_test.py

Fixture hygiene: each test gets its own uniquely-named temp directory under
the system temp parent. Cleanup removes ONLY the exact directory this test
created (verified by resolved identity, parent and name prefix); it never
walks or deletes any preexisting path.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER_PATH = ROOT / "integrations" / "mesh_capture_bridge_candidate.py"


def load_helper():
    spec = importlib.util.spec_from_file_location(
        "mesh_capture_bridge_candidate", HELPER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helper = load_helper()

HEX64 = "ab" * 32
HEX64B = "cd" * 32
OWNED_TEMP_PARENT = Path(tempfile.gettempdir()).resolve()
TMP_PREFIX = "mesh-capture200-"


def sha_of(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class StartupUnknown(Exception):
    def __init__(self, children, error):
        super().__init__("startup unknown")
        self.children = children
        self.error = error


class NativeLaunchUnknown(Exception):
    def __init__(self, handle):
        super().__init__("native launch unknown")
        self.handle = handle


class FakeWindow:
    def __init__(self, workspace):
        self.workspace = workspace
        self.held = True

    def assert_held(self):
        if not self.held:
            raise AssertionError("window not held")


def make_receipt(pid, ticks):
    # FLAT native contract: Id plus StartTime at the top level.
    return json.dumps({"Id": pid, "StartTime": ticks})


class FakeStartup:
    """Records sequencing; uses actual receipt hashes and path existence.

    publish_capture returns None on success and raises an ordinary
    RuntimeError on failure: the bridge helper itself is expected to wrap
    that into StartupUnknown. No hidden native wrapping lives in the fake.
    """

    StartupUnknown = StartupUnknown

    def __init__(self, root, receipt_text, profiles_obj):
        self.ROOT = root
        self.receipt_path = root.parent / "workroom-ab-preview-process.json"
        self.receipt_text = receipt_text
        self.profiles_obj = profiles_obj
        self.publish_fails = False
        self.checked_startup_result = None
        self.calls = []

    def _write_receipt(self):
        self.receipt_path.write_text(self.receipt_text, encoding="utf-8")

    def digest(self, path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def read(self, path, expected_sha=None):
        actual = self.digest(path)
        if expected_sha is not None and actual != expected_sha:
            raise ValueError("receipt digest mismatch")
        return json.loads(path.read_text(encoding="utf-8"))

    def receipt_ticks(self, record):
        # Native contract: ticks come from the FLAT record, not an Owner key.
        return record["StartTime"]

    def checked_startup(self, approval_path, approval_sha):
        self.calls.append("checked_startup")
        return self.checked_startup_result

    def profiles(self, handoff):
        return {"capture": self.profiles_obj}

    def publish_capture(self, window, launch, roles, profile, selection,
                        child, ticks, previous_sha):
        self.calls.append("publish_capture")
        if self.publish_fails:
            raise RuntimeError("gateway hold")
        return None


class FakeLaunch:
    CAPTURE_SCHEMA = "capture-profile-v7"

    def __init__(self, profile_obj, roles_obj):
        self.profile_obj = profile_obj
        self.roles_obj = roles_obj
        self.calls = []
        self.launch_outcome = None  # None = success, else exception

    def checked_launch(self, profile_path, profile_sha, approval_path):
        self.calls.append("checked_launch")
        return self.profile_obj, self.roles_obj

    def launch_mesh(self, profile_path, profile_sha, approval_path):
        self.calls.append("launch_mesh")
        if self.launch_outcome is not None:
            raise self.launch_outcome
        return {"proc": "synthetic-child"}, 999001, {"log": "attempt"}


class FakeRoles:
    def __init__(self, alive=False, error=None):
        self.alive = alive
        self.error = error

    def same_process_alive(self, pid, ticks):
        if self.error is not None:
            raise self.error
        return self.alive


class BridgeTestCase(unittest.TestCase):
    def _create_owned_tmp(self):
        created = Path(tempfile.mkdtemp(prefix=TMP_PREFIX,
                                        dir=str(OWNED_TEMP_PARENT)))
        self._created_dir = created
        self.addCleanup(self._remove_owned_tmp)

    def _remove_owned_tmp(self):
        target = self._created_dir
        parent = OWNED_TEMP_PARENT
        resolved_parent = Path(str(parent)).resolve()
        if target.name.startswith(TMP_PREFIX) \
                and target.parent == resolved_parent \
                and target.resolve() == target:
            shutil.rmtree(str(target))

    def setUp(self):
        self._create_owned_tmp()
        base = self._created_dir
        self.root = base / "live"
        self.root.mkdir()
        self.receipt_path = base / "workroom-ab-preview-process.json"
        self.receipt_text = make_receipt(4001, 700001)
        self.receipt_path.write_text(self.receipt_text, encoding="utf-8")
        self.receipt_sha = sha_of(self.receipt_text)

        self.log_dir = self.root / "logs"
        self.log_dir.mkdir()
        # Native contract: log paths are STRINGS in the approved profile.
        self.attempt = str(self.log_dir / "attempt.json")
        self.stdout = str(self.log_dir / "stdout.log")
        self.stderr = str(self.log_dir / "stderr.log")

        self.selection = {
            "profilePath": str(self.root / "profile.json"),
            "profileSha256": HEX64,
            "approvalPath": "capture-approval-path",
            "approvalSha256": "ef" * 32,
        }
        self.capture = {
            "schema": FakeLaunch.CAPTURE_SCHEMA,
            "workspace": str(self.root),
            "attemptPath": self.attempt,
            "stdoutPath": self.stdout,
            "stderrPath": self.stderr,
        }
        # Real API: handoff stores the selection; profiles returns bodies.
        self.startup = FakeStartup(self.root, self.receipt_text,
                                   self.capture)
        self.startup.checked_startup_result = (
            {"approved": True}, {"capture": self.selection},
            {"memory": True}, {"recovery": True})
        self.roles = FakeRoles(alive=False)
        self.launch = FakeLaunch(self.capture, self.roles)
        self.window = FakeWindow(self.root)

    def call(self, **overrides):
        kwargs = {
            "startup": self.startup,
            "launch": self.launch,
            "roles": self.roles,
            "approval_path": "approval-path-opaque",
            "approval_sha": HEX64B,
            "previous_receipt_path": self.receipt_path,
            "previous_receipt_sha256": self.receipt_sha,
            "previous_pid": 4001,
            "previous_creation_ticks": 700001,
        }
        kwargs.update(overrides)
        return helper.capture_once(self.window, **kwargs)

    def assert_no_launch(self):
        self.assertNotIn("launch_mesh", self.launch.calls)
        self.assertNotIn("publish_capture", self.startup.calls)

    def test_good_exact_single_launch_publish_and_handle(self):
        result, children = self.call()
        self.assertEqual(result,
                         {"state": "published_capture", "processChanges": 1})
        self.assertEqual(children, [{"proc": "synthetic-child"}])
        self.assertEqual(self.launch.calls,
                         ["checked_launch", "launch_mesh"])
        self.assertEqual(self.startup.calls,
                         ["checked_startup", "publish_capture"])

    def test_original_alive_blocks_zero_launch(self):
        self.roles.alive = True
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.assert_no_launch()

    def test_stale_hash_after_checked_startup_blocks_launch(self):
        original = self.startup.checked_startup

        def mutating(approval_path, approval_sha):
            out = original(approval_path, approval_sha)
            self.startup.receipt_text = make_receipt(4001, 700002)
            self.startup._write_receipt()
            return out

        self.startup.checked_startup = mutating
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.assert_no_launch()

    def test_role_schema_and_workspace_mismatch_block_launch(self):
        self.launch.roles_obj = FakeRoles()
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.launch.roles_obj = self.roles
        self.capture["schema"] = "other-schema"
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.capture["schema"] = FakeLaunch.CAPTURE_SCHEMA
        self.capture["workspace"] = str(self.root / "elsewhere")
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.capture["workspace"] = str(self.root)
        self.assert_no_launch()

    def test_leftover_log_paths_block_launch(self):
        Path(self.stdout).write_text("leftover", encoding="utf-8")
        with self.assertRaises(helper.BridgeHold):
            self.call()
        Path(self.stdout).unlink()
        Path(self.stderr).write_text("leftover", encoding="utf-8")
        with self.assertRaises(helper.BridgeHold):
            self.call()
        Path(self.stderr).unlink()
        self.capture["stderrPath"] = self.stdout
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.capture["stderrPath"] = self.stderr
        self.assert_no_launch()

    def test_strict_bad_ints_digests_and_paths_block_launch(self):
        with self.assertRaises(helper.BridgeHold):
            self.call(previous_pid=True)
        with self.assertRaises(helper.BridgeHold):
            self.call(previous_creation_ticks="700001")
        with self.assertRaises(helper.BridgeHold):
            self.call(previous_receipt_sha256=" +ab" * 16)
        with self.assertRaises(helper.BridgeHold):
            self.call(previous_receipt_sha256="ab" * 32 + " ")
        with self.assertRaises(helper.BridgeHold):
            self.call(previous_receipt_sha256="AB" * 32)
        with self.assertRaises(helper.BridgeHold):
            self.call(previous_receipt_path=self.root / "other.json")
        self.receipt_path.unlink()
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.receipt_path.write_text(self.receipt_text, encoding="utf-8")
        with self.assertRaises(helper.BridgeHold):
            self.call(previous_pid=True)
        self.capture["attemptPath"] = 12
        with self.assertRaises(helper.BridgeHold):
            self.call()
        self.capture["attemptPath"] = self.attempt
        self.assert_no_launch()

    def test_death_observation_error_propagates(self):
        self.roles.error = RuntimeError("observation failed")
        with self.assertRaises(RuntimeError):
            self.call()
        self.assert_no_launch()

    def test_native_unknown_launch_propagates_same_instance(self):
        handle = {"native": "handle"}
        err = NativeLaunchUnknown(handle)
        self.launch.launch_outcome = err
        with self.assertRaises(NativeLaunchUnknown) as caught:
            self.call()
        self.assertIs(caught.exception, err)
        self.assertIs(caught.exception.handle, handle)
        self.assertNotIn("publish_capture", self.startup.calls)

    def test_publication_failure_retains_child_no_second_launch(self):
        self.startup.publish_fails = True
        with self.assertRaises(StartupUnknown) as caught:
            self.call()
        self.assertEqual(caught.exception.children,
                         [{"proc": "synthetic-child"}])
        self.assertIsInstance(caught.exception.error, RuntimeError)
        self.assertEqual(self.launch.calls,
                         ["checked_launch", "launch_mesh"])


if __name__ == "__main__":
    unittest.main()
