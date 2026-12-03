"""Task-layer tests use synthetic backends and disposable files, no model or service."""
from pathlib import Path
import copy
import hashlib
import importlib.util
import json
import tempfile
import unittest
import os
import sys
import subprocess

source = Path(__file__).resolve().parents[1] / 'integrations/local_worker_candidate.py'
spec = importlib.util.spec_from_file_location('local_worker_under_test', source)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mesh-worker-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / 'source'
        self.runs = self.root / 'runs'
        self.home = self.root / 'dsh-home'
        for p in (self.source, self.runs, self.home):
            p.mkdir()
        (self.source / 'guide.md').write_bytes(b'old\r\nHISTORY\r\npreserve  me\r\n')
        (self.source / 'context.txt').write_bytes(b'Context stays unchanged.')
        stub = self.root / 'pinned.txt'
        stub.write_bytes(b'Owned synthetic pin; never executed.')
        pin = dict(path=str(stub), sha256=w.sha(stub.read_bytes()))
        helper = source.with_name('local_worker_checks.py')
        self.runtime = dict(schema='onoes-local-worker-runtime/v1', profile='mesh-qwen-worker',
                            provider='ustrata-flash', model='qwen3.8-flash-next-iq3-s',
                            node=pin, cli=pin, guard=pin, route_probe=pin, route_helper=pin, profile_patch=pin,
                            checks=dict(path=str(helper), sha256=w.sha(helper.read_bytes())),
                            source_root=str(self.source), run_root=str(self.runs), dsh_home=str(self.home))
        self.task = dict(schema='onoes-local-worker-task/v1', id='sample-task', instruction='Replace old with Ready.',
                         allowed_files=['guide.md'], context_files=['context.txt'], repairs=1,
                         checks=[dict(type='text_contains', path='guide.md', fragments=['Ready']),
                                 dict(type='preserve_suffix', path='guide.md', marker='HISTORY')])
        self.rp, self.tp = self.root / 'runtime.json', self.root / 'task.json'

    def prepare(self):
        self.rp.write_text(json.dumps(self.runtime), encoding='utf-8')
        self.tp.write_text(json.dumps(self.task), encoding='utf-8')
        return w.sha(self.rp.read_bytes())

    def run_case(self, backend, preflight=None):
        return w.run_task(self.tp, self.rp, self.prepare(), backend=backend,
                          preflight=preflight or (lambda r: dict(loaded=True, busy=False, model=r['model'], provider=r['provider'])))

    @staticmethod
    def answer():
        return dict(exitCode=0, tools=2, seconds=.01, timeout=False, stopReason=None)

    def success(self, runtime, workspace, evidence, prompt, attempt):
        self.assertIn('Fixed acceptance checks:', prompt)
        p = workspace / 'guide.md'
        p.write_bytes(p.read_bytes().replace(b'old', b'Ready'))
        return self.answer()

    def test_candidate_ready_without_changing_source(self):
        before = (self.source / 'guide.md').read_bytes()
        result = self.run_case(self.success)
        self.assertEqual(result['status'], 'READY_FOR_REVIEW')
        self.assertEqual(result['modelTasks'], 1)
        self.assertFalse(result['sourceApplied'])
        self.assertFalse(result['functionalCodeTestsRun'])
        self.assertEqual((self.source / 'guide.md').read_bytes(), before)
        self.assertIn('+Ready', (self.runs / 'sample-task/review.patch').read_text())
        self.assertFalse((self.runs / 'WORKER.lock').exists())

    def test_one_focused_repair_after_a_real_failed_check(self):
        calls = []
        def backend(r, workspace, evidence, prompt, n):
            calls.append(n)
            if n == 2:
                self.assertIn('One admitted focused repair', prompt)
                self.assertIn('required literal fragment missing', prompt)
                return self.success(r, workspace, evidence, prompt, n)
            return self.answer()
        result = self.run_case(backend)
        self.assertEqual(calls, [1, 2])
        self.assertEqual(result['status'], 'READY_FOR_REVIEW')
        self.assertFalse(json.loads((self.runs / 'sample-task/check-1.json').read_bytes())['passed'])

    def test_two_misses_are_terminal_no_third_attempt(self):
        calls = []
        def miss(*args):
            calls.append(args[-1])
            return self.answer()
        result = self.run_case(miss)
        self.assertEqual(result['status'], 'CHECKS_FAILED')
        self.assertEqual(calls, [1, 2])

    def test_no_repair_when_task_admits_zero(self):
        self.task['repairs'] = 0
        result = self.run_case(lambda *args: self.answer())
        self.assertEqual(result['modelTasks'], 1)
        self.assertEqual(result['status'], 'CHECKS_FAILED')

    def test_guard_stop_never_retries_and_keeps_lease(self):
        calls = []
        def stop(*args):
            calls.append(args[-1])
            return dict(exitCode=124, stopReason='tool-call limit reached', timeout=False)
        with self.assertRaises(w.WorkerHeld):
            self.run_case(stop)
        self.assertEqual(calls, [1])
        self.assertTrue((self.runs / 'WORKER.lock').exists())
        self.assertTrue((self.runs / 'sample-task/HELD.json').is_file())

    def test_context_write_is_held_without_source_mutation(self):
        def bad(r, workspace, evidence, prompt, n):
            (workspace / 'context.txt').write_bytes(b'bad')
            return self.answer()
        with self.assertRaisesRegex(w.WorkerHeld, 'context or unlisted'):
            self.run_case(bad)
        self.assertEqual((self.source / 'context.txt').read_bytes(), b'Context stays unchanged.')

    def test_extra_file_is_held(self):
        def bad(r, workspace, *args):
            (workspace / 'other.txt').write_bytes(b'bad')
            return self.answer()
        with self.assertRaises(w.WorkerHeld):
            self.run_case(bad)

    def test_used_task_id_does_not_replay_or_modify_evidence(self):
        self.run_case(self.success)
        original = (self.runs / 'sample-task/RESULT.json').read_bytes()
        with self.assertRaisesRegex(w.WorkerHeld, 'no replay'):
            self.run_case(lambda *args: self.fail('Replayed task'))
        self.assertEqual((self.runs / 'sample-task/RESULT.json').read_bytes(), original)
        self.assertFalse((self.runs / 'WORKER.lock').exists())

    def test_cli_preview_refuses_used_id_without_new_artifacts(self):
        self.run_case(self.success)
        original = (self.runs / 'sample-task/RESULT.json').read_bytes()
        result = subprocess.run([sys.executable, '-I', '-B', str(source), 'preview', '--task', str(self.tp),
                                 '--runtime', str(self.rp), '--runtime-sha256', w.sha(self.rp.read_bytes())],
                                capture_output=True, text=True, timeout=10,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertEqual(result.returncode, 3)
        self.assertIn('no replay', json.loads(result.stdout)['reason'])
        self.assertEqual((self.runs / 'sample-task/RESULT.json').read_bytes(), original)
        self.assertFalse((self.runs / 'WORKER.lock').exists())

    def fixture_snapshot(self):
        """Byte-exact regular-file contents plus directory paths; no atime/mtime."""
        files, folders = {}, set()
        for p in sorted(self.root.rglob('*')):
            rel = p.relative_to(self.root).as_posix()
            if p.is_dir():
                folders.add(rel)
            elif p.is_file():
                files[rel] = p.read_bytes()
        return dict(files=files, folders=folders)

    def cli_preview(self, expected_sha):
        return subprocess.run([sys.executable, '-I', '-B', str(source), 'preview', '--task', str(self.tp),
                               '--runtime', str(self.rp), '--runtime-sha256', expected_sha],
                              capture_output=True, text=True, timeout=10,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def assert_fixture_unchanged(self, snapshot):
        after = self.fixture_snapshot()
        self.assertEqual(set(after['files']), set(snapshot['files']))
        for name in sorted(snapshot['files']):
            self.assertEqual(after['files'][name], snapshot['files'][name], msg='Fixture file changed: ' + name)
        self.assertEqual(after['folders'], snapshot['folders'])

    def test_cli_preview_readiness_creates_nothing_for_zero_and_one_repairs(self):
        for repairs in (0, 1):
            with self.subTest(repairs=repairs):
                self.task['repairs'] = repairs
                expected = self.prepare()
                snapshot = self.fixture_snapshot()
                for call in (1, 2):
                    result = self.cli_preview(expected)
                    self.assertEqual(result.returncode, 0, msg='preview call %d output: %r' % (call, result.stdout + result.stderr))
                    payload = json.loads(result.stdout)
                    self.assertEqual(payload['status'], 'PREVIEW_READY')
                    self.assertEqual(payload['taskId'], 'sample-task')
                    self.assertEqual(payload['files'], self.task['allowed_files'])
                    self.assertIs(payload['createsNothing'], True)
                    self.assertEqual(payload['modelTasks'], 0)
                    self.assertIs(payload['sourceApplied'], False)
                    self.assertEqual(payload['maxAttempts'], 1 + repairs)
                    self.assert_fixture_unchanged(snapshot)

    def test_cli_preview_holds_existing_lease_without_release_retry_or_new_files(self):
        self.prepare()
        lease = self.runs / 'WORKER.lock'
        lease.write_bytes(b'Synthetic existing lease; never release it.')
        snapshot = self.fixture_snapshot()
        result = self.cli_preview(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 3)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['status'], 'HELD')
        self.assertIs(payload['automaticRetry'], False)
        self.assertIn('lease exists', payload['reason'])
        self.assert_fixture_unchanged(snapshot)
        self.assertEqual(lease.read_bytes(), b'Synthetic existing lease; never release it.')
        self.assertFalse((self.runs / 'sample-task').exists())

    def test_cli_preview_mismatched_runtime_sha_holds_without_touching_fixture(self):
        self.prepare()
        snapshot = self.fixture_snapshot()
        wrong = hashlib.sha256(b'Known different expected runtime hash.').hexdigest()
        self.assertEqual(len(wrong), 64)
        result = self.cli_preview(wrong)
        self.assertEqual(result.returncode, 3)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['status'], 'HELD')
        self.assertIs(payload['automaticRetry'], False)
        self.assertIn('Runtime configuration changed', payload['reason'])
        self.assertEqual(self.rp.read_bytes(), json.dumps(self.runtime).encode('utf-8'))
        self.assert_fixture_unchanged(snapshot)

    def test_stale_lease_is_not_inferred_safe_to_remove(self):
        (self.runs / 'WORKER.lock').write_bytes(b'Unknown original actor')
        with self.assertRaisesRegex(w.WorkerHeld, 'lease exists'):
            self.run_case(lambda *args: self.fail('Replayed stale lease'))
        self.assertEqual((self.runs / 'WORKER.lock').read_bytes(), b'Unknown original actor')
        self.assertFalse((self.runs / 'sample-task').exists())

    def test_pinned_runtime_tamper_refuses_before_backend(self):
        expected = self.prepare()
        (self.root / 'pinned.txt').write_bytes(b'changed')
        with self.assertRaisesRegex(w.WorkerHeld, 'Pinned runtime'):
            w.run_task(self.tp, self.rp, expected, backend=lambda *args: self.fail('Ran changed runtime'))
        self.assertFalse((self.runs / 'WORKER.lock').exists())

    def test_offline_preflight_starts_nothing_and_leaves_no_lease(self):
        def offline(r):
            raise w.WorkerHeld('Offline')
        with self.assertRaisesRegex(w.WorkerHeld, 'Offline'):
            self.run_case(lambda *args: self.fail('Started offline model'), preflight=offline)
        self.assertFalse((self.runs / 'WORKER.lock').exists())
        self.assertFalse((self.runs / 'sample-task').exists())

    def test_source_change_during_task_holds_without_overwriting_it(self):
        def changed(r, workspace, evidence, prompt, n):
            self.success(r, workspace, evidence, prompt, n)
            (self.source / 'guide.md').write_bytes(b'Other editor changed source')
            return self.answer()
        with self.assertRaisesRegex(w.WorkerHeld, 'Source changed'):
            self.run_case(changed)
        self.assertEqual((self.source / 'guide.md').read_bytes(), b'Other editor changed source')

    def test_traversal_hidden_and_absolute_paths_refused(self):
        for name in ['../x', '/x', 'C:/x', 'a\\x', '.env', 'data/private.json', 'Data/private.json', 'NODE_MODULES/x', 'a/.git/config']:
            with self.subTest(name=name), self.assertRaises(w.WorkerHeld):
                w.relative(name)

    def test_task_cannot_add_command_checker_or_extra_retries(self):
        for changes in [dict(checks=[dict(type='command', path='guide.md')]), dict(repairs=2), dict(repairs=True)]:
            saved = copy.deepcopy(self.task)
            self.task.update(changes)
            with self.assertRaises(w.WorkerHeld):
                self.run_case(lambda *args: self.fail('Invalid task ran'))
            self.task = saved

    def test_duplicate_task_keys_and_nonfinite_numbers_refused(self):
        for raw in ['{"schema":1,"schema":2}', '{"n":NaN}']:
            p = self.root / 'invalid.json'
            p.write_text(raw)
            with self.assertRaises((w.WorkerHeld, ValueError)):
                w.read_json(p)

    def test_binary_source_refused_before_preflight_or_run(self):
        (self.source / 'context.txt').write_bytes(b'\xff\xfe')
        with self.assertRaisesRegex(w.WorkerHeld, 'UTF-8 text'):
            self.run_case(lambda *args: self.fail('Binary task ran'),
                          preflight=lambda *args: self.fail('Binary input reached preflight'))
        self.assertFalse((self.runs / 'WORKER.lock').exists())

    def fake_cli(self, body):
        p = self.root / 'fake-cli.py'
        p.write_text(body, encoding='utf-8')
        guard = Path(os.environ['MESH_LOCAL_WORKER_GUARD_SOURCE']).resolve(strict=True)
        runtime = {**self.runtime, 'task_allowed_files': ['guide.md'],
                   'task_selected_files': ['guide.md', 'context.txt'],
                   'node': dict(path=sys.executable, sha256=w.sha(Path(sys.executable).read_bytes())),
                   'cli': dict(path=str(p), sha256=w.sha(p.read_bytes())),
                   'guard': dict(path=str(guard), sha256=w.sha(guard.read_bytes()))}
        workspace, evidence = self.root / 'fake-workspace', self.root / 'fake-evidence'
        workspace.mkdir(); evidence.mkdir()
        return runtime, workspace, evidence

    @unittest.skipUnless(os.name == 'nt' and os.environ.get('MESH_LOCAL_WORKER_GUARD_SOURCE'), 'Supply existing Windows guard source for process integration')
    def test_actual_guard_stops_only_owned_fake_child_on_permission_error(self):
        body = '''import json,time
print(json.dumps({'type':'tool_call','callId':'one','tool':'edit','input':{'file_path':'guide.md'}}),flush=True)
print(json.dumps({'type':'tool_result','callId':'one','status':'failed','result':'EPERM permission denied'}),flush=True)
time.sleep(15)
'''
        runtime, workspace, evidence = self.fake_cli(body)
        answer = w.call_dsh(runtime, workspace, evidence, 'Synthetic guard fixture; no model', 1)
        self.assertEqual(answer['exitCode'], 124)
        self.assertEqual(answer['stopReason'], 'tool infrastructure or permission failure')
        self.assertLess(answer['seconds'], 10)

    @unittest.skipUnless(os.name == 'nt' and os.environ.get('MESH_LOCAL_WORKER_GUARD_SOURCE'), 'Supply existing Windows guard source for process integration')
    def test_terminal_tail_event_is_checked_after_fast_child_exit(self):
        body = "import json\nprint(json.dumps({'type':'tool_call','callId':'last','tool':'pwsh','input':{}}),flush=True)\n"
        runtime, workspace, evidence = self.fake_cli(body)
        answer = w.call_dsh(runtime, workspace, evidence, 'No model', 1)
        self.assertEqual(answer['stopReason'], 'unexpected tool in file-only worker')
        self.assertEqual(answer['tools'], 1)

    @unittest.skipUnless(os.name == 'nt' and os.environ.get('MESH_LOCAL_WORKER_GUARD_SOURCE'), 'Supply existing Windows guard source for process integration')
    def test_context_write_attempt_is_flagged_even_without_final_file_change(self):
        body = "import json\nprint(json.dumps({'type':'tool_call','callId':'bad','tool':'write','input':{'file_path':'context.txt'}}),flush=True)\n"
        runtime, workspace, evidence = self.fake_cli(body)
        answer = w.call_dsh(runtime, workspace, evidence, 'No model', 1)
        self.assertEqual(answer['stopReason'], 'file access outside admitted task files')

    # --- Recorded-status observation (read-only CLI `status`) ---

    def cli_status(self, expected_sha):
        return subprocess.run([sys.executable, '-I', '-B', str(source), 'status', '--task', str(self.tp),
                               '--runtime', str(self.rp), '--runtime-sha256', expected_sha],
                              capture_output=True, text=True, timeout=10,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def assert_safe_observation(self, payload, recorded):
        self.assertEqual(payload['schema'], 'onoes-local-worker-observation/v1')
        self.assertEqual(payload['taskId'], 'sample-task')
        self.assertEqual(payload['recordedStatus'], recorded)
        self.assertEqual(payload['workerLiveness'], 'UNKNOWN')
        self.assertIs(payload['retryAuthorized'], False)
        self.assertIs(payload['automaticApply'], False)
        self.assertIs(payload['functionalTestsVerified'], False)

    def test_cli_status_absent_evidence_is_no_recorded_result_not_liveness(self):
        self.prepare()
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assert_safe_observation(payload, 'NO_RECORDED_RESULT')
        self.assertIs(payload['leasePresent'], False)
        self.assert_fixture_unchanged(snapshot)
        self.assertFalse((self.runs / 'sample-task').exists())

    def test_cli_status_observes_existing_lease_without_touching_it(self):
        self.prepare()
        lease = self.runs / 'WORKER.lock'
        lease.write_bytes(b'Synthetic existing lease; never release it.')
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assert_safe_observation(payload, 'NO_RECORDED_RESULT')
        self.assertIs(payload['leasePresent'], True)
        self.assert_fixture_unchanged(snapshot)
        self.assertEqual(lease.read_bytes(), b'Synthetic existing lease; never release it.')

    def test_cli_status_empty_or_plan_only_evidence_is_incomplete(self):
        (self.runs / 'sample-task').mkdir()
        self.prepare()
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assert_safe_observation(json.loads(result.stdout), 'INCOMPLETE')
        self.assert_fixture_unchanged(snapshot)
        (self.runs / 'sample-task').rmdir()  # Known-empty disposable slot; fresh_slot rejects a reused one.
        self.run_case(self.success)  # Now PLAN plus RESULT exist.
        (self.runs / 'sample-task/RESULT.json').unlink()
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assert_safe_observation(json.loads(result.stdout), 'INCOMPLETE')
        self.assert_fixture_unchanged(snapshot)

    def test_cli_status_reports_recorded_ready_for_review(self):
        self.run_case(self.success)
        expected = w.sha(self.rp.read_bytes())
        snapshot = self.fixture_snapshot()
        result = self.cli_status(expected)
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assert_safe_observation(payload, 'READY_FOR_REVIEW')
        self.assertIs(payload['leasePresent'], False)
        self.assertEqual(payload['modelTasks'], 1)
        self.assertEqual(payload['changedFiles'], ['guide.md'])
        self.assertEqual(payload['checks'], 'STATIC_AND_CONTENT_ONLY')
        self.assertNotIn('attempts', payload)
        self.assert_fixture_unchanged(snapshot)

    def test_cli_status_reports_recorded_checks_failed_without_failure_text(self):
        def miss(*args):
            return self.answer()
        self.run_case(miss)
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assert_safe_observation(payload, 'CHECKS_FAILED')
        self.assertEqual(payload['modelTasks'], 2)
        self.assertEqual(payload['changedFiles'], [])
        self.assertNotIn('failures', payload)
        self.assertNotIn('attempts', payload)
        self.assert_fixture_unchanged(snapshot)

    def test_cli_status_reports_recorded_held_without_echoing_reason(self):
        def stop(*args):
            return dict(exitCode=124, stopReason='tool-call limit reached', timeout=False)
        with self.assertRaises(w.WorkerHeld):
            self.run_case(stop)
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assert_safe_observation(payload, 'HELD')
        self.assertIs(payload['leasePresent'], True)
        self.assertNotIn('reason', payload)
        self.assertNotIn('errorType', payload)
        self.assertNotIn('tool-call limit reached', result.stdout)
        self.assert_fixture_unchanged(snapshot)
        self.assertTrue((self.runs / 'WORKER.lock').is_file())

    def test_cli_status_refuses_tampered_recorded_result(self):
        self.run_case(self.success)
        path = self.runs / 'sample-task/RESULT.json'
        valid = path.read_bytes()
        tamper = [
            ('wrong taskId', lambda r: r.update(taskId='other-task')),
            ('unknown status', lambda r: r.update(status='PRODUCTION_APPROVED')),
            ('traversal changedFiles', lambda r: r.update(changedFiles=['../outside.md'])),
            ('unlisted changedFiles', lambda r: r.update(changedFiles=['context.txt'])),
            ('boolean modelTasks', lambda r: r.update(modelTasks=True)),
            ('nonzero attempt exitCode', lambda r: r.update(attempts=[dict(exitCode=1, tools=2, seconds=.01, timeout=False, stopReason=None)])),
            ('attempt missing stopReason key', lambda r: r.update(
                attempts=[{k: v for k, v in a.items() if k != 'stopReason'} for a in r['attempts']])),
        ]
        for name, mutate in tamper:
            with self.subTest(tamper=name):
                path.write_bytes(valid)
                record = json.loads(valid)
                mutate(record)
                path.write_bytes(json.dumps(record).encode('utf-8'))
                snapshot = self.fixture_snapshot()
                result = self.cli_status(w.sha(self.rp.read_bytes()))
                self.assertEqual(result.returncode, 3, msg=name + ': ' + result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload['status'], 'HELD')
                self.assertIs(payload['automaticRetry'], False)
                self.assert_fixture_unchanged(snapshot)
        path.write_bytes(valid)

    def test_cli_status_refuses_tampered_plan_and_ambiguous_or_oversized_evidence(self):
        self.run_case(self.success)
        evidence = self.runs / 'sample-task'
        plan_path, result_path = evidence / 'PLAN.json', evidence / 'RESULT.json'
        valid_plan, valid_result = plan_path.read_bytes(), result_path.read_bytes()
        refusal = [
            ('plan task mismatch', lambda: self._tamper_plan(lambda p: p.update(task={**p['task'], 'instruction': 'Changed instruction.'}))),
            ('plan repairs bool mismatch', lambda: self._tamper_plan(lambda p: p.update(task={**p['task'], 'repairs': True}))),
            ('plan runtime sha mismatch', lambda: self._tamper_plan(lambda p: p.update(runtimeSha256='0' * 64))),
            ('result and held ambiguity', lambda: (evidence / 'HELD.json').write_bytes(b'{"status":"HELD"}')),
            ('oversized result metadata', lambda: result_path.write_bytes(
                json.dumps(json.loads(valid_result), indent=2).encode('utf-8') + b'\n' + b' ' * 128_000)),
            ('duplicate json keys', lambda: result_path.write_bytes(
                b'{"schema":"x","schema":"y"}')),
            ('malformed json syntax', lambda: result_path.write_bytes(b'{')),
            ('nonfinite json number', lambda: result_path.write_bytes(b'{"attempts":[NaN]}')),
            ('result without plan', lambda: plan_path.unlink()),
        ]
        for name, mutate in refusal:
            with self.subTest(refusal=name):
                plan_path.write_bytes(valid_plan)
                result_path.write_bytes(valid_result)
                (evidence / 'HELD.json').unlink(missing_ok=True)  # Leftover ambiguity must not mask this row.  # Leftover ambiguity must not mask this row.
                mutate()
                snapshot = self.fixture_snapshot()
                result = self.cli_status(w.sha(self.rp.read_bytes()))
                self.assertEqual(result.returncode, 3, msg=name + ': ' + result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload['status'], 'HELD')
                self.assertIs(payload['automaticRetry'], False)
                self.assert_fixture_unchanged(snapshot)
        plan_path.write_bytes(valid_plan)
        result_path.write_bytes(valid_result)
        (evidence / 'HELD.json').unlink(missing_ok=True)

    def _tamper_plan(self, mutate):
        plan = json.loads((self.runs / 'sample-task/PLAN.json').read_bytes())
        mutate(plan)
        (self.runs / 'sample-task/PLAN.json').write_bytes(json.dumps(plan).encode('utf-8'))

    def test_cli_status_refuses_linked_metadata_leaf_without_reading_target(self):
        if not hasattr(os, 'symlink'):
            self.skipTest('Platform cannot create symlinks')
        self.run_case(self.success)
        leaf = self.runs / 'sample-task/RESULT.json'
        original = leaf.read_bytes()
        external = self.root / 'external-target.json'
        external.write_bytes(b'{"marker":"external target must never be read or altered"}')
        try:
            leaf.unlink()
            leaf.symlink_to(external)
        except (OSError, NotImplementedError):
            leaf.write_bytes(original)
            self.skipTest('Platform refused the symlink')
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 3, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['status'], 'HELD')
        self.assert_fixture_unchanged(snapshot)
        self.assertEqual(external.read_bytes(), b'{"marker":"external target must never be read or altered"}')
        # Direct review of the same canonicalization rule even if Windows skipped the symlink.
        p = self.runs / 'sample-task'
        self.assertEqual(p.resolve(strict=True), p)
        # Read-only observation never replaces or unlinks the linked leaf.
        self.assertTrue((self.runs / 'sample-task/RESULT.json').is_symlink())

    def test_cli_status_lease_directory_is_present_without_recovery(self):
        self.prepare()
        (self.runs / 'WORKER.lock').mkdir()  # Lease path exists as a directory, not a file.
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assert_safe_observation(payload, 'NO_RECORDED_RESULT')
        self.assertIs(payload['leasePresent'], True)
        self.assertIs(payload['retryAuthorized'], False)
        self.assert_fixture_unchanged(snapshot)
        self.assertTrue((self.runs / 'WORKER.lock').is_dir())

    def test_cli_status_dangling_metadata_link_is_held_not_incomplete(self):
        if not hasattr(os, 'symlink'):
            self.skipTest('Platform cannot create symlinks')
        self.prepare()
        evidence = self.runs / 'sample-task'
        evidence.mkdir()
        (evidence / 'PLAN.json').write_bytes(json.dumps(
            dict(task=self.task, runtimeSha256=w.sha(self.rp.read_bytes()),
                 originalHashes={}, sourceChanged=False)).encode('utf-8'))
        dangling = evidence / 'RESULT.json'
        try:
            dangling.symlink_to(self.root / 'never-created-target.json')
        except (OSError, NotImplementedError):
            self.skipTest('Platform refused the symlink')
        snapshot = self.fixture_snapshot()
        result = self.cli_status(w.sha(self.rp.read_bytes()))
        self.assertEqual(result.returncode, 3, msg=result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['status'], 'HELD')
        self.assertIs(payload['automaticRetry'], False)
        self.assert_fixture_unchanged(snapshot)
        self.assertTrue(dangling.is_symlink())  # Observation preserved the link.


    def test_cli_status_refuses_result_superseded_by_later_attempt_evidence(self):
        self.run_case(self.success)
        evidence = self.runs / 'sample-task'
        for filename in ('attempt-2-owner.json', 'attempt-2-result.json',
                         'attempt-2.jsonl', 'attempt-3-owner.json'):
            with self.subTest(later=filename):
                leaf = evidence / filename
                leaf.write_bytes(b'Synthetic later attempt metadata; do not parse or execute.')
                snapshot = self.fixture_snapshot()
                result = self.cli_status(w.sha(self.rp.read_bytes()))
                self.assertEqual(result.returncode, 3, msg=result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload['status'], 'HELD')
                self.assertIs(payload['automaticRetry'], False)
                self.assertIn('predates later attempt', payload['reason'])
                self.assert_fixture_unchanged(snapshot)
                leaf.unlink()  # Reset this disposable fixture only, between observations.


if __name__ == '__main__':
    unittest.main(verbosity=2)
