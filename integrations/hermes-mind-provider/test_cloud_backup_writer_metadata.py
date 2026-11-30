"""Offline writer-gate metadata OBSERVATION checks. Mocks only.

Unit-mocked behaviour, never live acceptance: no real child, SDK, store, key,
custody or network call and no live process-liveness query. The observer is
never an authoritative quiescence proof and never replaces the core native
writer_gate.
"""
import hashlib,json,sys,types,unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import cloud_phase_runner as runner

SECRET='SECRETMARKER-attempt-path-must-never-appear'
PROFILE_HASH='a'*64
RUN_ID='run:2026-11-26_01'


def _sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _receipts(root,*,ready_state='stopped',ready_pid=None,profile_hash=PROFILE_HASH,
        attempt_hash=PROFILE_HASH,run_id=RUN_ID,attempt_run_id=None,pid=4242,
        attempt_pid=None,ticks=1000,attempt_ticks=None,store='store-7',environment='home-lab'):
    """Write two synthetic owned receipts under a canonical temp root."""
    attempt=dict(schema=runner.BACKUP_WRITER_GATE_ATTEMPT_SCHEMA,state='started',
        profileSha256=attempt_hash,runId=attempt_run_id or run_id,pid=attempt_pid or pid,
        creationTicks=attempt_ticks or ticks)
    ready=dict(schema=runner.BACKUP_WRITER_GATE_READY_SCHEMA,state=ready_state,
        profileSha256=profile_hash,runId=run_id,pid=pid if ready_pid is None else ready_pid,
        creationTicks=ticks,storeId=store,environment=environment,scopeId='project/onoes-mind/shared')
    attempt_path=root/'writer'/'attempt.json';ready_path=root/'writer'/'ready.json'
    for path,document in ((attempt_path,attempt),(ready_path,ready)):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(json.dumps(document,sort_keys=True).encode())
    return attempt_path,ready_path


def _body(root,attempt_path,ready_path,*,gate=None,store='store-7',environment='home-lab'):
    # A negative gate test must build the body and then ASSIGN body['writerGate']
    # explicitly; this default keeps a good gate so None-assignment tests stay real.
    if gate is None:
        gate={'kind':'stopped','attemptPath':str(attempt_path),'readyPath':str(ready_path),
            'profileSha256':PROFILE_HASH}
    return dict(writerGate=gate,archiveCredentialMode='windows-local',
        binding=dict(store_id=store,environment=environment),
        secretMarker=SECRET,attemptPath=str(root/'writer'/'absent-attempt.json'),
        resultPath=str(root/'writer'/'absent-result.json'))


def _fake_store(qualifier):
    """Install a fake onoes_mind.enrollment_store with an injected qualifier."""
    module=types.ModuleType('onoes_mind.enrollment_store')
    module.qualify_private_storage=qualifier
    package=types.ModuleType('onoes_mind');package.enrollment_store=module
    saved={name:sys.modules.get(name) for name in ('onoes_mind','onoes_mind.enrollment_store')}
    sys.modules['onoes_mind']=package;sys.modules['onoes_mind.enrollment_store']=module
    def restore():
        for name,existing in saved.items():
            if existing is None:sys.modules.pop(name,None)
            else:sys.modules[name]=existing
    return restore


class GateUnit(unittest.TestCase):
    def setUp(self):
        self.addCleanup(_fake_store(lambda path,**kw:Path(path)))

    """__enter__ on TemporaryDirectory yields a STRING: canonicalize with Path().resolve()."""

    @contextmanager
    def temp(self):
        holder=TemporaryDirectory();self.addCleanup(holder.cleanup)
        try:yield Path(holder.name).resolve()
        finally:pass

    def test_format_valid_but_different_ids_pids_ticks(self):
        # Differing but individually valid values: format-valid True, same False.
        with self.temp() as root:
            _receipts(root,attempt_run_id='run:2026-11-26_02')
            first=runner.backup_writer_gate_metadata(
                _body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json'))
        with self.temp() as root:
            _receipts(root,ready_pid=9999)
            second=runner.backup_writer_gate_metadata(
                _body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json'))
        with self.temp() as root:
            _receipts(root,attempt_ticks=2000)
            third=runner.backup_writer_gate_metadata(
                _body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json'))
        self.assertIs(first['runIdValid'],True);self.assertIs(first['sameRunId'],False)
        self.assertIs(second['pidValid'],True);self.assertIs(second['samePid'],False)
        self.assertIs(third['creationTicksValid'],True);self.assertIs(third['sameCreationTicks'],False)
        for snapshot in (first,second,third):
            self.assertIs(snapshot['captureComplete'],True)
            self.assertIs(snapshot['privateFilesQualified'],True)
            self.assertIs(snapshot['authoritativeQuiescenceProof'],False)

    def test_bad_values_are_format_invalid(self):
        # ready pid True (bool) and ready ticks vs differing attempt ticks:
        # both format-valid AND equality flags must be False.
        with self.temp() as root:
            _receipts(root,ready_pid=True,pid=1,attempt_pid=1)
            first=runner.backup_writer_gate_metadata(
                _body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json'))
        with self.temp() as root:
            _, ready = _receipts(root,ticks=1,attempt_ticks=1)
            payload=json.loads(ready.read_bytes());payload['creationTicks']=True
            ready.write_bytes(json.dumps(payload).encode())
            second=runner.backup_writer_gate_metadata(
                _body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json'))
        self.assertIs(first['pidValid'],False);self.assertIs(first['samePid'],False)
        self.assertIs(second['creationTicksValid'],False)
        self.assertIs(second['sameCreationTicks'],False)
        for snapshot in (first,second):
            self.assertIs(snapshot['captureComplete'],True)
            self.assertIs(snapshot['authoritativeQuiescenceProof'],False)

    def test_receipt_hashes_agree_but_differ_from_gate(self):
        # Both receipts 'b'*64 while the gate demands 'a'*64:
        # sameProfileHash True, expectedProfileHash False.
        with self.temp() as root:
            _receipts(root,profile_hash='b'*64,attempt_hash='b'*64)
            snapshot=runner.backup_writer_gate_metadata(
                _body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json'))
        self.assertIs(snapshot['sameProfileHash'],True)
        self.assertIs(snapshot['expectedProfileHash'],False)
        self.assertIs(snapshot['captureComplete'],True)
        self.assertNotIn('b'*64,json.dumps(snapshot,sort_keys=True))

    def test_malformed_attempt_keeps_ready_read_but_not_qualified(self):
        # A malformed document means privateFilesQualified False (BOTH reads must
        # successfully yield metadata dicts), while the good side still reads.
        good=json.dumps(dict(schema=runner.BACKUP_WRITER_GATE_READY_SCHEMA,state='stopped',
            profileSha256=PROFILE_HASH,runId=RUN_ID,pid=4242,creationTicks=1000,
            storeId='store-7',environment='home-lab',scopeId='project/onoes-mind/shared'),
            sort_keys=True).encode()
        cases=[b'',b'not json at all',b'[1,2,3]',b'\xff\xfe not utf8',
            ('{"schema": "x", "schema": "y"}').encode(),
            b'x'*(runner.BACKUP_WRITER_GATE_RECEIPT_MAX_BYTES+1)]
        self.addCleanup(_fake_store(lambda path,**kw:Path(path)))
        for index,payload in enumerate(cases):
            with self.subTest(case=index),self.temp() as root:
                attempt_path=root/'writer'/'attempt.json';ready_path=root/'writer'/'ready.json'
                attempt_path.parent.mkdir(parents=True,exist_ok=True)
                attempt_path.write_bytes(payload);ready_path.write_bytes(good)
                snapshot=runner.backup_writer_gate_metadata(_body(root,attempt_path,ready_path))
                self.assertIs(snapshot['captureComplete'],False)
                self.assertIs(snapshot['attemptRead'],False)
                self.assertIs(snapshot['readyRead'],True)
                self.assertIs(snapshot['privateFilesQualified'],False)
                self.assertIs(snapshot['attemptSchemaValid'],False)
                self.assertIs(snapshot['authoritativeQuiescenceProof'],False)
                self.assertEqual(set(snapshot),set(runner.BACKUP_WRITER_GATE_KEYS))
                for name in runner.BACKUP_WRITER_GATE_CHECKS:self.assertIs(type(snapshot[name]),bool)
                self.assertNotIn('SECRETMARKER',json.dumps(snapshot,sort_keys=True))

    def test_negative_gates_shape_false_capture_false(self):
        # A valid-shape gate whose receipt paths are NOT canonical proves the
        # read gate really keys on gateShapeValid, not on the path check.
        self.addCleanup(_fake_store(lambda path,**kw:Path(path)))
        with self.temp() as root:
            _receipts(root)
            gate={'kind':'stopped','attemptPath':'relative/attempt.json',
                'readyPath':'relative/ready.json','profileSha256':PROFILE_HASH}
            body=_body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json')
            body['writerGate']=gate
            snapshot=runner.backup_writer_gate_metadata(body)
            self.assertIs(snapshot['gateShapeValid'],True)
            self.assertIs(snapshot['receiptPathsCanonical'],False)
            self.assertIs(snapshot['captureComplete'],False)
            self.assertIs(snapshot['privateFilesQualified'],False)
            self.assertIs(snapshot['attemptRead'],False)
            self.assertIs(snapshot['readyRead'],False)
            self.assertIs(snapshot['stoppedKind'],True)
            self.assertIs(snapshot['profileHashValid'],True)
            self.assertIs(snapshot['authoritativeQuiescenceProof'],False)
        gates=[
            'not-a-dict',
            {'kind':'running','attemptPath':str(root/'writer'/'attempt.json'),
                'readyPath':str(root/'writer'/'ready.json'),'profileSha256':PROFILE_HASH},
            {'kind':'stopped','attemptPath':str(root/'writer'/'attempt.json'),
                'readyPath':str(root/'writer'/'ready.json'),'profileSha256':'ZZ'},
            {'kind':'stopped','attemptPath':str(root/'writer'/'attempt.json'),
                'readyPath':str(root/'writer'/'attempt.json'),'profileSha256':PROFILE_HASH},
            {'kind':'stopped','attemptPath':str(root/'writer'/'attempt.json'),
                'readyPath':str(root/'writer'/'ready.json'),'profileSha256':PROFILE_HASH,'extra':1},
            None,
        ]
        for index,gate in enumerate(gates):
            with self.subTest(case=index):
                body=_body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json')
                body['writerGate']=gate  # explicit assignment, never rely on the default
                snapshot=runner.backup_writer_gate_metadata(body)
                self.assertIs(snapshot['gateShapeValid'],index==3)
                self.assertIs(snapshot['receiptPathsCanonical'],False)
                self.assertIs(snapshot['captureComplete'],False)
                self.assertIs(snapshot['privateFilesQualified'],False)
                self.assertIs(snapshot['authoritativeQuiescenceProof'],False)
                self.assertEqual(set(snapshot),set(runner.BACKUP_WRITER_GATE_KEYS))

    def test_body_never_mutated_and_hostile_str_qualifier_never_leaks(self):
        self.addCleanup(_fake_store(lambda path,**kw:Path(path)))
        with self.temp() as root:
            _receipts(root)
            body=_body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json')
            before=json.dumps(body,sort_keys=True)
            snapshot=runner.backup_writer_gate_metadata(body)
            self.assertEqual(json.dumps(body,sort_keys=True),before)
            dumped=json.dumps(snapshot,sort_keys=True)
        self.assertIs(snapshot['captureComplete'],True)
        self.assertIs(snapshot['authoritativeQuiescenceProof'],False)
        for leak in (SECRET,str(root/'writer'/'attempt.json'),str(root),PROFILE_HASH,RUN_ID,
                'store-7','home-lab'):
            self.assertNotIn(leak,dumped)
        # Hostile __str__ raises if ever evaluated; the snapshot must stay clean.
        class Hostile(Exception):
            def __str__(self):raise AssertionError('exception message must never be evaluated')
        self.addCleanup(_fake_store(lambda path,**kw:(_ for _ in ()).throw(Hostile())))
        with self.temp() as root:
            _receipts(root)
            snapshot=runner.backup_writer_gate_metadata(
                _body(root,root/'writer'/'attempt.json',root/'writer'/'ready.json'))
        self.assertIs(snapshot['captureComplete'],False)
        self.assertIs(snapshot['privateFilesQualified'],False)
        self.assertIs(snapshot['attemptRead'],False)
        self.assertIs(snapshot['readyRead'],False)
        dumped=json.dumps(snapshot,sort_keys=True)
        self.assertNotIn('SECRET-MARKER',dumped)
        self.assertNotIn('/private/path',dumped)
        # Fixed key names legitimately contain "private"; only the concrete
        # private path marker is forbidden, never the generic word.

    def test_non_dict_bodies_fall_back_to_fixed_flags(self):
        self.addCleanup(_fake_store(lambda path,**kw:Path(path)))
        for index,bad in enumerate((None,'string',42,[1],object())):
            with self.subTest(case=index):
                snapshot=runner.backup_writer_gate_metadata(bad)
                self.assertIs(snapshot['captureComplete'],False)
                self.assertIs(snapshot['gateShapeValid'],False)
                self.assertIs(snapshot['authoritativeQuiescenceProof'],False)
                self.assertEqual(set(snapshot),set(runner.BACKUP_WRITER_GATE_KEYS))
                for name in runner.BACKUP_WRITER_GATE_CHECKS:self.assertIs(type(snapshot[name]),bool)


class BackupWiring(unittest.TestCase):
    """Mocked NativePhases.backup unit wiring; NOT live acceptance."""

    def setUp(self):
        self.holder=TemporaryDirectory();self.addCleanup(self.holder.cleanup)
        self.root=Path(self.holder.name).resolve()
        self.evidence=self.root/'evidence';self.evidence.mkdir()
        self.writer=self.root/'writer'
        plan=self.root/'plan.json';entry=self.root/'project_backup_entry.py'
        approval=self.root/'approval.json';python=Path(sys.executable)
        for path in (plan,entry,approval):path.write_bytes(b'{}')
        self.attempt_path,self.ready_path=_receipts(self.writer)
        profile=self.root/'profile.json'
        self.body=dict(archiveCredentialMode='windows-local',
            resultPath=str(self.writer/'absent-result.json'),
            attemptPath=str(self.writer/'absent-attempt.json'),
            encryptedBackup=str(self.root/'archive.tar'),
            binding=dict(store_id='store-7',environment='home-lab'),secretMarker=SECRET,
            writerGate={'kind':'stopped','attemptPath':str(self.attempt_path),
                'readyPath':str(self.ready_path),'profileSha256':PROFILE_HASH})
        profile.write_bytes(json.dumps(self.body,sort_keys=True).encode())
        self.plan=dict(schema='onoes-cloud-install-window/v1',agentId='cyony',
            readerPrincipal='context-cyony',sharedProject='onoes-mesh',modelCalls=0,
            maintenanceTask='ONOes Mesh Workroom Recovery',python=str(python),
            pythonSha256=_sha(python),
            backups=dict(before=dict(entryPath=str(entry),entrySha256=_sha(entry),
                profilePath=str(profile),profileSha256=_sha(profile),approvalPath=str(approval),
                approvalSha256=_sha(approval),resultPath=self.body['resultPath'])))
        # Canonical root plus cleanup must be in place BEFORE the mocked transport.
        self.addCleanup(_fake_store(lambda path,**kw:Path(path)))

    def _run_backup(self,failure,save_side_effect=None):
        phases=object.__new__(runner.NativePhases)
        phases.plan=self.plan;phases.evidence=self.evidence;phases.renewal=False
        saved={}
        def record_save(path,value):
            if save_side_effect is not None:save_side_effect(Path(path).name)
            saved[Path(path).name]=value
        with mock.patch.object(runner,'save',record_save),mock.patch.object(runner,'execute_once',
                side_effect=failure) as transport:
            raised=[]
            try:phases.backup('before',label='phase-backup')
            except BaseException as error:raised.append(error)
        return saved,transport,raised

    def test_failure_writes_both_snapshots_and_reraises_same_exception(self):
        failure=runner.PhaseTransportHeld('native backup failed')
        saved,transport,raised=self._run_backup(failure)
        self.assertEqual(len(raised),1);self.assertIs(raised[0],failure)
        before=saved.get('phase-backup-WRITER-GATE-BEFORE.json')
        after=saved.get('phase-backup-WRITER-GATE-FAILED.json')
        self.assertIsNotNone(before);self.assertIsNotNone(after)
        for snapshot in (before,after):
            self.assertEqual(set(snapshot),set(runner.BACKUP_WRITER_GATE_KEYS))
            self.assertIs(snapshot['authoritativeQuiescenceProof'],False)
            self.assertIs(snapshot['captureComplete'],True)
            self.assertNotIn('SECRETMARKER',json.dumps(snapshot,sort_keys=True))
        self.assertEqual(transport.call_count,1)

    def test_post_failure_logging_fault_never_masks_original(self):
        failure=runner.PhaseTransportHeld('native backup failed')
        def fault(name):
            if name.endswith('-WRITER-GATE-FAILED.json'):raise OSError('journal unavailable')
        saved,transport,raised=self._run_backup(failure,save_side_effect=fault)
        self.assertEqual(len(raised),1);self.assertIs(raised[0],failure)
        self.assertIsNotNone(saved.get('phase-backup-WRITER-GATE-BEFORE.json'))

    def test_keyboard_interrupt_propagates_with_before_only(self):
        saved,transport,raised=self._run_backup(KeyboardInterrupt())
        self.assertEqual(len(raised),1);self.assertIsInstance(raised[0],KeyboardInterrupt)
        self.assertIsNotNone(saved.get('phase-backup-WRITER-GATE-BEFORE.json'))
        self.assertIsNone(saved.get('phase-backup-WRITER-GATE-FAILED.json'))

    def test_mocked_success_then_bad_archive_hash_rejects(self):
        phases=object.__new__(runner.NativePhases)
        phases.plan=self.plan;phases.evidence=self.evidence;phases.renewal=False
        archive=Path(self.body['encryptedBackup']);result_path=Path(self.body['resultPath'])
        saved={}
        def execute_result(*args,**kwargs):
            archive.write_bytes(b'archive-bytes')
            value=dict(profileSha256=self.plan['backups']['before']['profileSha256'],
                status='backup_complete_inactive',archiveRehearsal='PASS',
                archive=str(archive),archiveSha256=_sha(archive),serviceStarted=False)
            result_path.parent.mkdir(parents=True,exist_ok=True)
            result_path.write_bytes(json.dumps(value).encode())
        def record(path,value):saved[Path(path).name]=dict(value)
        with mock.patch.object(runner,'save',record),mock.patch.object(runner,'execute_once',side_effect=execute_result) as transport:
            value=phases.backup('before',label='phase-backup')
        self.assertEqual(value['archiveSha256'],_sha(archive))
        self.assertEqual(transport.call_count,1)
        self.assertIs(saved['phase-backup-WRITER-GATE-BEFORE.json']['captureComplete'],True)
        self.assertIs(saved['phase-backup-WRITER-GATE-BEFORE.json']['authoritativeQuiescenceProof'],False)
        self.assertNotIn('phase-backup-WRITER-GATE-FAILED.json',saved)
        result_path.unlink();archive.unlink();saved.clear()
        def bad_result(*args,**kwargs):
            execute_result()
            value=json.loads(result_path.read_bytes());value['archiveSha256']='0'*64
            result_path.write_bytes(json.dumps(value).encode())
        with mock.patch.object(runner,'save',record),mock.patch.object(runner,'execute_once',side_effect=bad_result) as transport:
            with self.assertRaises(runner.PhaseTransportHeld):phases.backup('before',label='phase-backup')
        self.assertEqual(transport.call_count,1)


if __name__=='__main__':unittest.main()
