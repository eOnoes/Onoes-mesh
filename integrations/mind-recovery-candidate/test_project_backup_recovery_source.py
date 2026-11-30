"""Focused tests for optional recoverySource family selection; pure temporary files, no live backup IO."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import project_backup_entry as entry

IS_WINDOWS = os.name == 'nt'


def legacy_source_paths(runtime):
    """Byte-for-byte equivalent of the pre-recoverySource source_paths expression."""
    base = Path(runtime['mindSource'])
    paths = {Path(runtime['python']).resolve(), Path(runtime['pwsh']).resolve()}
    paths.update(p for p in entry.HERE.glob('*.py') if not p.name.startswith('test'))
    paths.update(entry.HERE.glob('*.ps1'))
    for pattern in ('*.py', '*.mjs', '*.ps1', 'migrations/*.sql'):
        paths.update((base / 'onoes_mind').glob(pattern))
    return paths


class BackupFamilySelectionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.mind = self.tmp / 'mind'
        (self.mind / 'onoes_mind' / 'migrations').mkdir(parents=True)
        (self.mind / 'onoes_mind' / '__init__.py').write_text('')
        (self.mind / 'onoes_mind' / 'store.py').write_text('')
        (self.mind / 'onoes_mind' / 'hooks.mjs').write_text('')
        (self.mind / 'onoes_mind' / 'migrations' / '0001.sql').write_text('')
        self.runtime = {'python': sys.executable, 'pwsh': sys.executable, 'mindSource': str(self.mind)}

    def test_default_selector_returns_here(self):
        self.assertIs(entry._recovery_source(), entry.HERE)
        self.assertIs(entry._recovery_source(None), entry.HERE)

    def test_default_source_set_equals_legacy_expression(self):
        self.assertEqual(entry.source_paths(self.runtime), legacy_source_paths(self.runtime))
        self.assertEqual(entry.source_paths(self.runtime, recovery_source=None), legacy_source_paths(self.runtime))

    def test_explicit_family_equal_here_matches_default(self):
        self.assertEqual(entry.source_paths(self.runtime, recovery_source=str(entry.HERE)),
                         entry.source_paths(self.runtime))

    def test_explicit_old_family_swaps_entry_and_skips_test_and_old_entry_files(self):
        old = self.tmp / 'old-family'
        (old / 'migrations').mkdir(parents=True)
        for name in ('project_backup_entry.py', 'checkpoint_candidate.py', 'test_scratch.py', 'helper.ps1',
                     'project_backup_entry.ps1'):
            (old / name).write_text('')
        expected = {Path(self.runtime[k]).resolve() for k in ('python', 'pwsh')}
        expected |= {p for p in old.glob('*.py') if not p.name.startswith('test') and p.name != 'project_backup_entry.py'}
        expected |= set(old.glob('*.ps1'))
        expected |= {Path(entry.__file__).resolve()}
        base = Path(self.runtime['mindSource'])
        for pattern in ('*.py', '*.mjs', '*.ps1', 'migrations/*.sql'):
            expected |= set((base / 'onoes_mind').glob(pattern))
        self.assertEqual(entry.source_paths(self.runtime, recovery_source=str(old)), expected)
        selected = entry.source_paths(self.runtime, recovery_source=str(old))
        self.assertIn(Path(entry.__file__).resolve(), selected)
        self.assertIn(old / 'helper.ps1', selected)
        self.assertIn(old / 'project_backup_entry.ps1', selected)
        self.assertNotIn(old / 'project_backup_entry.py', selected)
        self.assertIn(old / 'checkpoint_candidate.py', selected)
        self.assertNotIn(old / 'test_scratch.py', selected)

    def test_here_candidate_modules_only_excluded_when_old_family_selected(self):
        candidate = self.tmp / 'candidate-here'
        selected = self.tmp / 'selected-family'
        candidate.mkdir(); selected.mkdir()
        for root, names in ((candidate, ('project_backup_entry.py', 'candidate_only.py', 'candidate.ps1')),
                            (selected, ('project_backup_entry.py', 'selected_only.py', 'selected.ps1'))):
            for name in names: (root / name).write_text('')
        with mock.patch.object(entry, 'HERE', candidate):
            default = entry.source_paths(self.runtime)
            same = entry.source_paths(self.runtime, recovery_source=str(candidate))
            explicit = entry.source_paths(self.runtime, recovery_source=str(selected))
        self.assertEqual(default, same)
        self.assertIn(candidate / 'candidate_only.py', default)
        self.assertIn(candidate / 'project_backup_entry.py', default)
        self.assertIn(candidate / 'candidate.ps1', default)
        self.assertNotIn(candidate / 'candidate_only.py', explicit)
        self.assertNotIn(candidate / 'candidate.ps1', explicit)
        self.assertNotIn(selected / 'project_backup_entry.py', explicit)
        self.assertIn(selected / 'selected_only.py', explicit)
        self.assertIn(selected / 'selected.ps1', explicit)
        self.assertIn(Path(entry.__file__).resolve(), explicit)
        self.assertNotEqual(default, explicit)

    def test_selector_rejects_invalid_values(self):
        good = self.tmp / 'good-family'
        good.mkdir()
        (good / 'project_backup_entry.py').write_text('')
        for bad in ('', 'relative-family', str(good.parent), str(self.tmp), str(good / 'project_backup_entry.py'),
                    str(self.tmp / 'missing-family'), 7, 1.5, ['x'], {'x': 1}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    entry._recovery_source(bad)

    def test_selector_rejects_noncanonical_existing_path(self):
        good = self.tmp / 'good-family'
        good.mkdir()
        (good / 'project_backup_entry.py').write_text('')
        noncanonical = good / '..' / good.name
        self.assertTrue(noncanonical.is_dir())
        self.assertNotEqual(Path(str(noncanonical)), good.resolve())
        with self.assertRaises(ValueError):
            entry._recovery_source(str(noncanonical))

    def test_selector_rejects_family_without_entry_file(self):
        bare = self.tmp / 'bare-family'
        bare.mkdir()
        with self.assertRaises(ValueError):
            entry._recovery_source(str(bare))

    def test_source_paths_rejects_invalid_recovery_source(self):
        with self.assertRaises(ValueError):
            entry.source_paths(self.runtime, recovery_source=str(self.tmp / 'missing-family'))

    @unittest.skipUnless(IS_WINDOWS, 'read_profile enforces the Windows-only backup window')
    def test_read_profile_rejects_explicit_null_and_empty_recovery_source_before_imports(self):
        def boom(*args, **kwargs):
            raise AssertionError('find_spec must not be reached for an invalid recoverySource')

        pins = {str(p): entry.digest(p) for p in entry.source_paths(self.runtime)}
        for bad in (None, ''):
            profile = dict(schema=entry.SCHEMA, ownerSid='S-1-5-1', runtime=self.runtime, sourceHashes=pins,
                binding={}, keyEnrollmentPath='K', authorityBindingPath='A', historyPath='H',
                sourceDirectory='S', stagingDirectory='G', rehearsalDirectory='R', encryptedBackup='e.7z',
                archiveTool='T', attemptPath='t.json', resultPath='r.json', reviewRef='rev',
                writerGate={}, recoverySource=bad)
            raw = json.dumps(profile).encode('utf-8')
            path = self.tmp / ('profile-%s.json' % ('null' if bad is None else 'empty'))
            path.write_bytes(raw)
            with mock.patch('importlib.util.find_spec', side_effect=boom):
                with self.assertRaises(ValueError):
                    entry.read_profile(str(path), hashlib.sha256(raw).hexdigest())

    def test_metadata_allowlist_unchanged_and_excludes_selector_helper(self):
        self.assertNotIn('_recovery_source', entry.FAILURE_OWN_FUNCTIONS)
        self.assertEqual(entry.FAILURE_OWN_FUNCTIONS, frozenset(('require','digest','unique','source_paths','read_profile','checked_profile',
            'writer_gate','preview','windows_backup_password','verify_completed_archive','run_backup','main','<module>')))


if __name__ == '__main__':
    unittest.main()
