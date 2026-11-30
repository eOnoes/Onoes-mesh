"""Portable mocked tests for the optional reviewed per-task tool_budget.

No subprocess, model, network or live settings are touched: the controller is
imported from an explicit LOCAL_WORKER_BUDGET_SOURCE path (otherwise the
repository default) and call_dsh runs against fake child/guard helpers.
Standard library only.
"""
from pathlib import Path
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import unittest.mock

DEFAULT_SOURCE_ENV_KEY = 'LOCAL_WORKER_BUDGET_SOURCE'


def _controller_source():
    """Honor an explicit LOCAL_WORKER_BUDGET_SOURCE file path if supplied."""
    explicit = os.environ.get('LOCAL_WORKER_BUDGET_SOURCE')
    if explicit:
        return Path(explicit).resolve()
    # Repository default: this test lives in "test" one level under the repo
    # root, so the reviewed controller is always siblings under integrations/.
    return Path(__file__).resolve().parents[1] / 'integrations' / 'local_worker_candidate.py'


SOURCE = _controller_source()
_spec = importlib.util.spec_from_file_location('local_worker_budget_under_test', SOURCE)
w = importlib.util.module_from_spec(_spec)
# Register before exec so any self-reference resolves identically.
sys.modules['local_worker_budget_under_test'] = w
_spec.loader.exec_module(w)

BUDGETED = dict(initial=72, repair=48, review='Recorded productive-progress review by Nims.')


class BudgetValidationTests(unittest.TestCase):
    def test_defaults_unchanged(self):
        self.assertEqual(w.tool_budget_limits(None), (24, 16))

    def test_valid_reviewed_72_48(self):
        self.assertEqual(w.tool_budget_limits(dict(BUDGETED)), (72, 48))

    def test_boundary_values_accepted(self):
        self.assertEqual(w.tool_budget_limits(
            dict(initial=24, repair=16, review='Minimum reviewed budget.')), (24, 16))
        self.assertEqual(w.tool_budget_limits(
            dict(initial=72, repair=48, review='Maximum reviewed budget.')), (72, 48))

    def test_invalid_shapes_rejected(self):
        bad = [
            'not-a-dict',
            [],
            dict(initial=72, repair=48),  # missing review
            dict(initial=72, review='Missing repair.'),
            dict(repair=48, review='Missing initial.'),
            dict(initial=72, repair=48, review='ok', extra='unknown key'),  # unknown key
            dict(initial=None, repair=48, review='null initial'),
            dict(initial=72, repair=None, review='null repair'),
            dict(initial=72, repair=48, review=''),  # empty review
            dict(initial=72, repair=48, review='   '),  # blank review
            dict(initial=72, repair=48, review='x' * 601),  # review too long
            dict(initial=True, repair=48, review='bool initial'),  # bool is not int
            dict(initial=72, repair=False, review='bool repair'),
            dict(initial=72.0, repair=48, review='float initial'),
            dict(initial=72, repair=48.0, review='float repair'),
            dict(initial='72', repair=48, review='string initial'),
            dict(initial=7, repair=48, review='below 24'),
            dict(initial=73, repair=48, review='above 72'),
            dict(initial=72, repair=15, review='below 16'),
            dict(initial=72, repair=49, review='above 48'),
            dict(initial=72.5, repair=48, review='fractional initial'),
            dict(initial=72, repair=48, review=42),  # review not a string
        ]
        for value in bad:
            with self.assertRaises(w.WorkerHeld, msg=str(value)):
                w.tool_budget_limits(value)


class _TaskFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mesh-budget-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / 'source'
        self.runs = self.root / 'runs'
        self.home = self.root / 'dsh-home'
        for p in (self.source, self.runs, self.home):
            p.mkdir()
        (self.source / 'guide.md').write_bytes(b'old\nHISTORY\n')
        helper = SOURCE.with_name('local_worker_checks.py')
        self.assertTrue(helper.is_file(), 'local_worker_checks.py must sit next to the controller.')
        pin = dict(path=str(helper), sha256=w.sha(helper.read_bytes()))
        self.runtime = dict(schema='onoes-local-worker-runtime/v1', profile='mesh-qwen-worker',
                            provider='ustrata-flash', model='qwen3.8-flash-next-iq3-s',
                            node=pin, cli=pin, guard=pin, checks=pin, route_probe=pin,
                            route_helper=pin, profile_patch=pin,
                            source_root=str(self.source), run_root=str(self.runs), dsh_home=str(self.home))
        self.task = dict(schema='onoes-local-worker-task/v1', id='budget-task',
                         instruction='Replace old with Ready.',
                         allowed_files=['guide.md'],
                         checks=[dict(type='text_contains', path='guide.md', fragments=['Ready'])])
        self.rp, self.tp = self.root / 'runtime.json', self.root / 'task.json'

    def prepare(self, task_patch=None):
        task = dict(self.task)
        task.update(task_patch or {})
        self.rp.write_text(json.dumps(self.runtime), encoding='utf-8')
        self.tp.write_text(json.dumps(task), encoding='utf-8')
        return w.sha(self.rp.read_bytes())

    def preflight(self, r):
        return dict(loaded=True, busy=False, model=r['model'], provider=r['provider'])


class LoadTaskBudgetTests(_TaskFixture):
    def test_admitted_reviewed_budget(self):
        self.prepare({'tool_budget': dict(BUDGETED)})
        t = w.load_task(self.tp, self.runtime)
        self.assertEqual(w.tool_budget_limits(t['tool_budget']), (72, 48))

    def test_task_without_budget_still_admitted(self):
        self.prepare()
        t = w.load_task(self.tp, self.runtime)
        self.assertNotIn('tool_budget', t)

    def test_explicit_null_budget_rejected(self):
        self.prepare({'tool_budget': None})
        with self.assertRaises(w.WorkerHeld):
            w.load_task(self.tp, self.runtime)

    def test_invalid_budget_in_task_rejected(self):
        for bad in (dict(initial=73, repair=48, review='over range'),
                    dict(initial=72, repair=48),
                    dict(initial=72, repair=48, review='', extra='x')):
            self.prepare({'tool_budget': bad})
            with self.assertRaises(w.WorkerHeld, msg=str(bad)):
                w.load_task(self.tp, self.runtime)

    def test_repairs_two_still_rejected(self):
        self.prepare({'repairs': 2, 'tool_budget': dict(BUDGETED)})
        with self.assertRaises(w.WorkerHeld):
            w.load_task(self.tp, self.runtime)


class PropagationTests(_TaskFixture):
    def test_admitted_budget_reaches_fake_backend(self):
        seen = []

        def backend(scoped, workspace, evidence, prompt, attempt):
            seen.append((attempt, scoped.get('task_tool_budget')))
            (workspace / 'guide.md').write_bytes(b'Ready\nHISTORY\n')
            return dict(exitCode=0, tools=2, seconds=.01, timeout=False, stopReason=None)

        result = w.run_task(self.tp, self.rp, self.prepare({'tool_budget': dict(BUDGETED)}),
                            backend=backend, preflight=self.preflight)
        self.assertEqual(result['status'], 'READY_FOR_REVIEW')
        self.assertEqual(seen, [(1, dict(BUDGETED))])

    def test_default_callers_see_none(self):
        seen = []

        def backend(scoped, workspace, evidence, prompt, attempt):
            seen.append(scoped.get('task_tool_budget'))
            (workspace / 'guide.md').write_bytes(b'Ready\nHISTORY\n')
            return dict(exitCode=0, tools=2, seconds=.01, timeout=False, stopReason=None)

        result = w.run_task(self.tp, self.rp, self.prepare(), backend=backend, preflight=self.preflight)
        self.assertEqual(result['status'], 'READY_FOR_REVIEW')
        self.assertEqual(seen, [None])


class _FakeGuard:
    instances = []

    def __init__(self, max_tools, edit_only=True):
        self.max_tools = max_tools
        self.calls = []
        _FakeGuard.instances.append(self)

    def observe(self, row):
        return None


class _FakeJob:
    def __init__(self, child):
        self.child = child

    def terminate(self):
        pass

    def close(self):
        pass


class _FakeChild:
    pid = 4242

    def poll(self):
        return 0  # exits immediately; no real process or native job is created.

    def wait(self, timeout=None):
        return 0

    @property
    def returncode(self):
        return 0


class _FakeProcessNamespace:
    DEVNULL = -3
    STDOUT = -2
    CREATE_NO_WINDOW = 0x08000000

    def __init__(self):
        self.popen_calls = []

    def Popen(self, argv, **kwargs):
        self.popen_calls.append((argv, kwargs))
        return _FakeChild()


class CallDshBudgetTests(unittest.TestCase):
    """Actual call_dsh paths with fakes: no subprocess, model or network."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mesh-budget-call-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root / 'workspace'
        self.workspace.mkdir()
        self.fake_proc = _FakeProcessNamespace()
        _FakeGuard.instances = []
        self.originals = (w.pinned_file, w.module, w.subprocess, w.os)
        w.pinned_file = lambda item: Path(item['path'])
        w.module = lambda path, name: type('FakeGuardModule', (), {'RunGuard': _FakeGuard,
                                                                  'OwnedWindowsJob': _FakeJob})
        w.subprocess = self.fake_proc

        class PortableOs:
            name = 'nt'
            environ = {}

            @staticmethod
            def fsync(fd):
                os.fsync(fd)

        w.os = PortableOs()

        def restore():
            w.pinned_file, w.module, w.subprocess, w.os = self.originals

        self.addCleanup(restore)

    def call(self, task_tool_budget, attempt):
        evidence = self.root / ('evidence-' + str(attempt) + '-' + ('custom' if task_tool_budget else 'default'))
        evidence.mkdir()
        runtime = dict(task_allowed_files=['guide.md'], task_selected_files=['guide.md'],
                       task_tool_budget=task_tool_budget, dsh_home=str(self.root), profile='mesh-qwen-worker')
        for key in ('node', 'cli', 'guard', 'checks', 'route_probe', 'route_helper', 'profile_patch'):
            runtime[key] = dict(path=str(self.root / 'pin.json'), sha256='unused-under-fake-pin')
        (self.root / 'pin.json').write_text('{}\n', encoding='utf-8')
        prompt = w.with_file_tool_call_card('Base prompt.', ['guide.md'], ['guide.md'])
        result = w.call_dsh(runtime, self.workspace, evidence, prompt, attempt)
        receipt = json.loads((evidence / ('attempt-' + str(attempt) + '-owner.json')).read_text(encoding='utf-8'))
        sent_prompt = self.fake_proc.popen_calls[-1][0][-1]
        return result, receipt, sent_prompt

    def test_attempt_one_default_is_24_with_180_seconds(self):
        result, receipt, prompt = self.call(None, 1)
        self.assertEqual(_FakeGuard.instances[-1].max_tools, 24)
        self.assertEqual(receipt['maxTools'], 24)
        self.assertEqual(receipt['timeoutSeconds'], 180)
        self.assertIn('Actual tool budget: 24 tool calls and 180 seconds', prompt)
        self.assertEqual(result['exitCode'], 0)

    def test_attempt_two_default_is_16_with_120_seconds(self):
        result, receipt, prompt = self.call(None, 2)
        self.assertEqual(_FakeGuard.instances[-1].max_tools, 16)
        self.assertEqual(receipt['maxTools'], 16)
        self.assertEqual(receipt['timeoutSeconds'], 120)
        self.assertIn('Actual tool budget: 16 tool calls and 120 seconds', prompt)

    def test_reviewed_72_attempt_one_keeps_180_time_ceiling(self):
        result, receipt, prompt = self.call(dict(BUDGETED), 1)
        self.assertEqual(_FakeGuard.instances[-1].max_tools, 72)
        self.assertEqual(receipt['maxTools'], 72)
        self.assertEqual(receipt['timeoutSeconds'], 180)
        self.assertIn('Actual tool budget: 72 tool calls and 180 seconds', prompt)
        self.assertIn('file_path', prompt)  # shared call card injection preserved

    def test_reviewed_48_attempt_two_keeps_120_time_ceiling(self):
        result, receipt, prompt = self.call(dict(BUDGETED), 2)
        self.assertEqual(_FakeGuard.instances[-1].max_tools, 48)
        self.assertEqual(receipt['maxTools'], 48)
        self.assertEqual(receipt['timeoutSeconds'], 120)
        self.assertIn('Actual tool budget: 48 tool calls and 120 seconds', prompt)

    def test_invalid_runtime_budget_revalidated_and_held(self):
        with self.assertRaises(w.WorkerHeld):
            self.call(dict(initial=73, repair=48, review='out of range'), 1)


class DefaultSourceResolutionTests(unittest.TestCase):
    """Unset or empty LOCAL_WORKER_BUDGET_SOURCE resolves under repo integrations/."""

    def _resolve(self, fake_file, env_value):
        # Patch only this module's __file__ and the one env key; mock.patch
        # restores both automatically. No files, subprocesses or network.
        env = {} if env_value is None else {DEFAULT_SOURCE_ENV_KEY: env_value}
        with unittest.mock.patch.object(sys.modules[__name__], '__file__', fake_file), \
                unittest.mock.patch.dict(os.environ, env, clear=True):
            return _controller_source()

    def test_repo_default_under_test_directory(self):
        fake_file = str(Path('X:/synthetic/repo-name/test') / 'test_productive_tool_budget.py')
        for env_value in (None, ''):
            resolved = self._resolve(fake_file, env_value)
            expected = (Path(fake_file).resolve().parents[1]
                        / 'integrations' / 'local_worker_candidate.py')
            self.assertEqual(resolved, expected)
            self.assertEqual(resolved.name, 'local_worker_candidate.py')
            self.assertEqual(resolved.parent.name, 'integrations')
            self.assertEqual(resolved.parents[1].name, 'repo-name')
            self.assertNotEqual(resolved.parent.name, 'test')


if __name__ == '__main__':
    unittest.main()
