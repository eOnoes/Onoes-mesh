"""Offline backup-only sanitized failure parser checks; mocks only, no real child/SDK/store calls."""
import importlib,sys,types,unittest
from pathlib import Path
from unittest import mock

import cloud_phase_runner as runner

LINE=('{"errorType": "BackupHeld", "frames": [{"file": "project_backup_entry.py", "function": '
    '"<module>", "line": 333}, {"file": "project_backup_entry.py", "function": "main", "line": 316}], '
    '"privateStdioExcluded": true, "schema": "onoes-mind-backup-failure/v1"}')
GOOD=(b'Backup did not complete. Keep this window and its artifacts for Nims.\n'+LINE.encode()+b'\n')
LEGACY=('{"errorType": "OwnerHeld", "frames": [{"file": "cloud_owner_entry.py", "function": "require", '
    '"line": 9}], "messagesAndLocalsExcluded": true}').encode()

def _backup_json(**over):
    body=dict(schema='onoes-mind-backup-failure/v1',errorType='BackupHeld',privateStdioExcluded=True,
        frames=[dict(file='project_backup_entry.py',function='main',line=316)])
    body.update(over)
    import json
    return json.dumps(body,sort_keys=True).encode()


class Parser(unittest.TestCase):
    def test_positives(self):
        self.assertEqual(runner.parse_backup_failure_metadata(GOOD)['errorType'],'BackupHeld')
        self.assertEqual(len(runner.parse_backup_failure_metadata(GOOD)['frames']),2)
        self.assertEqual(runner.parse_backup_failure_metadata(_backup_json())['schema'],'onoes-mind-backup-failure/v1')

    def _rejects(self,cases):
        # subTest keeps the case index so a failure names the case, never dumps raw payloads.
        for index,raw in enumerate(cases):
            with self.subTest(case=index):self.assertIsNone(runner.parse_backup_failure_metadata(raw))

    def test_negatives(self):
        duplicate=('{"schema": "onoes-mind-backup-failure/v1", "schema": "onoes-mind-backup-failure/v1", '
            '"errorType": "BackupHeld", "privateStdioExcluded": true, "frames": [{"file": '
            '"project_backup_entry.py", "function": "main", "line": 1}]}')
        unknown=dict(foo='bar')
        self._rejects([
            b'',b'Backup did not complete. Do not rerun.\n',                        # prose only
            GOOD+GOOD,                                                             # two object lines
            duplicate.encode(),                                                    # duplicate keys
            _backup_json(foo=1),                                                   # unknown field
            _backup_json(schema='onoes-mind-backup-failure/v2'),                   # wrong schema
            _backup_json(errorType='OwnerHeld'),                                   # wrong error name
            _backup_json(privateStdioExcluded=False),                              # privacy flag not True
            _backup_json(frames=[]),_backup_json(frames=None),                     # frames bounds/type
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=True)]),
            _backup_json(frames=[dict(file='cloud_owner_entry.py',function='main',line=9)]),
            _backup_json(frames=[dict(file='project_backup_entry.py',function='evil',line=9)]),
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=0)]),
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=1000001)]),
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=1,extra=1)]),
            b'\xff\xfe not utf8',                                                  # strict UTF-8
            b'x'*(8193),                                                           # byte bound
        ])

    def test_ambiguous_object_lines_reject_whole_parse(self):
        # A line STARTING with '{' is object-looking even without closing '}':
        # malformed/incomplete object lines reject the whole parse instead of
        # being skipped as prose while another metadata line is accepted.
        second=('{"schema": "onoes-mind-backup-failure/v1", "errorType": "BackupHeld", '
            '"privateStdioExcluded": true, "schema2": "x", "frames": [{"file": '
            '"project_backup_entry.py", "function": "main", "line": 2}]}')
        self._rejects([
            GOOD+b'\n{broken',                                                     # trailing malformed object line
            b'{broken\n'+GOOD,                                                     # leading malformed object line
            GOOD+b'\n'+second.encode(),                                            # two valid-looking objects
            b'{',b'{\n',                                                           # incomplete object only
        ])

    def test_input_and_line_boundaries(self):
        for index,raw in enumerate([None,'',LINE,42,b'x',['x'],{'x':1}]):
            with self.subTest(case=index):self.assertIsNone(runner.parse_backup_failure_metadata(raw))

    def test_frame_and_line_rejections(self):
        frame=dict(file='project_backup_entry.py',function='main',line=316)
        cases=[
            _backup_json(frames=[frame]*13),                                       # 13 frames over the ceiling
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main')]),      # missing line
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=1.5)]),  # float line
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line='9')]),  # string line
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=-1)]),   # negative line
            _backup_json(frames=[dict(file='C:/abs/project_backup_entry.py',function='main',line=9)]),   # abs path
            _backup_json(frames=[dict(file='sub/project_backup_entry.py',function='main',line=9)]),      # mixed path
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=9,extra=1)]),  # unknown field
            _backup_json(frames=[dict(file='project_backup_entry.py',function='main',line=9,missing=None)]),
        ]
        self._rejects(cases)


class ExecuteOnce(unittest.TestCase):
    def _fake_store(self):
        module=types.ModuleType('onoes_mind.enrollment_store')
        module.qualify_private_storage=lambda path,**kw:path
        package=types.ModuleType('onoes_mind');package.enrollment_store=module
        saved={n:sys.modules.get(n) for n in ('onoes_mind','onoes_mind.enrollment_store')}
        sys.modules['onoes_mind']=package;sys.modules['onoes_mind.enrollment_store']=module
        def restore():
            for name,module in saved.items():
                if module is None:sys.modules.pop(name,None)
                else:sys.modules[name]=module
        self.addCleanup(restore)

    def _run(self,stderr,*,flag=None):
        child=types.SimpleNamespace(returncode=1,stdout=b'',stderr=stderr)
        self._fake_store()
        saved=[]
        def capture(path,value):saved.append((Path(path).name,dict(value)))
        with mock.patch.object(runner.subprocess,'run',return_value=child),mock.patch.object(runner,'save',capture):
            kwargs=dict(backup_metadata=flag) if flag is not None else {}
            with self.assertRaises(runner.PhaseTransportHeld):
                runner.execute_once(['python','entry.py'],evidence='ev',label='phase-x',**kwargs)
        results=[v for n,v in saved if n.endswith('-TRANSPORT-RESULT.json')]
        self.assertEqual(len(results),1)
        return results[0]

    def test_dispatch(self):
        self.assertIn('failureMetadata',self._run(GOOD,flag=True))
        self.assertNotIn('failureMetadata',self._run(GOOD,flag=False))
        self.assertNotIn('failureMetadata',self._run(GOOD))                    # default stays legacy
        self.assertIn('failureMetadata',self._run(LEGACY))                     # legacy default unchanged
        self.assertNotIn('failureMetadata',self._run(LEGACY,flag=True))        # scoped to backup parser

    def test_backup_flag_keeps_only_clean_metadata(self):
        # Secret-looking ordinary prose precedes valid backup metadata: the saved
        # summary keeps ONLY the clean fixed metadata plus the existing hash/size
        # fields; the private prose never appears in the saved summary.
        prose=(b'password=hunter2 token=sk-abc /private/locals/receipt.txt\n'+GOOD)
        summary=self._run(prose,flag=True)
        metadata=summary['failureMetadata']
        self.assertEqual(set(metadata),{'schema','errorType','privateStdioExcluded','frames'})
        self.assertEqual(metadata['schema'],'onoes-mind-backup-failure/v1')
        self.assertEqual(metadata['errorType'],'BackupHeld')
        self.assertEqual(metadata['privateStdioExcluded'],True)
        self.assertEqual(len(metadata['frames']),2)
        self.assertEqual({'exitCode','stdoutBytes','stderrBytes','stdoutSha256','stderrSha256','privateStdioExcluded'},
            set(summary)-{'failureMetadata'})
        self.assertEqual(summary['stderrBytes'],len(prose))
        self.assertEqual(summary['stderrSha256'],__import__('hashlib').sha256(prose).hexdigest())
        dumped=repr(summary)
        for secret in (b'hunter2',b'sk-abc',b'/private/locals'):
            self.assertNotIn(secret.decode(),dumped)
        # Default False never accepts the backup shape.
        self.assertNotIn('failureMetadata',self._run(prose))

    def test_invalid_flag_rejected_before_child(self):
        self._fake_store()
        with mock.patch.object(runner.subprocess,'run') as run:
            for bad in ('True',1,None):
                with self.assertRaises(runner.PhaseTransportHeld):
                    runner.execute_once(['python','entry.py'],evidence='ev',label='phase-x',backup_metadata=bad)
            run.assert_not_called()


if __name__=='__main__':unittest.main()
