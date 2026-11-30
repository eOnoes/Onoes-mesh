"""Offline sanitized backup failure metadata tests."""
import builtins
import traceback
import unittest
from unittest import mock

import project_backup_entry as entry

KNOWN=entry.FAILURE_OWN_FUNCTIONS


class BackupFailureMetadataTests(unittest.TestCase):
    def caught(self,fn):
        try:fn()
        except Exception as error:return error
        self.fail('expected an exception')

    def test_require_false_yields_only_own_frames(self):
        m=entry.backup_failure_metadata(self.caught(lambda:entry.require(False)))
        self.assertIsNotNone(m)
        self.assertEqual(set(m),{'schema','errorType','frames','privateStdioExcluded'})
        self.assertEqual(m['schema'],'onoes-mind-backup-failure/v1')
        self.assertEqual(m['errorType'],'BackupHeld')
        self.assertIs(m['privateStdioExcluded'],True)
        self.assertTrue(m['frames'])
        self.assertEqual(m['frames'][-1]['function'],'require')
        self.assertEqual(m['frames'][-1]['file'],'project_backup_entry.py')
        self.assertGreater(m['frames'][-1]['line'],0)

    def test_spoofed_filename_globals_and_name_return_none(self):
        source='def require(ok):\n    raise ValueError("private foreign detail")\n'
        ns={'__name__':'project_backup_entry','__file__':str(entry.__file__),
            '__builtins__':builtins,'Path':entry.Path}
        exec(compile(source,str(entry.__file__),'exec'),ns)
        self.assertIsNone(entry.backup_failure_metadata(self.caught(ns['require'])))

    def test_deep_foreign_stack_keeps_own_digest_caller(self):
        class FakePath:
            def __init__(self,unused):pass
            def read_bytes(self):
                def nest(n):
                    if n==0:raise OSError('foreign private detail')
                    nest(n-1)
                nest(14)
        with mock.patch.object(entry,'Path',FakePath):
            error=self.caught(lambda:entry.digest('archive.7z'))
        self.assertIsInstance(error,OSError)
        self.assertGreater(len(traceback.extract_tb(error.__traceback__)),12)
        m=entry.backup_failure_metadata(error)
        self.assertIsNotNone(m)
        self.assertIn('digest',[f['function'] for f in m['frames']])
        self.assertNotIn('foreign',str(m))

    def test_no_traceback_or_no_own_frames_returns_none(self):
        self.assertIsNone(entry.backup_failure_metadata(ValueError('no traceback here')))
        self.assertIsNone(entry.backup_failure_metadata(None))

    def test_notes_cause_and_private_str_never_serialized(self):
        class Private(Exception):
            def __str__(self):raise AssertionError('__str__ must not be invoked')
        real=self.caught(lambda:entry.require(False))
        error=Private('secret').with_traceback(real.__traceback__)
        error.__cause__=ValueError('cause-secret-text')
        error.add_note('note-secret-detail')
        m=entry.backup_failure_metadata(error)
        self.assertIsNotNone(m)
        blob=str(m)
        self.assertNotIn('secret',blob)
        self.assertNotIn('token',blob)
        self.assertNotIn('profile.json',blob)
        self.assertNotIn('cause',blob)
        self.assertNotIn('note',blob)
        self.assertNotIn('Private',blob)

    def test_only_known_functions_max12_frames_positive_lines(self):
        # A deep own-module chain: lambda frame is not whitelisted and stays excluded.
        m=entry.backup_failure_metadata(self.caught(lambda:entry.unique((('a',1),('a',2)))))
        self.assertIsNotNone(m)
        self.assertLessEqual(len(m['frames']),12)
        for frame in m['frames']:
            self.assertEqual(set(frame),{'file','function','line'})
            self.assertEqual(frame['file'],'project_backup_entry.py')
            self.assertIn(frame['function'],KNOWN)
            self.assertIsInstance(frame['line'],int)
            self.assertGreater(frame['line'],0)

    def test_helper_extraction_failure_returns_none(self):
        error=self.caught(lambda:entry.require(False))
        self.assertIsNotNone(entry.backup_failure_metadata(error))
        broken=type('BrokenTraceback',(),{'__traceback__':property(lambda self:1/0)})()
        self.assertIsNone(entry.backup_failure_metadata(broken))
        self.assertNotIn('secret',str(traceback.extract_tb(error.__traceback__)))


if __name__=='__main__':
    unittest.main()
