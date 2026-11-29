"""QFN088 trusted owner helper: materialize ONLY fresh renewal profile files.

Approved immutable public code stays at its original paths. Retained old
custody, intents and profiles are never changed, deleted or moved. New
profiles live under <home>/onoes-mind/cyony/renewals/<attemptId>/review.
No credential or key is generated or delivered. The caller owns the pinned
source/plan, the exclusive maintenance window, the original public
materialization receipt and the held gateway. Running this code is not
activation approval; the receipt never proves model or live-service
acceptance. Any failure leaves the exact partial directory/files retained:
never cleanup, never chmod repair, never retry.
"""
import os
from pathlib import Path
from stat import S_IFDIR,S_IFMT,S_IFREG

from cloud_client_package import CLIENT
from cloud_renewal_profiles import RenewalProfiles,build_renewal_profiles

_ERROR='Renewal profile installation unconfirmed; preserve the fresh directory and evidence'


class RenewalInstallHeld(RuntimeError):pass


def _held():raise RenewalInstallHeld(_ERROR)


def _reject():raise ValueError('renewal install preflight refused')


def _private_directory(path):
    st=os.lstat(path)
    if S_IFMT(st.st_mode)!=S_IFDIR:_reject()
    if st.st_uid!=os.geteuid():_reject()
    if st.st_mode!=0o700|S_IFDIR:_reject()
    if path.resolve(strict=True)!=path:_reject()


def _write_new(path,raw):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        stream=os.fdopen(fd,'wb')
    except Exception:
        try:os.close(fd)
        except OSError:pass
        _reject()
    with stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    st=os.lstat(path)
    if S_IFMT(st.st_mode)!=S_IFREG:_reject()
    if st.st_uid!=os.geteuid() or st.st_nlink!=1:_reject()
    if S_IFMT(st.st_mode)==S_IFREG and st.st_mode!=0o600|S_IFREG:_reject()
    if path.resolve(strict=True)!=path:_reject()
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        if os.read(fd,len(raw)+1)!=raw:_reject()
    finally:
        os.close(fd)


def _sync_directory(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _fresh_empty(path):
    if set(os.listdir(path))!=set():_reject()


def materialize_renewal_profiles(package,profiles,*,assert_public,assert_quiescent):
    """Create one fresh private renewal root with exactly two profile files."""
    try:
        return _materialize(package,profiles,
            assert_public=assert_public,assert_quiescent=assert_quiescent)
    except Exception:
        raise RenewalInstallHeld(_ERROR) from None


def _materialize(package,profiles,*,assert_public,assert_quiescent):
    if os.name!='posix':_reject()
    if type(profiles) is not RenewalProfiles:_reject()
    if not callable(assert_public) or not callable(assert_quiescent):_reject()
    attempt=profiles.metadata['attemptId']
    expected=build_renewal_profiles(package,attempt_id=attempt)
    if set(profiles.files)!=set(expected.files):_reject()
    for name,raw in profiles.files.items():
        if type(raw) is not bytes or raw!=expected.files[name]:_reject()
    if set(profiles.metadata)!=set(expected.metadata):_reject()
    for key,value in profiles.metadata.items():
        want=expected.metadata[key]
        if type(value) is not type(want) or value!=want:_reject()
    home=Path(package.home)
    client=home/CLIENT
    parent=client/'renewals'
    root=Path(expected.metadata['root'])
    if str(root)!=str(parent/attempt):_reject()
    if not root.is_absolute() or '..' in root.parts:_reject()
    if root.resolve(strict=False)!=root:_reject()
    for old in (home,home/'onoes-mind',client):_private_directory(old)
    if parent.is_symlink():_reject()
    if parent.exists():_private_directory(parent)
    if assert_quiescent() is not True or assert_public() is not True:_reject()
    if root.exists():_reject()
    if not parent.exists():
        os.mkdir(parent,0o700)
    os.mkdir(root,0o700)
    for new in (parent,root):_private_directory(new)
    for name in ('custody','intents','review'):
        os.mkdir(root/name,0o700)
        _private_directory(root/name)
    for name in sorted(expected.files):
        candidate=home/name
        if not candidate.is_relative_to(root/'review') or not candidate.name:_reject()
        _write_new(candidate,expected.files[name])
    for directory in (root/'review',root/'custody',root/'intents',root,parent,client):
        _sync_directory(directory)
    if assert_quiescent() is not True or assert_public() is not True:_reject()
    for new in (home,home/'onoes-mind',client,parent,root,
            root/'custody',root/'intents',root/'review'):
        _private_directory(new)
    _fresh_empty(root/'custody')
    _fresh_empty(root/'intents')
    created=sorted(str(root/'review'/Path(name).name) for name in expected.files)
    return {'schema':'onoes-cloud-renewal-profiles-materialized/v1',
        'home':package.home,'attemptId':attempt,'root':str(root),
        'publicManifestSha256':expected.metadata['publicManifestSha256'],
        'profileManifestSha256':expected.metadata['profileManifestSha256'],
        'homeProfileSha256':expected.metadata['homeProfileSha256'],
        'readerProfileSha256':expected.metadata['readerProfileSha256'],
        'createdFiles':created,'publicCodeReused':True,'newCustodyEmpty':True,
        'activated':False,'credentialsCreated':False,'configChanged':False,
        'oldCustodyTouched':False}
