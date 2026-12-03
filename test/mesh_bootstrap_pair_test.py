"""Offline unit tests for mesh_bootstrap_pair_candidate.bootstrap_pair.

No real files, tempdirs, processes, network or deletion: fake launcher
objects, fake children and a fake monotonically increasing clock. The real
module is imported by path from ../integrations.
"""

import importlib.util
import json
import os
import unittest
from pathlib import Path

_MODULE_PATH = Path(__file__).parents[1] / "integrations" / "mesh_bootstrap_pair_candidate.py"
_spec = importlib.util.spec_from_file_location("mesh_bpc", _MODULE_PATH)
mb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mb)
bootstrap_pair = mb.bootstrap_pair
BootstrapHold = mb.BootstrapHold

_REAL_MONOTONIC = mb.time.monotonic
_REAL_SLEEP = mb.time.sleep
_REAL_LEXISTS = os.path.lexists
_PATHS = ["p%d" % i for i in range(7)]


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        self.t += 1.0  # strictly increasing, never frozen
        return self.t

    def sleep(self, _s):
        self.t += 0.05


class FakeWindow:
    def __init__(self):
        self.asserts = 0

    def assert_held(self):
        self.asserts += 1


class FakeChild:
    def __init__(self, pid, handle):
        self.pid = pid
        self._handle = handle
        self.dead = False

    def poll(self):
        return 1 if self.dead else None


class FakeRoles:
    def __init__(self):
        self.stamps = {}

    def register(self, child, stamp):
        self.stamps[child._handle] = stamp

    def creation_ticks(self, handle):
        return self.stamps.get(handle)


class FakeService:
    def __init__(self, profile, role, states=None):
        self.profile = profile
        self.role = role
        self.states = states if states is not None else []
        self.checked = 0
        self.launches = 0
        self.states_read = 0
        self.launch_error = None
        self.state_calls = 0
        self.ready_path_present = True

    def checked_profile(self, *args):
        self.checked += 1
        return self.profile, self.role, "binding"

    def launch_service(self, *args):
        self.launches += 1
        if self.launch_error is not None:
            raise self.launch_error
        if self.profile["attemptPath"] == _PATHS[4]:
            pid, stamp = 102, "s2"  # writer: fixed distinct identity
        else:
            pid, stamp = 101, "s1"  # reader: fixed distinct identity
        child = FakeChild(pid, "h-%d" % pid)
        # Mark this role's ready path present right after the fake launch so
        # the module's lexists probe reports native (post-launch) states.
        return child, stamp

    def ready_path(self):
        if self.profile["attemptPath"] == _PATHS[4]:
            return self.profile["readyPath"]
        return self.role["readyPath"]

    def service_state(self, *args):
        self.state_calls += 1
        item = self.states[min(self.states_read, len(self.states) - 1)]
        self.states_read += 1
        if isinstance(item, Exception):
            raise item
        return item


def make_pair(reader_states, writer_states, dup=False):
    reader_profile = {"attemptPath": _PATHS[0], "stopPath": _PATHS[1]}
    reader_role = {"readyPath": _PATHS[2], "stopPath": _PATHS[3]}
    writer_profile = {"attemptPath": _PATHS[4], "readyPath": _PATHS[5],
                      "stopPath": _PATHS[6]}
    writer_role = {"readyPath": _PATHS[6], "stopPath": _PATHS[4]}
    if dup:
        reader_role["readyPath"] = _PATHS[4]  # duplicate across the 7 targets
    reader = FakeService(reader_profile, reader_role, reader_states)
    writer = FakeService(writer_profile, writer_role, writer_states)
    return reader, writer


def ready_state(svc_idx, pid, stamp):
    return {"pid": pid, "creationTicks": stamp,
            "processLive": True, "ready": True}


class BootstrapPairTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        mb.time.monotonic = self.clock.monotonic
        mb.time.sleep = self.clock.sleep
        self.leftover = set()
        self.presence = set()
        self.lexists_calls = []

        def fake_lexists(path):
            # Pre-launch: leftover-only (empty set) so the seven-target
            # preflight stays real. Post-launch: a role's ready path counts
            # as present (the fake marks it present after fake launch), while
            # the leftover set still drives leftover-target tests.
            self.lexists_calls.append(path)
            return path in self.leftover or path in self.presence

        mb.os.path.lexists = fake_lexists
        # Default pair so tests may call self.call() directly; an explicit
        # build() in other tests replaces this pair.
        self.build()

    def tearDown(self):
        mb.time.monotonic = _REAL_MONOTONIC
        mb.time.sleep = _REAL_SLEEP
        mb.os.path.lexists = _REAL_LEXISTS

    def build(self, reader_states=None, writer_states=None,
              reader_launch_error=None, writer_launch_error=None,
              leftover=None, dup=False):
        if leftover:
            self.leftover = set(leftover)
        reader_states = reader_states or [
            {"pid": 101, "creationTicks": "s1", "processLive": True, "ready": False},
            ready_state(1, 101, "s1"),
            ready_state(1, 101, "s1"),  # final reread
        ]
        writer_states = writer_states or [
            {"pid": 102, "creationTicks": "s2", "processLive": True, "ready": False},
            ready_state(2, 102, "s2"),
        ]
        reader, writer = make_pair(reader_states, writer_states, dup=dup)
        reader.launch_error = reader_launch_error
        writer.launch_error = writer_launch_error
        roles = FakeRoles()
        self.window = FakeWindow()
        self.handles = []
        self.reader, self.writer, self.roles = reader, writer, roles
        orig_r, orig_w = reader.launch_service, writer.launch_service

        def reg_r(*a):
            c, s = orig_r(*a)
            roles.register(c, s)
            if reader.ready_path_present:
                self.presence.add(reader.ready_path())
            return c, s

        def reg_w(*a):
            c, s = orig_w(*a)
            roles.register(c, s)
            if writer.ready_path_present:
                self.presence.add(writer.ready_path())
            return c, s

        reader.launch_service = reg_r
        writer.launch_service = reg_w
        return reader, writer, roles

    def call(self, timeout=90):
        return bootstrap_pair(self.window, roles=self.roles, reader=self.reader,
                              writer=self.writer, reader_args=("pf", "sha", "ap"),
                              writer_args=("pf", "sha", "ap"),
                              handles=self.handles, timeout=timeout)

    def test_happy_path(self):
        self.build()  # explicit pair; setUp already installed a default pair
        result = self.call()
        self.assertEqual(result, {"state": "ready", "processChanges": 2})
        self.assertEqual(len(self.handles), 2)
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 1)

    def test_preflight_both_profiles_before_launch(self):
        self.build()
        self.call()
        self.assertEqual(self.reader.checked, 1)
        self.assertEqual(self.writer.checked, 1)

    def test_reader_ready_before_writer_launch(self):
        self.build()
        rstates_at_writer_launch = []
        origw = self.writer.launch_service
        def wl(*a):
            rstates_at_writer_launch.append(self.reader.states_read)
            return origw(*a)
        self.writer.launch_service = wl
        self.call()
        # writer launched only after the reader's ready observation
        self.assertTrue(rstates_at_writer_launch)
        self.assertGreaterEqual(rstates_at_writer_launch[0], 2)

    def test_handles_retain_both_tuples(self):
        self.build()
        self.call()
        self.assertEqual(len(self.handles), 2)
        self.assertEqual(self.handles[0][0].pid, 101)
        self.assertEqual(self.handles[0][1], "s1")
        self.assertEqual(self.handles[1][0].pid, 102)
        self.assertEqual(self.handles[1][1], "s2")

    def test_leftover_target_refuses_zero_launch(self):
        self.build(leftover=["p1"])
        with self.assertRaises(BootstrapHold):
            self.call()
        self.assertEqual(self.reader.launches, 0)
        self.assertEqual(self.writer.launches, 0)
        self.assertEqual(self.handles, [])

    def test_duplicate_target_refuses_zero_launch(self):
        self.build(dup=True)
        with self.assertRaises(BootstrapHold):
            self.call()
        self.assertEqual(self.reader.launches, 0)

    def test_bad_timeouts_zero_launch(self):
        for bad in (0, -5, 91, True, float("nan"), float("inf"), "90"):
            self.build()
            with self.assertRaises(BootstrapHold):
                self.call(timeout=bad)
            self.assertEqual(self.reader.launches, 0)

    def test_dead_reader_hold_no_writer(self):
        self.build(reader_states=[ready_state(1, 101, "s1")])
        # child dies right after launch
        orig = self.reader.launch_service
        def dying(*a):
            c, s = orig(*a)
            c.dead = True
            return c, s
        self.reader.launch_service = dying
        with self.assertRaises(BootstrapHold):
            self.call()
        self.assertEqual(self.writer.launches, 0)
        self.assertEqual(len(self.handles), 1)

    def test_birth_mismatch_hold_no_writer(self):
        self.build()
        orig = self.roles.creation_ticks
        self.roles.creation_ticks = lambda h: "tampered"
        with self.assertRaises(BootstrapHold):
            self.call()
        self.assertEqual(self.writer.launches, 0)

    def test_wrong_state_identity_hold(self):
        self.build(reader_states=[{"pid": 999, "creationTicks": "s1",
                                   "processLive": True, "ready": True}])
        with self.assertRaises(BootstrapHold):
            self.call()
        self.assertEqual(self.writer.launches, 0)
        self.assertEqual(len(self.handles), 1)

    def test_transient_missing_and_json_wait_same_child(self):
        self.build(reader_states=[
            FileNotFoundError(), json.JSONDecodeError("x", "y", 0),
            {"pid": 101, "creationTicks": "s1", "processLive": True, "ready": False},
            ready_state(1, 101, "s1"),
            ready_state(1, 101, "s1"),
        ])
        result = self.call()
        self.assertEqual(result["state"], "ready")
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(len(self.handles), 2)

    def test_other_native_error_propagates_handle_retained(self):
        self.build(reader_states=[OSError("native"), ready_state(1, 101, "s1")])
        with self.assertRaises(OSError):
            self.call()
        self.assertEqual(len(self.handles), 1)
        self.assertEqual(self.writer.launches, 0)

    def test_launch_unknown_reader_propagates_same_instance(self):
        class LaunchUnknown(Exception):
            child = None
            stamp = None
        err = LaunchUnknown()
        self.build(reader_launch_error=err)
        with self.assertRaises(LaunchUnknown) as cm:
            self.call()
        self.assertIs(cm.exception, err)
        self.assertEqual(self.handles, [])
        self.assertEqual(self.writer.launches, 0)

    def test_launch_unknown_writer_keeps_reader_handle(self):
        class LaunchUnknown(Exception):
            pass
        err = LaunchUnknown()
        self.build(writer_launch_error=err)
        with self.assertRaises(LaunchUnknown) as cm:
            self.call()
        self.assertIs(cm.exception, err)
        self.assertEqual(len(self.handles), 1)  # reader retained, not closed

    def test_writer_timeout_keeps_both_no_retry(self):
        self.build(writer_states=[
            {"pid": 102, "creationTicks": "s2", "processLive": True, "ready": False},
        ] * 4)
        with self.assertRaises(BootstrapHold):
            self.call(timeout=15)
        self.assertEqual(self.writer.launches, 1)
        self.assertEqual(len(self.handles), 2)

    def test_reader_dies_after_writer_ready_refuses(self):
        self.build()
        # after writer ready, the final reader reread shows the child dead
        self.reader.states[-1] = {"pid": 101, "creationTicks": "s1",
                                  "processLive": False, "ready": True}
        with self.assertRaises(BootstrapHold):
            self.call()
        self.assertEqual(len(self.handles), 2)

    def test_absent_ready_file_waits_same_child(self):
        self.build(reader_states=[
            {"pid": 101, "creationTicks": "s1", "processLive": True, "ready": False},
            ready_state(1, 101, "s1"),
            ready_state(1, 101, "s1"),  # final reread
        ])
        # The real Windows failure: while the ready file is absent, native
        # service_state raises a generic privacy refusal (NOT
        # FileNotFoundError), which the old observer could not tolerate.
        # The module must probe os.path.lexists BEFORE invoking service_state.
        class EnrollmentStorageError(Exception):
            pass

        scripted = self.reader.service_state

        def privacy_native(*a):
            # Fake native: privacy refusal while the ready file is absent.
            if self.reader.ready_path() not in self.presence:
                raise EnrollmentStorageError("privacy refusal, not FileNotFoundError")
            return scripted(*a)

        self.reader.service_state = privacy_native
        self.reader.ready_path_present = False
        # The ready file appears only after a few polls of the SAME child.
        appear_after = [3]
        orig_lexists = mb.os.path.lexists

        def counting_lexists(path):
            present = orig_lexists(path)
            if path == self.reader.ready_path() and not present:
                if appear_after[0] <= 0:
                    self.presence.add(path)
                    present = True
                else:
                    appear_after[0] -= 1
            return present

        mb.os.path.lexists = counting_lexists
        try:
            result = self.call()
        finally:
            mb.os.path.lexists = orig_lexists
        self.assertEqual(result, {"state": "ready", "processChanges": 2})
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 1)
        self.assertEqual(len(self.handles), 2)
        # service_state was never invoked while the path was absent: the
        # scripted states were consumed only after the file appeared, so the
        # first scripted state is still the first one consumed.
        self.assertEqual(self.reader.states_read, 3)

    def test_absent_ready_file_native_never_called_while_absent(self):
        self.build()
        self.reader.ready_path_present = False
        self.presence.discard(self.reader.ready_path())
        with self.assertRaises(BootstrapHold):
            self.call(timeout=5)
        # While absent, the module's probe short-circuits; the fake native is
        # never invoked at all for the absent reader (would raise privacy).
        self.assertEqual(self.reader.state_calls, 0)
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 0)

    def test_permanently_absent_ready_file_times_out_retains_handles(self):
        self.build()
        self.reader.ready_path_present = False
        self.presence.discard(self.reader.ready_path())
        with self.assertRaises(BootstrapHold):
            self.call(timeout=5)
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 0)
        self.assertEqual(len(self.handles), 1)
        self.assertIs(self.handles[0][0], self.handles[0][0])
        self.assertEqual(self.handles[0][1], "s1")

    def test_writer_absent_ready_file_waits_same_child(self):
        self.build()
        class EnrollmentStorageError(Exception):
            pass

        scripted = self.writer.service_state

        def privacy_native(*a):
            # Fake native: privacy refusal while the writer ready file is
            # absent (the exact observed Windows failure).
            if self.writer.ready_path() not in self.presence:
                raise EnrollmentStorageError("privacy refusal, not FileNotFoundError")
            return scripted(*a)

        self.writer.service_state = privacy_native
        self.writer.ready_path_present = False
        appear_after = [3]
        orig_lexists = mb.os.path.lexists

        def counting_lexists(path):
            present = orig_lexists(path)
            if path == self.writer.ready_path() and not present:
                if appear_after[0] <= 0:
                    self.presence.add(path)
                    present = True
                else:
                    appear_after[0] -= 1
            return present

        mb.os.path.lexists = counting_lexists
        try:
            result = self.call()
        finally:
            mb.os.path.lexists = orig_lexists
        self.assertEqual(result, {"state": "ready", "processChanges": 2})
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 1)
        self.assertEqual(len(self.handles), 2)
        # First scripted writer state consumed only after appearance.
        self.assertEqual(self.writer.states_read, 2)

    def test_present_ready_file_custom_valueerror_propagates_not_retried(self):
        self.build(reader_states=[ValueError("custom native failure"),
                                  ready_state(1, 101, "s1")])
        with self.assertRaises(ValueError):
            self.call()
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.reader.states_read, 1)  # no retry
        self.assertEqual(self.writer.launches, 0)
        self.assertEqual(len(self.handles), 1)

    def test_present_ready_file_privacy_refusal_propagates_not_retried(self):
        class EnrollmentStorageError(Exception):
            pass

        err = EnrollmentStorageError("privacy refusal")
        self.build(writer_states=[err, ready_state(2, 102, "s2")])
        with self.assertRaises(EnrollmentStorageError) as cm:
            self.call()
        self.assertIs(cm.exception, err)
        self.assertEqual(self.writer.launches, 1)
        self.assertEqual(self.writer.states_read, 1)  # no retry
        self.assertEqual(len(self.handles), 2)  # both children retained

    def test_reader_file_absent_at_final_check_refuses(self):
        self.build()
        orig_lexists = mb.os.path.lexists

        def vanishing_lexists(path):
            # After the writer is fully ready, the reader's ready file
            # vanishes: the final recheck must hold, never report success.
            if (path == self.reader.ready_path()
                    and self.writer.states_read >= 2):
                return False
            return orig_lexists(path)

        mb.os.path.lexists = vanishing_lexists
        try:
            with self.assertRaises(BootstrapHold):
                self.call()
        finally:
            mb.os.path.lexists = orig_lexists
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 1)
        self.assertEqual(len(self.handles), 2)

    def test_absent_at_final_check_never_calls_native_reader(self):
        self.build()
        orig_lexists = mb.os.path.lexists

        def vanishing_lexists(path):
            if (path == self.reader.ready_path()
                    and self.writer.states_read >= 2):
                return False
            return orig_lexists(path)

        scripted = self.reader.service_state
        native_calls = []

        def tracked_native(*a):
            native_calls.append(self.reader.ready_path() in self.presence)
            return scripted(*a)

        self.reader.service_state = tracked_native
        mb.os.path.lexists = vanishing_lexists
        try:
            with self.assertRaises(BootstrapHold):
                self.call()
        finally:
            mb.os.path.lexists = orig_lexists
        # Reader native ran exactly twice (both while present); the final
        # absence was detected by the probe, not by a native privacy refusal.
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 1)
        self.assertEqual(len(self.handles), 2)
        self.assertEqual(self.reader.state_calls, 2)
        self.assertEqual(native_calls, [True, True])  # native only when present


    def test_ready_after_deadline_does_not_launch_writer(self):
        self.build()
        def late_ready(*args):
            self.clock.t += 1000
            return ready_state(1, 101, "s1")
        self.reader.service_state = late_ready
        with self.assertRaises(BootstrapHold):
            self.call(timeout=5)
        self.assertEqual(self.reader.launches, 1)
        self.assertEqual(self.writer.launches, 0)
        self.assertEqual(len(self.handles), 1)


if __name__ == "__main__":
    unittest.main()
