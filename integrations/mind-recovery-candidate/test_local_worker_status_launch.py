"""Focused temp-file tests for the optional pinned localWorkerStatusBinding.

No processes, services, credentials or real private files are touched. Only
synthetic profile fixtures inside owned temporary roots exercise the helper.
Preflight strictly pins code (profile Python executable and fixed entry);
task/runtime report metadata is validated lexically only, with availability
and digest verification deferred to the qualified Node reader before each
explicit status execution.
"""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import mesh_launch_candidate as launch


def native_canonical(path):
    # Preserve native Windows drive-letter backslash canonical form.
    return os.path.realpath(str(path)).replace('/','\\')


class LocalWorkerStatusBindingTests(unittest.TestCase):
    def setUp(self):
        self._temporary=tempfile.TemporaryDirectory(prefix='mesh-local-worker-status-')
        self.addCleanup(self._temporary.cleanup)
        root=Path(self._temporary.name).resolve()
        self.root=root
        (root/'integrations').mkdir()
        (root/'lib').mkdir()
        (root/'public').mkdir()
        python=root/'python-executable-fixture'
        entry=root/'integrations'/'local_worker_candidate.py'
        task=root/'tasks'/'selected-status-task.json'
        runtime=root/'runtimes'/'status-runtime.mjs'
        for path in (python,entry,task,runtime):
            path.parent.mkdir(parents=True,exist_ok=True)
        self.files={'python':python,'entry':entry,'task':task,'runtime':runtime}
        contents={'python':b'The helper must never execute this fixture.',
                  'entry':b'# fixed canonical status entry source fixture',
                  'task':b'{"selected":"hash-pinned ordinary task file"}',
                  'runtime':b'// fixed canonical status runtime source fixture'}
        self.sha={}
        for name,path in self.files.items():
            path.write_bytes(contents[name])
            self.sha[name]=hashlib.sha256(contents[name]).hexdigest()
        self.canonical={name:native_canonical(path) for name,path in self.files.items()}
        self.patch=patch.object(launch,'ROOT',root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def binding(self,**overrides):
        value={'schema':launch.LOCAL_WORKER_STATUS_SCHEMA,
               'pythonPath':self.canonical['python'],'pythonSha256':self.sha['python'],
               'entryPath':self.canonical['entry'],'entrySha256':self.sha['entry'],
               'taskPath':self.canonical['task'],'taskSha256':self.sha['task'],
               'runtimePath':self.canonical['runtime'],'runtimeSha256':self.sha['runtime']}
        value.update(overrides)
        return value

    def profile(self,**overrides):
        profile={'pythonExecutable':self.canonical['python'],'pythonSha256':self.sha['python']}
        profile.update(overrides)
        return profile

    def bound_profile(self,**overrides):
        return self.profile(localWorkerStatusBinding=self.binding(**overrides))

    def test_absent_binding_is_an_empty_frame_contribution(self):
        self.assertEqual(launch.local_worker_frame_fields(self.profile()),{})
        for extra in ({'rookEnrollment':{'id':'rook'}},{'codexDesktopOptions':{'source':'x'}}):
            self.assertEqual(launch.local_worker_frame_fields(self.profile(**extra)),{})

    def test_valid_binding_returns_an_exact_independent_copy(self):
        profile=self.bound_profile()
        result=launch.local_worker_frame_fields(profile)
        self.assertEqual(set(result),{'localWorkerStatusBinding'})
        returned=result['localWorkerStatusBinding']
        self.assertEqual(returned,profile['localWorkerStatusBinding'])
        self.assertIsNot(returned,profile['localWorkerStatusBinding'])
        returned['taskSha256']='0'*64
        self.assertEqual(profile['localWorkerStatusBinding']['taskSha256'],self.sha['task'])
        fresh=launch.local_worker_frame_fields(profile)
        self.assertEqual(fresh,{'localWorkerStatusBinding':profile['localWorkerStatusBinding']})
        self.assertEqual(fresh['localWorkerStatusBinding']['taskSha256'],self.sha['task'])
        self.assertNotEqual(fresh['localWorkerStatusBinding']['taskSha256'],
                            returned['taskSha256'])

    def test_returned_copy_is_plain_strings_and_input_mutation_cannot_leak(self):
        profile=self.bound_profile()
        result=launch.local_worker_frame_fields(profile)
        self.assertTrue(all(type(v) is str for v in result['localWorkerStatusBinding'].values()))
        profile['localWorkerStatusBinding']['taskPath']=self.canonical['entry']
        result=launch.local_worker_frame_fields(profile)
        self.assertEqual(result,{'localWorkerStatusBinding':profile['localWorkerStatusBinding']})
        self.assertIsNot(result['localWorkerStatusBinding'],profile['localWorkerStatusBinding'])
        profile['localWorkerStatusBinding']['pythonPath']=self.canonical['entry']
        with self.assertRaises(launch.LaunchError):
            launch.local_worker_frame_fields(profile)

    def test_schema_keys_types_and_hashes_are_rejected_exactly(self):
        for overrides in ({'schema':'onoes-local-worker-status-binding/v2'},
                          {'schema':launch.LOCAL_WORKER_STATUS_SCHEMA.upper()}):
            with self.subTest(overrides=overrides), self.assertRaises(launch.LaunchError):
                launch.local_worker_frame_fields(self.bound_profile(**overrides))
        for key in sorted(launch.LOCAL_WORKER_STATUS_KEYS):
            with self.subTest(missing=key), self.assertRaises(launch.LaunchError):
                profile=self.bound_profile()
                del profile['localWorkerStatusBinding'][key]
                launch.local_worker_frame_fields(profile)
        for extra in ({'extra':'x'},{'bindingVersion':'v1'}):
            with self.subTest(extra=extra), self.assertRaises(launch.LaunchError):
                launch.local_worker_frame_fields(self.bound_profile(**extra))
        for value in (None,'binding',42,[],{'schema':launch.LOCAL_WORKER_STATUS_SCHEMA}):
            with self.subTest(binding=value), self.assertRaises(launch.LaunchError):
                launch.local_worker_frame_fields(self.profile(localWorkerStatusBinding=value))
        for key in sorted(launch.LOCAL_WORKER_STATUS_KEYS):
            for bad in (1,None,[]):
                with self.subTest(key=key,bad=bad), self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(**{key:bad}))
        for suffix in ('python','entry','task','runtime'):
            invalid=('A'*64,'0'*63,'0'*65,'g'*64)
            if suffix in ('python','entry'):invalid+=('a'*64,)
            for bad in invalid:
                with self.subTest(key=suffix+'Sha256',bad=bad), self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(**{suffix+'Sha256':bad}))
        for suffix in ('python','entry','task','runtime'):
            invalid=('','not-absolute.json',
                     self.canonical['python']+'\x00',self.canonical['python']+'\x07',
                     self.canonical['python']+'\x7f')
            if suffix in ('python','entry'):
                invalid+=(self.canonical['python'].replace('\\','/'),)
            for bad in invalid:
                with self.subTest(key=suffix+'Path',bad=bad), self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(**{suffix+'Path':bad}))

    def test_canonical_path_forms_are_accepted_and_noncanonical_rejected(self):
        result=launch.local_worker_frame_fields(self.bound_profile())
        self.assertIn(os.sep,result['localWorkerStatusBinding']['taskPath'])
        for suffix in ('entry','task','runtime'):
            with self.subTest(normalized_forward_slashes=suffix):
                selected=self.canonical[suffix].replace(os.sep,'/')
                self.assertEqual(launch.local_worker_frame_fields(self.bound_profile(**{suffix+'Path':selected})),
                                 {'localWorkerStatusBinding':self.binding(**{suffix+'Path':selected})})
        with self.assertRaises(launch.LaunchError):
            launch.local_worker_frame_fields(self.bound_profile(pythonPath=self.canonical['python'].replace(os.sep,'/')))
        for suffix in ('python','entry','task','runtime'):
            path=Path(self.canonical[suffix])
            for selected in (str(path.parent)+os.sep+'.'+os.sep+path.name,
                             str(path.parent)+os.sep+'..'+os.sep+path.parent.name+os.sep+path.name):
                with self.subTest(literal_relative_component=selected),self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(**{suffix+'Path':selected}))

    def test_binding_must_match_the_existing_profile_executable_and_fixed_entry(self):
        for overrides in ({'pythonPath':self.canonical['task']},
                          {'pythonSha256':self.sha['task']}):
            with self.subTest(overrides=overrides), self.assertRaises(launch.LaunchError):
                launch.local_worker_frame_fields(self.bound_profile(**overrides))
        alternate=self.root/'integrations'/'alternate_worker_entry.py'
        alternate.write_bytes(self.files['entry'].read_bytes())
        for overrides in ({'entryPath':self.canonical['task'],'entrySha256':self.sha['task']},
                          {'entryPath':native_canonical(alternate)}):
            with self.subTest(overrides=overrides), self.assertRaises(launch.LaunchError):
                launch.local_worker_frame_fields(self.bound_profile(**overrides))
        selected=self.bound_profile(entryPath=self.canonical['entry'],
                entrySha256=hashlib.sha256(alternate.read_bytes()).hexdigest())
        self.assertEqual(launch.local_worker_frame_fields(selected),
                         {'localWorkerStatusBinding':selected['localWorkerStatusBinding']})
        alternate_python=self.root/'alternate-python-fixture'
        alternate_python.write_bytes(self.files['python'].read_bytes())
        with self.assertRaises(launch.LaunchError):
            launch.local_worker_frame_fields(self.bound_profile(pythonPath=native_canonical(alternate_python)))

    def test_all_four_digest_syntax_is_rejected_and_code_digests_are_verified_on_every_call(self):
        # A syntactically valid wrong digest is refused at preflight only for
        # code (python/entry); task/runtime valid-shape wrong hashes stay for
        # the Node reader's explicit-read verification. Invalid syntax (case,
        # length, nonhex) still fails all four pairs.
        for suffix in ('python','entry'):
            profile=self.bound_profile(**{suffix+'Sha256':'0'*64})
            with self.subTest(wrong_valid_digest=suffix), self.assertRaises(launch.LaunchError):
                launch.local_worker_frame_fields(profile)
        for suffix in ('task','runtime'):
            profile=self.bound_profile(**{suffix+'Sha256':'0'*64})
            self.assertEqual(launch.local_worker_frame_fields(profile),
                             {'localWorkerStatusBinding':profile['localWorkerStatusBinding']})
        profile=self.bound_profile()
        launch.local_worker_frame_fields(profile)
        for name in ('python','entry'):
            with self.subTest(mutated_code=name):
                path=self.files[name]
                original=path.read_bytes()
                try:
                    path.write_bytes(original+b'tampered after pinning')
                    with self.assertRaises(launch.LaunchError):
                        launch.local_worker_frame_fields(profile)
                finally:
                    path.write_bytes(original)
            self.assertEqual(launch.local_worker_frame_fields(profile),
                             {'localWorkerStatusBinding':profile['localWorkerStatusBinding']})
        for name in ('task','runtime'):
            path=self.files[name]
            original=path.read_bytes()
            try:
                path.write_bytes(original+b'tampered report metadata')
                self.assertEqual(launch.local_worker_frame_fields(profile),
                                 {'localWorkerStatusBinding':profile['localWorkerStatusBinding']})
            finally:
                path.write_bytes(original)
        self.assertEqual(launch.local_worker_frame_fields(profile),
                         {'localWorkerStatusBinding':profile['localWorkerStatusBinding']})

    def test_absent_metadata_files_never_block_preflight(self):
        # Missing task/runtime files must not prevent core startup preflight;
        # this says nothing about whether the Node reader will accept them.
        profile=self.bound_profile()
        self.files['task'].unlink()
        self.files['runtime'].unlink()
        self.assertEqual(launch.local_worker_frame_fields(profile),
                         {'localWorkerStatusBinding':profile['localWorkerStatusBinding']})

    def test_preflight_performs_no_metadata_filesystem_access(self):
        profile=self.bound_profile()
        self.files['task'].unlink()
        self.files['runtime'].unlink()
        metadata={str(self.files['task']),str(self.files['runtime'])}
        spellings=set()
        for entry in metadata:
            spellings.update((entry,entry.replace(os.sep,'/'),entry.replace('/','\\')))
        real_digest=launch.digest
        real_lstat=Path.lstat
        real_resolve=Path.resolve
        real_realpath=os.path.realpath

        def touches_metadata(candidate):
            text=str(candidate)
            return any(text in spellings or text.startswith(spelling+os.sep)
                       or text.startswith(spelling+'\\') or text.startswith(spelling+'/')
                       for spelling in spellings)

        def guarded_digest(path):
            if touches_metadata(path):raise AssertionError('preflight must not hash metadata')
            return real_digest(path)

        def guarded_lstat(self_path,*args,**kwargs):
            if touches_metadata(self_path):raise AssertionError('preflight must not stat metadata')
            return real_lstat(self_path,*args,**kwargs)

        def guarded_resolve(self_path,*args,**kwargs):
            if touches_metadata(self_path):raise AssertionError('preflight must not resolve metadata')
            return real_resolve(self_path,*args,**kwargs)

        def guarded_realpath(path,*args,**kwargs):
            if touches_metadata(path):raise AssertionError('preflight must not realpath metadata')
            return real_realpath(path,*args,**kwargs)

        with patch.object(launch,'digest',guarded_digest), \
             patch.object(Path,'lstat',guarded_lstat), \
             patch.object(Path,'resolve',guarded_resolve), \
             patch.object(launch.os.path,'realpath',guarded_realpath):
            result=launch.local_worker_frame_fields(profile)
        self.assertEqual(result,{'localWorkerStatusBinding':profile['localWorkerStatusBinding']})
        self.assertIsNot(result['localWorkerStatusBinding'],profile['localWorkerStatusBinding'])
        for name in ('python','entry'):
            with self.subTest(code_untrustworthy_while_metadata_absent=name):
                path=self.files[name]
                original=path.read_bytes()
                try:
                    path.write_bytes(original+b'tampered while metadata absent')
                    with patch.object(launch,'digest',guarded_digest), \
                         patch.object(Path,'lstat',guarded_lstat), \
                         patch.object(Path,'resolve',guarded_resolve), \
                         patch.object(launch.os.path,'realpath',guarded_realpath):
                        with self.assertRaises(launch.LaunchError):
                            launch.local_worker_frame_fields(profile)
                finally:
                    path.write_bytes(original)

    def test_missing_code_is_refused_even_when_metadata_is_absent(self):
        profile=self.bound_profile()
        self.files['task'].unlink()
        self.files['runtime'].unlink()
        for name in ('python','entry'):
            with self.subTest(missing_code=name):
                path=self.files[name]
                original=path.read_bytes()
                try:
                    path.unlink()
                    with self.assertRaises(launch.LaunchError):
                        launch.local_worker_frame_fields(profile)
                finally:
                    path.write_bytes(original)

    def test_nonordinary_or_redirected_paths_refuse(self):
        # Code (python/entry) stays strict at preflight: directory/redirect/
        # symlink refusals must remain. Metadata directories are not stat'ed
        # here; this asserts nothing about Node acceptance.
        for suffix in ('python','entry'):
            with self.subTest(directory=suffix):
                directory=self.files[suffix].parent
                with self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(**{suffix+'Path':native_canonical(directory)}))
        if os.name=='nt':
            junction=self.root/'status-entry-junction'
            target=self.files['entry'].parent
            created=False
            try:
                import _winapi
                _winapi.CreateJunction(str(target),str(junction))
                created=True
            except OSError:
                self.skipTest('this run cannot create an owned junction fixture')
            try:
                redirected=junction / self.files['entry'].name
                if not redirected.is_file():
                    self.skipTest('the owned junction fixture did not redirect')
                profile=self.bound_profile(entryPath=str(redirected))
                with self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(profile)
                python_junction=self.root/'status-python-junction'
                python_created=False
                try:
                    _winapi.CreateJunction(str(self.files['python'].parent),str(python_junction))
                    python_created=True
                    redirected_python=python_junction / self.files['python'].name
                    if redirected_python.is_file():
                        with self.assertRaises(launch.LaunchError):
                            launch.local_worker_frame_fields(
                                self.profile(localWorkerStatusBinding={
                                    **self.binding(),
                                    'pythonPath':str(redirected_python),
                                    'pythonSha256':self.sha['python']})
                                    )
                finally:
                    if python_created:
                        os.rmdir(str(python_junction))
            finally:
                if created:
                    os.rmdir(str(junction))
        else:
            symlink=self.root/'status-entry-symlink'
            try:
                os.symlink(str(self.files['entry']),str(symlink))
            except OSError:
                self.skipTest('this platform/user cannot create symlinks')
            try:
                profile=self.profile(localWorkerStatusBinding={
                    **self.binding(),
                    'entryPath':str(symlink),
                    'entrySha256':self.sha['entry']})
                with self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(profile)
            finally:
                symlink.unlink(missing_ok=True)

    def test_source_paths_pin_the_adapter_always_and_the_entry_only_when_bound(self):
        default=launch.source_paths()
        self.assertIn(self.root/'integrations'/'local-worker-status-native.mjs',default)
        self.assertNotIn(self.root/'integrations'/'local_worker_candidate.py',default)
        for project in (False,True):
            with self.subTest(project=project):
                self.assertEqual(launch.source_paths(project=project,worker_status=True)
                                 -launch.source_paths(project=project),
                                 {self.root/'integrations'/'local_worker_candidate.py'})
        for settings in (None,{'MESH_AI_BOX_WINDOWS_SENSOR_HOST':'PRINT-HOST'}):
            with self.subTest(settings=settings):
                self.assertEqual(launch.source_paths(settings=settings,worker_status=True)
                                 -launch.source_paths(settings=settings),
                                 {self.root/'integrations'/'local_worker_candidate.py'})
        self.assertEqual(launch.source_paths(),launch.source_paths(worker_status=False))

    def test_native_frame_adds_only_the_top_level_binding_field(self):
        memory=dict(schema='onoes-mesh-native-input/v2',
                    mindRecallOptions={'binding':{'storeId':'store-fixture'}})
        profile=self.profile()
        with patch.object(launch,'_mind_frame',lambda *a: dict(memory)), \
             patch.object(launch.subprocess,'run',side_effect=AssertionError('no process allowed')), \
             patch.object(launch.subprocess,'Popen',side_effect=AssertionError('no process allowed')):
            frame=launch.native_frame(profile,None,None,'a'*64)
        self.assertEqual(frame,memory)
        self.assertEqual(frame['mindRecallOptions'],memory['mindRecallOptions'])
        self.assertNotIn('localWorkerStatusBinding',frame)
        bound=self.bound_profile()
        with patch.object(launch,'_mind_frame',lambda *a: dict(memory)), \
             patch.object(launch.subprocess,'run',side_effect=AssertionError('no process allowed')), \
             patch.object(launch.subprocess,'Popen',side_effect=AssertionError('no process allowed')):
            frame=launch.native_frame(bound,None,None,'a'*64)
        self.assertEqual(set(frame)-set(memory),{'localWorkerStatusBinding'})
        self.assertEqual(frame['localWorkerStatusBinding'],bound['localWorkerStatusBinding'])
        self.assertEqual(frame['mindRecallOptions'],memory['mindRecallOptions'])
        self.assertEqual(memory['mindRecallOptions']['binding']['storeId'],'store-fixture')


if __name__=='__main__':
    unittest.main(verbosity=2)
