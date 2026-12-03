import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_ROOT = Path(__file__).parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "mesh_retire_pair_candidate",
    _ROOT / "integrations" / "mesh_retire_pair_candidate.py")
_mod = importlib.util.module_from_spec(_SPEC)
sys.modules["mesh_retire_pair_candidate"] = _mod
_SPEC.loader.exec_module(_mod)
retire_pair = _mod.retire_pair
RetirementHold = _mod.RetirementHold

WRITER_ARGS = ("/w/profile", "sha-w", "/w/approval")
READER_ARGS = ("/r/profile", "sha-r", "/r/approval")


class FakeWindow:
    def __init__(self, events):
        self.events = events

    def assert_held(self):
        self.events.append(("assert_held",))

    def _owns_gateway(self, pid, port):
        self.events.append(("owns_gateway", pid, port))


def good_gateway():
    return {"pid": 100, "creationTicks": 1000, "port": 25000,
            "writer": {"pid": 200, "creationTicks": 2000},
            "reader": {"pid": 300, "creationTicks": 3000}}


class FakeObs:
    """poll() is None while alive and 0 once the matching action fires."""
    def __init__(self, events, tag, allow_terminate, fail=False):
        self.events = events
        self.tag = tag
        self.allow_terminate = allow_terminate
        self.dead = False
        if fail:
            raise RuntimeError("observation open failed")

    def poll(self):
        if self.dead:
            return 0
        return None

    def terminate(self):
        self.events.append(("terminate", self.tag))
        if not self.allow_terminate:
            raise AssertionError("terminate without allow_terminate")
        self.dead = True


def make_recovery(events, fail_index=None):
    """Created observations are kept by tag so services can stop them.

    A failing construction raises BEFORE the observation is registered or
    appended to handles, so a failed construction leaves only prior handles.
    """
    calls = {"n": 0}
    by_tag = {}

    def process_observation(window, roles, pid, ticks, args, allow_terminate=False):
        calls["n"] += 1
        tag = {100: "gateway", 200: "writer", 300: "reader"}[pid]
        events.append(("observation", tag, list(args), allow_terminate))
        if fail_index is not None and calls["n"] == fail_index:
            raise RuntimeError("observation open failed")
        obs = FakeObs(events, tag, allow_terminate)
        by_tag[tag] = obs
        return obs

    recovery = SimpleNamespace(ProcessObservation=process_observation)
    recovery.obs_by_tag = by_tag
    return recovery


class FakeService:
    """Successful request_stop marks the matching observation dead.

    A failing request_stop records the event but must NOT mark dead, so the
    wait loop keeps waiting and a bounded fake clock drives the timeout hold.
    Post-state defaults: processLive False with the original pid/ticks.
    """
    def __init__(self, events, tag, args, obs_by_tag, pid, ticks, live=True,
                 ready=True, stop_raises=False,
                 post_live=False, post_pid=None, post_ticks=None):
        self.events = events
        self.tag = tag
        self.args = args
        self.obs_by_tag = obs_by_tag
        self.reads = 0
        self.stop_raises = stop_raises
        self.pre = dict(ready=ready, processLive=live, pid=pid, creationTicks=ticks)
        self.post = dict(processLive=post_live,
                         pid=pid if post_pid is None else post_pid,
                         creationTicks=ticks if post_ticks is None else post_ticks)

    def service_state(self, *args):
        assert args == self.args
        self.reads += 1
        self.events.append(("service_state", self.tag))
        if self.reads == 1:
            return dict(self.pre)
        return dict(self.post)

    def request_stop(self, *args):
        assert args == self.args
        self.events.append(("request_stop", self.tag))
        if self.stop_raises:
            raise RuntimeError("stop failed")
        obs = self.obs_by_tag.get(self.tag)
        if obs is not None:
            obs.dead = True


def _bounded_clock(step=1.0):
    value = [0.0]

    def mono():
        current = value[0]
        value[0] = current + step
        return current

    return mono


def setup(gateway=None, fail_obs=None, w_over=None, r_over=None,
          w_stop_raises=False, r_stop_raises=False, post=None,
          timeout=90):
    events = []
    gw = gateway if gateway is not None else good_gateway()
    recovery = make_recovery(events, fail_index=fail_obs)
    w = FakeService(events, "writer", WRITER_ARGS, recovery.obs_by_tag,
                    pid=gw["writer"]["pid"], ticks=gw["writer"]["creationTicks"],
                    stop_raises=w_stop_raises, **(w_over or {}))
    r = FakeService(events, "reader", READER_ARGS, recovery.obs_by_tag,
                    pid=gw["reader"]["pid"], ticks=gw["reader"]["creationTicks"],
                    stop_raises=r_stop_raises, **(r_over or {}))
    if post == "replacement":
        w.post.update(processLive=False, pid=999, creationTicks=9999)
    elif post == "living":
        w.post.update(processLive=True)
    window = FakeWindow(events)
    handles = []
    kw = dict(roles="pair", recovery=recovery, writer=w, reader=r, gateway=gw,
              writer_args=WRITER_ARGS, reader_args=READER_ARGS,
              node_executable="node.exe", python_executable="python.exe",
              gateway_entry="mind_gateway.js",
              handles=handles, timeout=timeout)
    return window, kw, handles, events


class RetirePairTests(unittest.TestCase):
    def call(self, window, kw):
        return retire_pair(window, **kw)

    def test_happy_path_order_and_handles(self):
        window, kw, handles, events = setup()
        with mock.patch.object(_mod.time, "monotonic", _bounded_clock()), \
                mock.patch.object(_mod.time, "sleep"):
            result = self.call(window, kw)
        self.assertEqual(result, {"state": "retired", "processChanges": 3})
        self.assertEqual([e for e in events if e[0] != "assert_held"],
                         [("service_state", "writer"), ("service_state", "reader"),
                          ("owns_gateway", 100, 25000),
                          ("observation", "gateway", ["node.exe", "mind_gateway.js", "--native-mind"], True),
                          ("observation", "writer", ["python.exe"], False),
                          ("observation", "reader", ["python.exe"], False),
                          ("terminate", "gateway"),
                          ("request_stop", "writer"), ("request_stop", "reader"),
                          ("service_state", "writer"), ("service_state", "reader")])
        self.assertEqual(len(handles), 3)
        self.assertTrue(handles[0].allow_terminate)
        self.assertFalse(handles[1].allow_terminate)
        self.assertFalse(handles[2].allow_terminate)

    def test_state_mismatch_holds_before_any_action(self):
        window, kw, handles, events = setup(r_over=dict(ready=False))
        with self.assertRaises(RetirementHold):
            self.call(window, kw)
        self.assertEqual([e for e in events if e[0] != "assert_held"],
                         [("service_state", "writer"), ("service_state", "reader")])
        self.assertEqual(handles, [])

    def test_invalid_identity_and_window_args_hold(self):
        gw = good_gateway()
        gw["writer"]["pid"] = True
        self._assert_no_action(gateway=gw)
        gw2 = good_gateway()
        gw2["reader"]["pid"] = gw2["writer"]["pid"]
        self._assert_no_action(gateway=gw2)
        gw3 = good_gateway()
        gw3["port"] = 70000
        self._assert_no_action(gateway=gw3)
        self._assert_no_action(timeout=0)
        self._assert_no_action(timeout=True)
        self._assert_no_action(timeout=91)
        gw4 = good_gateway()
        gw4["port"] = 0
        self._assert_no_action(gateway=gw4)

    def _assert_no_action(self, **over):
        window, kw, handles, events = setup()
        kw.update(over)
        with self.assertRaises(RetirementHold):
            self.call(window, kw)
        self.assertEqual([e for e in events if e[0] != "assert_held"], [])
        self.assertEqual(handles, [])

    def test_third_observation_failure_keeps_two_handles_no_stop(self):
        window, kw, handles, events = setup(fail_obs=3)
        with self.assertRaises(RuntimeError):
            self.call(window, kw)
        self.assertEqual(len(handles), 2)
        self.assertNotIn("terminate", [e[0] for e in events])
        self.assertNotIn("request_stop", [e[0] for e in events])

    def test_preaction_poll_change_holds_before_first_stop(self):
        window, kw, handles, events = setup()
        orig = kw["recovery"].ProcessObservation

        def obs2(window_, roles, pid, ticks, args, allow_terminate=False):
            o = orig(window_, roles, pid, ticks, args, allow_terminate=allow_terminate)
            if pid == 300:
                o.dead = True  # reader died between construction and liveness check
            return o

        kw["recovery"] = SimpleNamespace(ProcessObservation=obs2,
                                         obs_by_tag=kw["recovery"].obs_by_tag)
        with self.assertRaises(RetirementHold):
            self.call(window, kw)
        self.assertNotIn("terminate", [e[0] for e in events])
        self.assertNotIn("request_stop", [e[0] for e in events])
        self.assertEqual(len(handles), 3)

    def test_writer_stop_error_propagates_after_gateway_death(self):
        window, kw, handles, events = setup(w_stop_raises=True)
        with mock.patch.object(_mod.time, "monotonic", _bounded_clock()), \
                mock.patch.object(_mod.time, "sleep"):
            with self.assertRaises(RuntimeError):
                self.call(window, kw)
        self.assertIn(("terminate", "gateway"), events)
        self.assertIn(("request_stop", "writer"), events)
        self.assertNotIn(("request_stop", "reader"), events)
        self.assertEqual(len(handles), 3)

    def test_reader_stop_error_propagates_after_writer_stop(self):
        window, kw, handles, events = setup(r_stop_raises=True)
        with mock.patch.object(_mod.time, "monotonic", _bounded_clock()), \
                mock.patch.object(_mod.time, "sleep"):
            with self.assertRaises(RuntimeError):
                self.call(window, kw)
        self.assertIn(("terminate", "gateway"), events)
        self.assertIn(("request_stop", "writer"), events)
        self.assertIn(("request_stop", "reader"), events)
        self.assertNotIn(("service_state", "reader"),
                         events[events.index(("request_stop", "reader")) + 1:])
        self.assertEqual(len(handles), 3)

    def test_gateway_timeout_prevents_worker_stops(self):
        window, kw, handles, events = setup()
        # Gateway stays alive after the initial poll validation: terminate()
        # here only records the event, so no request_stop may ever occur.
        original_observe = kw["recovery"].ProcessObservation
        def observe(*args, **kwargs):
            observation = original_observe(*args, **kwargs)
            if observation.tag == "gateway":
                observation.terminate = lambda: events.append(("terminate", "gateway"))
            return observation
        kw["recovery"].ProcessObservation = observe
        kw.update(timeout=1)
        with mock.patch.object(_mod.time, "monotonic", _bounded_clock(step=50.0)), \
                mock.patch.object(_mod.time, "sleep"):
            with self.assertRaises(RetirementHold):
                self.call(window, kw)
        self.assertNotIn("request_stop", [e[0] for e in events])
        self.assertEqual(len(handles), 3)

    def test_post_state_replacement_or_living_refuses(self):
        for post in ("replacement", "living"):
            window, kw, handles, events = setup(post=post)
            with mock.patch.object(_mod.time, "monotonic", _bounded_clock()), \
                    mock.patch.object(_mod.time, "sleep"):
                with self.assertRaises(RetirementHold):
                    self.call(window, kw)
            self.assertEqual(len(handles), 3)

    def test_reader_stop_timeout_preserves_all_handles(self):
        window, kw, handles, events = setup()
        # Gateway and writer stop normally; only the reader stays alive after
        # its request_stop, so the deadline hold fires with all handles kept.
        orig_stop = kw["reader"].request_stop

        def stop(*args):
            orig_stop(*args)
            # Simulate the reader surviving its stop: it must stay alive so
            # the bounded clock drives the timeout hold.
            kw["recovery"].obs_by_tag["reader"].dead = False

        kw["reader"].request_stop = stop
        kw.update(timeout=1)
        with mock.patch.object(_mod.time, "monotonic", _bounded_clock(step=50.0)), \
                mock.patch.object(_mod.time, "sleep"):
            with self.assertRaises(RetirementHold):
                self.call(window, kw)
        self.assertEqual([e for e in events if e[0] == "request_stop"],
                         [("request_stop", "writer"), ("request_stop", "reader")])
        self.assertEqual(len(handles), 3)

    def test_native_state_exception_not_treated_as_dead(self):
        window, kw, handles, events = setup()
        kw["writer"].service_state = mock.Mock(side_effect=RuntimeError("state failed"))
        with self.assertRaises(RuntimeError):
            self.call(window, kw)
        self.assertNotIn("terminate", [e[0] for e in events])
        self.assertNotIn("request_stop", [e[0] for e in events])
        self.assertEqual(handles, [])


if __name__ == "__main__":
    unittest.main()
