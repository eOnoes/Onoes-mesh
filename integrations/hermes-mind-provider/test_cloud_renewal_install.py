"""QFN088 synthetic POSIX private-directory install checks (no live services).

These tests use ONLY synthetic disposable homes under pytest tmp_path with
sentinel files. The owner callbacks merely re-read sentinels/config and
return True; they do NOT stand for full installed-client, gateway or MCP
qualification. No real SDK credentials, no live homes, no production paths.
"""
import os
from pathlib import Path

import pytest

from cloud_client_package import build_package
from cloud_renewal_profiles import RenewalProfiles,build_renewal_profiles
from cloud_renewal_install import (RenewalInstallHeld,materialize_renewal_profiles)
from test_cloud_client_package import inputs

pytestmark=pytest.mark.skipif(os.name!='posix',
    reason='Actual POSIX private-directory install')

CLIENT='onoes-mind/cyony'
ATTEMPT='synthetic-r10'
RECEIPT_KEYS={'schema','home','attemptId','root','publicManifestSha256',
    'profileManifestSha256','homeProfileSha256','readerProfileSha256',
    'createdFiles','publicCodeReused','newCustodyEmpty','activated',
    'credentialsCreated','configChanged','oldCustodyTouched'}


def _mkdir(path,mode=0o700):
    path.mkdir(mode=0o700)
    os.chmod(path,mode)


def _file(path,raw):
    path.write_bytes(raw)


def _snapshot(root):
    state={}
    for path in sorted(root.rglob('*')):
        st=path.lstat()
        entry={'mode':st.st_mode,'uid':st.st_uid}
        if path.is_symlink():entry['link']=os.readlink(path)
        elif path.is_file():entry['bytes']=path.read_bytes()
        elif path.is_dir():entry['dir']=True
        state[str(path)]=entry
    return state


def make_case(tmp_path,inputs):
    home=tmp_path/'synthetic-home'
    _mkdir(home)
    _mkdir(home/'onoes-mind')
    client=home/CLIENT
    _mkdir(client)
    for old in ('custody','intents','review'):
        _mkdir(client/old)
    _file(client/'custody'/'home.json',b'old custody sentinel')
    _file(client/'intents'/'journal.txt',b'old intent sentinel')
    _file(client/'review'/'home-profile.json',b'old public profile sentinel')
    _file(home/'config.yaml',b'owner config sentinel')
    inputs=dict(inputs)
    inputs['home']=str(home)
    package=build_package(**inputs)
    profiles=build_renewal_profiles(package,attempt_id=ATTEMPT)
    def assert_public():
        want={client/'custody'/'home.json':b'old custody sentinel',
            client/'intents'/'journal.txt':b'old intent sentinel',
            client/'review'/'home-profile.json':b'old public profile sentinel',
            home/'config.yaml':b'owner config sentinel'}
        return all(path.read_bytes()==raw for path,raw in want.items())
    calls=[]
    def assert_quiescent():
        calls.append(len(calls))
        return True
    return home,client,package,profiles,assert_public,assert_quiescent,calls


def test_success_materializes_exactly_two_profiles_below_fresh_root(inputs,tmp_path):
    home,client,package,profiles,public,quiescent,calls=make_case(tmp_path,inputs)
    before=_snapshot(home)
    receipt=materialize_renewal_profiles(package,profiles,
        assert_public=public,assert_quiescent=quiescent)
    assert set(receipt)==RECEIPT_KEYS
    assert receipt['schema']=='onoes-cloud-renewal-profiles-materialized/v1'
    assert receipt['home']==str(home) and receipt['attemptId']==ATTEMPT
    assert receipt['publicManifestSha256']==package.manifest_sha256
    for key in ('profileManifestSha256','homeProfileSha256','readerProfileSha256'):
        assert receipt[key]==profiles.metadata[key]
    assert receipt['publicCodeReused'] is True and receipt['newCustodyEmpty'] is True
    for flag in ('activated','credentialsCreated','configChanged','oldCustodyTouched'):
        assert receipt[flag] is False
    root=Path(receipt['root'])
    assert root==client/'renewals'/ATTEMPT
    names=sorted(profiles.files)
    assert receipt['createdFiles']==[str(root/'review'/Path(n).name) for n in names]
    for name in names:
        path=home/name
        assert path.read_bytes()==profiles.files[name]
        assert path.lstat().st_mode==0o600|0o100000
    for directory in (root,root/'custody',root/'intents',root/'review',
            client/'renewals'):
        assert directory.lstat().st_mode==0o700|0o40000
    assert sorted(os.listdir(root/'custody'))==[]
    assert sorted(os.listdir(root/'intents'))==[]
    for sentinel in ('custody/home.json','intents/journal.txt','review/home-profile.json'):
        path=client/sentinel
        assert path.lstat().st_mode==before[str(path)]['mode']
        assert path.read_bytes()==before[str(path)]['bytes']
    config=home/'config.yaml'
    assert config.read_bytes()==b'owner config sentinel'
    assert len(calls)>=2
    assert all(str(home/n).startswith(str(root)) for n in names)


def test_replay_after_success_refuses_and_retains_everything(inputs,tmp_path):
    home,client,package,profiles,public,quiescent,_=make_case(tmp_path,inputs)
    materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)
    assert _snapshot(home)==before


@pytest.mark.parametrize('tamper',['metadata-root','file-bytes','metadata-value'])
def test_tampered_profiles_refuse_before_any_write_or_callback(inputs,tmp_path,tamper):
    home,client,package,profiles,public,quiescent,calls=make_case(tmp_path,inputs)
    if tamper=='metadata-root':
        meta=dict(profiles.metadata);meta['root']='/tmp/outside'
        profiles=RenewalProfiles(profiles.files,meta)
    elif tamper=='file-bytes':
        files=dict(profiles.files)
        files[sorted(files)[0]]=b'tampered profile bytes'
        profiles=RenewalProfiles(files,profiles.metadata)
    else:
        meta=dict(profiles.metadata);meta['profileManifestSha256']='f'*64
        profiles=RenewalProfiles(profiles.files,meta)
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)
    assert not (client/'renewals').exists()
    assert calls==[]
    assert _snapshot(home)==before


@pytest.mark.parametrize('variant',['directory','file','symlink-to-dir','broken-symlink'])
def test_existing_root_collision_is_refused_without_following_links(inputs,tmp_path,variant):
    home,client,package,profiles,public,quiescent,_=make_case(tmp_path,inputs)
    parent=client/'renewals'
    _mkdir(parent)
    root=parent/ATTEMPT
    other=parent/'other-attempt'
    other.mkdir(mode=0o700)
    _file(other/'keep.bin',b'other attempt stays')
    if variant=='directory':root.mkdir(mode=0o700)
    elif variant=='file':_file(root,b'existing file stays')
    elif variant=='symlink-to-dir':os.symlink(other,root)
    else:os.symlink(parent/'never-existed',root)
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)
    assert _snapshot(home)==before
    assert other.is_dir() and (other/'keep.bin').read_bytes()==b'other attempt stays'


@pytest.mark.parametrize('variant',['symlink','mode-0755'])
def test_unsafe_renewals_parent_refused_without_repair(inputs,tmp_path,variant):
    home,client,package,profiles,public,quiescent,_=make_case(tmp_path,inputs)
    parent=client/'renewals'
    outside=tmp_path/'outside-shared'
    outside.mkdir(mode=0o700)
    if variant=='symlink':os.symlink(outside,parent)
    else:_mkdir(parent,0o755)
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)
    assert _snapshot(home)==before
    if variant=='symlink':assert parent.is_symlink() and os.readlink(parent)==str(outside)


@pytest.mark.parametrize('answer',[False,1,None])
def test_owner_checks_require_exact_true_before_writes(inputs,tmp_path,answer):
    home,client,package,profiles,public,quiescent,_=make_case(tmp_path,inputs)
    def weak():
        return answer
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=weak)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=weak,assert_quiescent=quiescent)
    assert not (client/'renewals').exists()
    assert _snapshot(home)==before


def test_post_write_public_check_failure_retains_files_without_cleanup(inputs,tmp_path):
    home,client,package,profiles,public,quiescent,calls=make_case(tmp_path,inputs)
    counter=[]
    def flaky_public():
        counter.append(len(counter))
        return public() and len(counter)==1
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=flaky_public,assert_quiescent=quiescent)
    root=client/'renewals'/ATTEMPT
    assert root.is_dir()
    assert len(counter)==2
    for name in sorted(profiles.files):
        assert (home/name).read_bytes()==profiles.files[name]
    for sentinel in ('custody/home.json','intents/journal.txt','review/home-profile.json'):
        path=client/sentinel
        assert path.read_bytes()==before[str(path)]['bytes']
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)


def test_late_write_failure_keeps_confirmed_first_file(inputs,tmp_path,monkeypatch):
    home,client,package,profiles,public,quiescent,_=make_case(tmp_path,inputs)
    import cloud_renewal_install as installer
    actual=installer._write_new
    def wrapper(path,raw):
        actual(path,raw)
        raise OSError('synthetic-after-write')
    monkeypatch.setattr(installer,'_write_new',wrapper)
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)
    monkeypatch.setattr(installer,'_write_new',actual)
    root=client/'renewals'/ATTEMPT
    assert root.is_dir() and (root/'review').is_dir()
    written=sorted((root/'review').iterdir())
    assert len(written)==1
    assert written[0].read_bytes()==profiles.files[sorted(profiles.files)[0]]
    for sentinel in ('custody/home.json','intents/journal.txt','review/home-profile.json'):
        path=client/sentinel
        assert path.read_bytes()==before[str(path)]['bytes']
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)


def test_world_writable_old_client_is_refused_without_chmod_repair(inputs,tmp_path):
    home,client,package,profiles,public,quiescent,_=make_case(tmp_path,inputs)
    os.chmod(client,0o755)
    before=_snapshot(home)
    with pytest.raises(RenewalInstallHeld):
        materialize_renewal_profiles(package,profiles,assert_public=public,assert_quiescent=quiescent)
    assert client.lstat().st_mode==0o755|0o40000
    assert not (client/'renewals').exists()
    assert _snapshot(home)==before
