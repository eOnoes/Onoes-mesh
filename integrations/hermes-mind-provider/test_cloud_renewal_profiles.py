"""Pure renewal-profile builder checks; no filesystem, network or runtime effects."""
from dataclasses import replace
import json
import os
import pathlib

import pytest

from cloud_client_package import (CLIENT,encoded,sha,build_package,verify_package,PackageConflict)
from cloud_renewal_profiles import build_renewal_profiles
from test_cloud_client_package import inputs

HOME_NAME=CLIENT+'/review/home-profile.json'
READER_NAME=CLIENT+'/review/shared-reader.json'
OLD_HOME_CRED=str(pathlib.PurePosixPath('/opt/data')/CLIENT/'custody/home.json')
OLD_READER_CRED=str(pathlib.PurePosixPath('/opt/data')/CLIENT/'custody/context.json')
OLD_INTENT=str(pathlib.PurePosixPath('/opt/data')/CLIENT/'custody/intent.key')
OLD_JOURNAL=str(pathlib.PurePosixPath('/opt/data')/CLIENT/'intents')
HOME_KEYS={'credential_file','intent_key_file','journal_directory','review_ref'}
READER_KEYS={'credential_file','review_ref'}


def test_success_builds_only_two_new_profiles_and_exact_metadata(inputs):
    package=build_package(**inputs);verify_package(package)
    baseline_files=dict(package.files);baseline_meta=dict(package.metadata)
    first=build_renewal_profiles(package,attempt_id='owner-window-r10')
    second=build_renewal_profiles(package,attempt_id='owner-window-r10')
    assert dict(first.files)==dict(second.files) and first.descriptor()==second.descriptor()
    root='/opt/data/'+CLIENT+'/renewals/owner-window-r10'
    home_key=CLIENT+'/renewals/owner-window-r10/review/home-profile.json'
    reader_key=CLIENT+'/renewals/owner-window-r10/review/shared-reader.json'
    assert set(first.files)=={home_key,reader_key}
    assert all(type(raw) is bytes for raw in first.files.values())
    meta=dict(first.metadata)
    assert len(meta)==22 and set(meta)=={'schema','home','attemptId','agentId','readerPrincipal',
        'sharedProject','endpoint','root','custodyDirectory','intentDirectory','homeProfile',
        'homeProfileSha256','readerProfile','readerProfileSha256','readerPython','readerEntry',
        'sdkRoot','readerMcp','nativeMcpChanged','publicManifestSha256','profileManifestSha256','reviewRef'}
    assert meta['schema']=='onoes-inactive-cloud-renewal-profiles/v1'
    assert meta['home']=='/opt/data' and meta['attemptId']=='owner-window-r10'
    assert meta['agentId']=='cyony' and meta['readerPrincipal']=='context-cyony'
    assert meta['sharedProject']=='onoes-mesh' and meta['endpoint']==inputs['base_url']
    assert meta['root']==root and meta['custodyDirectory']==root+'/custody'
    assert meta['intentDirectory']==root+'/intents'
    assert meta['homeProfile']==root+'/review/home-profile.json'
    assert meta['readerProfile']==root+'/review/shared-reader.json'
    assert meta['readerPython']==baseline_meta['readerPython']
    assert meta['readerEntry']==baseline_meta['readerEntry']
    assert meta['sdkRoot']==baseline_meta['sdkRoot']
    assert meta['readerMcp']=='1.26.0' and meta['nativeMcpChanged'] is False
    assert meta['publicManifestSha256']==package.manifest_sha256
    assert meta['reviewRef']=='owner-cyony-renewal-owner-window-r10'
    new_home=json.loads(first.files[home_key]);new_reader=json.loads(first.files[reader_key])
    old_home=json.loads(baseline_files[HOME_NAME]);old_reader=json.loads(baseline_files[READER_NAME])
    assert {k:v for k,v in new_home.items() if k not in HOME_KEYS}=={k:v for k,v in old_home.items() if k not in HOME_KEYS}
    assert {k:v for k,v in new_reader.items() if k not in READER_KEYS}=={k:v for k,v in old_reader.items() if k not in READER_KEYS}
    assert new_home['credential_file']==root+'/custody/home.json'
    assert new_home['intent_key_file']==root+'/custody/intent.key'
    assert new_home['journal_directory']==root+'/intents'
    assert new_home['review_ref']=='owner-cyony-renewal-owner-window-r10/private'
    assert new_reader['credential_file']==root+'/custody/context.json'
    assert new_reader['review_ref']=='owner-cyony-renewal-owner-window-r10/shared'
    assert meta['homeProfileSha256']==sha(first.files[home_key])
    assert meta['readerProfileSha256']==sha(first.files[reader_key])
    manifest={name:{'sha256':sha(raw),'bytes':len(raw)} for name,raw in sorted(first.files.items())}
    assert meta['profileManifestSha256']==sha(encoded(manifest))
    descriptor=first.descriptor()
    assert len(descriptor)==26
    assert all(descriptor[name] is False for name in
        ('activated','credentialsCreated','configChanged','oldCustodyTouched'))
    assert dict(package.files)==baseline_files and dict(package.metadata)==baseline_meta


def test_mapping_proxy_blocks_caller_mutation(inputs):
    package=build_package(**inputs)
    profiles=build_renewal_profiles(package,attempt_id='owner-window-r10')
    with pytest.raises(TypeError):profiles.files['extra.json']=b'bad'
    with pytest.raises(TypeError):profiles.metadata['home']='/another/home'


@pytest.mark.parametrize('attempt_id',['','../old','AUpper','two/parts','x'*97,True,None])
def test_invalid_attempt_ids_are_refused(inputs,attempt_id):
    package=build_package(**inputs)
    with pytest.raises(PackageConflict):build_renewal_profiles(package,attempt_id=attempt_id)


def test_a_different_valid_attempt_never_reuses_original_private_paths(inputs):
    package=build_package(**inputs)
    root='/opt/data/'+CLIENT+'/renewals'
    a=build_renewal_profiles(package,attempt_id='owner-window-r10')
    b=build_renewal_profiles(package,attempt_id='owner_window-r11')
    assert a.metadata['root']!=b.metadata['root']
    assert set(a.files)=={CLIENT+'/renewals/owner-window-r10/review/home-profile.json',
        CLIENT+'/renewals/owner-window-r10/review/shared-reader.json'}
    assert set(b.files)=={CLIENT+'/renewals/owner_window-r11/review/home-profile.json',
        CLIENT+'/renewals/owner_window-r11/review/shared-reader.json'}
    for raw in list(a.files.values())+list(b.files.values()):
        for reused in (OLD_HOME_CRED,OLD_READER_CRED,OLD_INTENT,OLD_JOURNAL):
            assert reused.encode() not in raw


@pytest.mark.parametrize('case',['extra-principal','other-project'])
def test_exact_identity_and_project_are_required(inputs,case):
    if case=='extra-principal':inputs['principal_id']='context-cyony-extra'
    else:inputs['project_id']='other-project'
    package=build_package(**inputs);verify_package(package)
    with pytest.raises(PackageConflict):build_renewal_profiles(package,attempt_id='owner-window-r10')


@pytest.mark.parametrize('case',['profile-sha','profile-path'])
def test_tampered_metadata_is_refused_even_if_internally_valid(inputs,case):
    package=build_package(**inputs)
    if case=='profile-sha':
        tampered=replace(package,metadata={**dict(package.metadata),'homeProfileSha256':'0'*64})
    else:
        tampered=replace(package,metadata={**dict(package.metadata),'homeProfile':'/opt/data/outside.json'})
    verify_package(tampered)
    with pytest.raises(PackageConflict):build_renewal_profiles(tampered,attempt_id='owner-window-r10')


@pytest.mark.parametrize('case',['duplicate-keys','wrong-schema','invalid-json','missing-fields'])
def test_malformed_embedded_profile_is_refused_despite_a_recomputed_manifest(inputs,case):
    package=build_package(**inputs)
    files=dict(package.files)
    if case=='duplicate-keys':
        files[HOME_NAME]=(b'{"schema":"onoes-mind-hermes-provider/posix-v1","schema":'
            b'"onoes-mind-hermes-provider/posix-v1","agent_id":"cyony","agent_id":"cyony"}')
    elif case=='invalid-json':
        files[HOME_NAME]=b'{'
    elif case=='missing-fields':
        files[HOME_NAME]=encoded({'schema':'onoes-mind-hermes-provider/posix-v1'})
    else:
        files[HOME_NAME]=encoded({'schema':'onoes-mind-hermes-provider/other-v1'})
    manifest={name:{'sha256':sha(raw),'bytes':len(raw)} for name,raw in sorted(files.items())}
    meta={**dict(package.metadata),'homeProfileSha256':sha(files[HOME_NAME])}
    tampered=replace(package,files=files,metadata=meta,manifest_sha256=sha(encoded(manifest)))
    verify_package(tampered)
    with pytest.raises(PackageConflict):build_renewal_profiles(tampered,attempt_id='owner-window-r10')


def test_builder_is_pure_and_touches_no_filesystem(inputs,monkeypatch):
    package=build_package(**inputs)
    def forbidden(*args,**kwargs):
        raise AssertionError('renewal builder must not touch the filesystem')
    monkeypatch.setattr(pathlib.Path,'open',forbidden)
    monkeypatch.setattr(os,'open',forbidden)
    monkeypatch.setattr(pathlib.Path,'exists',forbidden)
    profiles=build_renewal_profiles(package,attempt_id='owner-window-r10')
    assert all(profiles.descriptor()[name] is False for name in
        ('activated','credentialsCreated','configChanged','oldCustodyTouched'))
    assert len(profiles.files)==2 and len(profiles.metadata)==22
