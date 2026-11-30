"""Native synthetic qualification of the candidate entry against the selected OLD helper family.

Runs the actual candidate project_backup_entry.py as a child process (never in-process mock success)
against the exact operational helper family named by MIND_BACKUP_RECOVERY_SOURCE, with the existing
SDK in place. Synthetic fixture data only; no live store, permissions, service or SDK/model copies.
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_project_backup_entry as fixture_module

RECOVERY_SOURCE_ENV='MIND_BACKUP_RECOVERY_SOURCE'
CANDIDATE_ENTRY_ENV='MIND_BACKUP_CANDIDATE_ENTRY'
GENERIC_FAILURE='Backup did not complete.'


@unittest.skipUnless(os.name=='nt' and os.environ.get(RECOVERY_SOURCE_ENV) and
    os.environ.get(CANDIDATE_ENTRY_ENV),'explicit opt-in native qualification: requires Windows and both '
    +RECOVERY_SOURCE_ENV+' and '+CANDIDATE_ENTRY_ENV)
class CandidateNativeRecoveryTests(unittest.TestCase):
    """Three focused native tests; the borrowed fixture method is never collected or called."""

    def setUp(self):
        self.fixture=fixture_module.BackupWindowTests(
            methodName='test_windows_local_archive_reopens_without_a_password_prompt')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f=self.fixture
        self.root=self.f.root
        self.old_entry=Path(fixture_module.window.__file__).resolve()
        selected_source=os.environ.get(RECOVERY_SOURCE_ENV)
        self.assertTrue(selected_source,'the runner must set '+RECOVERY_SOURCE_ENV)
        self.old_family=Path(selected_source).resolve()
        self.assertEqual(self.old_entry.parent,self.old_family,
            'the loaded helper family must be the selected recovery source')
        selected_candidate=os.environ.get(CANDIDATE_ENTRY_ENV)
        self.assertTrue(selected_candidate,'the runner must set '+CANDIDATE_ENTRY_ENV)
        self.candidate_entry=Path(selected_candidate).resolve()
        self.assertTrue(self.candidate_entry.is_file() and self.candidate_entry.name=='project_backup_entry.py')
        self.assertNotEqual(self.candidate_entry,self.old_entry)
        self.candidate=self._load_candidate()
        self.assertEqual(Path(self.candidate.__file__).resolve(),self.candidate_entry)
        self.assertIs(sys.modules.get('project_backup_entry'),fixture_module.window,
            'the candidate must load under a unique name without replacing the loaded old entry')

        self.f.value['recoverySource']=str(self.old_family)
        self.f.value['archiveCredentialMode']=self.candidate.WINDOWS_LOCAL
        self.f.value['sourceHashes']={str(n):self.candidate.digest(n)
            for n in self.candidate.source_paths(self.f.value['runtime'],recovery_source=str(self.old_family))}
        self.f.write()
        self.profile=str(self.f.profile)
        self.sha=self.f.sha
        self.approval=str(self.f.approval)
        self.result_path=Path(self.f.value['resultPath'])
        self.attempt_path=Path(self.f.value['attemptPath'])
        self.custody=self.result_path.with_suffix('.archive.dpapi')

    def _load_candidate(self):
        name='mind_candidate_backup_entry_under_test'
        spec=importlib.util.spec_from_file_location(name,self.candidate_entry)
        module=importlib.util.module_from_spec(spec)
        sys.modules[name]=module
        spec.loader.exec_module(module)
        return module

    def _run(self,*flags):
        return subprocess.run([sys.executable,'-I','-B',str(self.candidate_entry),'--profile',self.profile,
            '--sha',self.sha,*flags],stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=180,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

    def _assert_no_backup_attempt(self):
        self.assertFalse(self.attempt_path.exists(),'no attempt receipt may be created')
        self.assertFalse(self.result_path.exists())
        self.assertFalse(self.custody.exists(),'no DPAPI custody may be created')
        self.assertFalse(Path(self.f.value['encryptedBackup']).exists(),'no archive may be created')
        for name in ('sourceDirectory','stagingDirectory','rehearsalDirectory'):
            folder=Path(self.f.value[name])
            self.assertEqual(sorted(n.name for n in folder.iterdir()),[])

    def _assert_safe_rejection(self,child,function=None):
        self.assertIn(GENERIC_FAILURE,child.stderr)
        metadata_lines=[n for n in child.stderr.splitlines() if n.startswith('{')]
        self.assertTrue(metadata_lines,'the rejection must carry its own sanitized failure metadata')
        metadata=json.loads(metadata_lines[-1])
        self.assertEqual(metadata['schema'],self.candidate.FAILURE_SCHEMA)
        self.assertEqual(metadata['errorType'],self.candidate.FAILURE_ERROR_TYPE)
        self.assertTrue(metadata['privateStdioExcluded'])
        self.assertTrue(metadata['frames'])
        for frame in metadata['frames']:
            self.assertEqual(frame['file'],self.candidate.FAILURE_OWN_FILE)
            self.assertTrue(type(frame['line']) is int and frame['line']>0)
        if function is not None:
            self.assertIn(function,{frame['function'] for frame in metadata['frames']})
        combined=child.stdout+child.stderr
        for supplied in (str(self.old_family),str(self.candidate_entry),self.profile,self.approval,self.sha):
            self.assertNotIn(supplied,combined,'rejection must not echo selected paths or supplied values')

    def test_selected_family_backup_and_later_archive_readback(self):
        from checkpointed_ledger_candidate import CheckpointedLedgerCandidate
        from persistent_authority import AuthorityBinding,PersistentAuthorityCandidate
        from project_events_candidate import EventBinding,ProjectEventsCandidate
        from test_project_events_candidate import event
        f=self.f.fixture
        authority=PersistentAuthorityCandidate(
            AuthorityBinding(**json.loads(Path(self.f.value['authorityBindingPath']).read_text())))
        ledger=CheckpointedLedgerCandidate(f.database,f.history,authority,store_id=self.f.store,
            environment=f.environment,**self.f.keys)
        try:
            writer=ProjectEventsCandidate(ledger,EventBinding(**self.f.value['binding']));writer.initialize()
            writer.register_project('project-A','Synthetic recovery-window project')
            token=writer.enroll(['project-A']);writer.submit(token,event())
        finally:
            ledger.close()
        key_before=f.key_package.read_bytes()
        pins={Path(n) for n in self.f.value['sourceHashes']}
        self.assertIn(self.candidate_entry,pins,'the actual candidate entry must be pinned')
        self.assertNotIn(self.old_entry,pins,'the unused old entry must not be pinned')
        run=self._run('--approval',self.approval,'--run')
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        self.assertIn('No password entry is needed.',run.stdout)
        self.assertNotIn('Enter your saved archive password',run.stdout)
        self.assertNotIn(getattr(self.f,'password',''),run.stdout+run.stderr)
        self.assertNotIn(token,run.stdout+run.stderr)
        result=json.loads(self.result_path.read_text())
        self.assertEqual(result['status'],'backup_complete_inactive')
        self.assertEqual(result['archiveRehearsal'],'PASS')
        self.assertEqual(result['projectReceiptCount'],1)
        self.assertEqual(result['archiveCredentialMode'],self.candidate.WINDOWS_LOCAL)
        self.assertFalse(result['newKeysCreated']);self.assertFalse(result['newCredentialsCreated'])
        self.assertFalse(result['serviceStarted'])
        self.assertNotIn('newKeys',result);self.assertNotIn('newCredentials',result);self.assertNotIn('service',result)
        self.assertEqual(f.key_package.read_bytes(),key_before,'existing wrapped keys must stay byte-identical')
        self.assertTrue(self.custody.is_file())
        sealed=self.custody.read_bytes()
        original_result=self.result_path.read_bytes();original_attempt=self.attempt_path.read_bytes()
        replay=self._run('--approval',self.approval,'--run')
        self.assertNotEqual(replay.returncode,0,'replaying the exact completed window must be denied')
        self.assertIn(GENERIC_FAILURE,replay.stderr)
        self.assertEqual(self.result_path.read_bytes(),original_result,'the original result must be unchanged')
        self.assertEqual(self.attempt_path.read_bytes(),original_attempt)
        self.assertEqual(self.custody.read_bytes(),sealed)
        self.assertEqual(f.key_package.read_bytes(),key_before)
        snapshot=Path(self.f.value['binding']['database_path'])
        export=Path(self.f.value['stagingDirectory'])/'archive-export-receipt.json'
        snapshot.rename(snapshot.with_suffix('.unavailable'))
        export.rename(export.with_suffix('.unavailable'))
        check=self._run('--verify-archive')
        self.assertEqual(check.returncode,0,check.stdout+check.stderr)
        proof=json.loads(check.stdout)
        self.assertEqual(proof['status'],'archive_verified')
        self.assertFalse(proof['sourceLedgerOpened'])
        self.assertFalse(proof['currentAuthorityQualified'])
        self.assertEqual(proof['entriesVerified'],5)
        self.assertEqual(proof['archiveCredentialMode'],self.candidate.WINDOWS_LOCAL)
        self.assertNotIn(getattr(self.f,'password',''),check.stdout+check.stderr)
        self.assertEqual(self.result_path.read_bytes(),original_result)
        self.assertEqual(self.attempt_path.read_bytes(),original_attempt)
        self.assertEqual(self.custody.read_bytes(),sealed)

    def test_missing_or_extra_entry_pin_fails_before_backup_attempt(self):
        valid=dict(self.f.value['sourceHashes'])
        self.assertIn(str(self.candidate_entry),valid)
        for case in ('missing','extra'):
            self.f.value['sourceHashes']=dict(valid)
            if case=='missing':self.f.value['sourceHashes'].pop(str(self.candidate_entry))
            else:self.f.value['sourceHashes'][str(self.old_entry)]=self.candidate.digest(self.old_entry)
            self.f.write()
            self.sha=self.f.sha
            child=self._run('--approval',self.approval,'--run')
            self.assertNotEqual(child.returncode,0,case+' entry pin must be rejected')
            self._assert_no_backup_attempt()
            self._assert_safe_rejection(child,'require')
        self.f.value['sourceHashes']=dict(valid);self.f.write();self.sha=self.f.sha
        self.assertEqual(self.candidate.preview(self.profile,self.sha)['sourcePins'],len(valid),
            'the unaltered synthetic profile must stay well formed, so the drift alone caused the rejection')

    def test_wrong_import_family_origin_fails_before_backup_attempt(self):
        decoy=self.root/'decoy-helper-family';decoy.mkdir()
        placeholder=decoy/'project_backup_entry.py'
        placeholder.write_text('# never executed placeholder\n',encoding='utf-8')
        self.f.value['recoverySource']=str(decoy)
        self.f.value['sourceHashes']={str(n):self.candidate.digest(n)
            for n in self.candidate.source_paths(self.f.value['runtime'],recovery_source=str(decoy))}
        self.assertIn(str(self.candidate_entry),self.f.value['sourceHashes'])
        self.assertNotIn(str(placeholder),self.f.value['sourceHashes'])
        sdk=Path(self.f.value['runtime']['mindSource'])
        self.assertTrue(any(Path(n).is_relative_to(sdk) for n in self.f.value['sourceHashes']),
            'the existing SDK sources must stay pinned')
        self.f.write();self.sha=self.f.sha
        child=self._run('--approval',self.approval,'--run')
        self.assertNotEqual(child.returncode,0,'a selected family whose helper origins do not resolve must be rejected')
        self._assert_no_backup_attempt()
        self._assert_safe_rejection(child,'read_profile')
        self.assertEqual(placeholder.read_text(encoding='utf-8'),'# never executed placeholder\n',
            'the decoy placeholder must never be executed')


if __name__=='__main__':unittest.main()
