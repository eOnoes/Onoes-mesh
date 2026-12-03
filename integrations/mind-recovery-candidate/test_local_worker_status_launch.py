"""Focused temp-file tests for the optional pinned localWorkerStatusBinding.

No processes, services, credentials or real private files are touched. Only
synthetic profile fixtures inside owned temporary roots exercise the helper.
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
            for bad in ('a'*64,'A'*64,'0'*63,'0'*65,'g'*64):
                with self.subTest(key=suffix+'Sha256',bad=bad), self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(**{suffix+'Sha256':bad}))
        for suffix in ('python','entry','task','runtime'):
            for bad in ('','not-absolute.json',
                        self.canonical['python'].replace('\\','/'),
                        self.canonical['python']+'\x00',self.canonical['python']+'\x07',
                        self.canonical['python']+'\x7f'):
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

    def test_all_four_hashes_are_verified_on_every_helper_call(self):
        profile=self.bound_profile()
        launch.local_worker_frame_fields(profile)
        for name in ('python','entry','task','runtime'):
            with self.subTest(mutated=name):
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

    def test_nonordinary_or_redirected_paths_refuse(self):
        for suffix in ('python','entry','task','runtime'):
            with self.subTest(directory=suffix):
                directory=self.files[suffix].parent
                with self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(**{suffix+'Path':native_canonical(directory)}))
        if os.name=='nt':
            junction=self.root/'status-task-junction'
            target=self.files['task'].parent
            created=False
            try:
                import _winapi
                _winapi.CreateJunction(str(target),str(junction))
                created=True
            except OSError:
                self.skipTest('this run cannot create an owned junction fixture')
            try:
                redirected=junction / self.files['task'].name
                if not redirected.is_file():
                    self.skipTest('the owned junction fixture did not redirect')
                with self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(taskPath=str(redirected)))
            finally:
                if created:
                    os.rmdir(str(junction))
        else:
            symlink=self.root/'status-symlink'
            try:
                os.symlink(str(self.files['task']),str(symlink))
            except OSError:
                self.skipTest('this platform/user cannot create symlinks')
            try:
                with self.assertRaises(launch.LaunchError):
                    launch.local_worker_frame_fields(self.bound_profile(taskPath=str(symlink)))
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
