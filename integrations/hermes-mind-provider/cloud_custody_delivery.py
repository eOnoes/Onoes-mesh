"""Owner-only private credential delivery primitive; no SSH, CLI or issuance.

The caller supplies newly approved credentials over the pinned SSH channel and
records a protected attempt before sending. An uncertain reply is inspected,
never resent blindly. No existing file is overwritten or removed.
"""
import json
import os
from pathlib import Path
import stat

from cloud_client_package import CLIENT,verify_package,encoded,sha,require
from onoes_mind.agent_home import _HOME_TOKEN
from onoes_mind.posix_home_state import PosixHomeCredential,_directory,_read_private
from onoes_mind.remote_project_tool import PosixContextCredential,CONTEXT_TOKEN


def provision(package,*,home_token,reader_token,intent_key):
    verify_package(package)
    require(os.name=='posix' and isinstance(home_token,str) and _HOME_TOKEN.fullmatch(home_token)
        and isinstance(reader_token,str) and CONTEXT_TOKEN.fullmatch(reader_token)
        and type(intent_key) is bytes and len(intent_key)==32)
    home=Path(package.home)
    # Verify the complete independently pinned public package before trusting
    # its profile paths. No configuration or permission is changed here.
    require(verify_public_files(package) is True)
    hp=json.loads(package.files[CLIENT+'/review/home-profile.json'])
    rp=json.loads(package.files[CLIENT+'/review/shared-reader.json'])
    require(hp['agent_id']=='cyony' and rp['principal_id']=='context-cyony'
        and rp['project_id']=='onoes-mesh')
    custody=home/CLIENT/'custody';_,custody_id=_directory(custody)
    intents=home/CLIENT/'intents';_directory(intents)
    require(not any(custody.iterdir()) and not any(intents.iterdir()))
    values={
        'home.json':encoded({'schema':'onoes-mind/posix-home-credential/v1','agent_id':'cyony',
            'binding_sha256':hp['home_binding_sha256'],'token':home_token}),
        'context.json':encoded({'schema':'onoes-mind/posix-context-credential/v1',
            'principal_id':'context-cyony','binding_sha256':rp['binding_sha256'],'token':reader_token}),
        'intent.key':intent_key}
    for name,raw in values.items():
        require(_directory(custody)[1]==custody_id)
        fd=os.open(custody/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
    fd=os.open(custody,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    require(PosixHomeCredential(custody/'home.json',agent_id='cyony',
        binding_sha256=hp['home_binding_sha256']).read()==home_token)
    require(PosixContextCredential(custody/'context.json',principal_id='context-cyony',
        binding_sha256=rp['binding_sha256']).read()==reader_token)
    require(_read_private(custody/'intent.key',32,custody_id)[0]==intent_key)
    return {'schema':'onoes-cloud-custody-delivery/v1','agentId':'cyony','readerPrincipal':'context-cyony',
        'packageManifestSha256':package.manifest_sha256,'files':{n:sha(v) for n,v in values.items()},
        'sdkReadbackVerified':True,'configChanged':False,'modelCalls':0,'credentialsPrinted':False}


def verify_public_files(package):
    """Re-verify every pinned public package file at its canonical path.

    Same private-parent identity, NOFOLLOW, uid, 0600, single-link, size,
    byte-equality and stability fingerprint as first-time provisioning.
    Returns True only; performs no create, remove or permission change.
    """
    verify_package(package)
    require(os.name=='posix')
    home=Path(package.home)
    for name,raw in package.files.items():
        path=home/name;require(path.resolve(strict=True)==path)
        _,parent_id=_directory(path.parent)
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
        with os.fdopen(fd,'rb') as stream:
            before=os.fstat(stream.fileno())
            require(stat.S_ISREG(before.st_mode) and stat.S_IMODE(before.st_mode)==0o600
                and before.st_uid==os.geteuid() and before.st_nlink==1 and before.st_size==len(raw))
            actual=stream.read(len(raw)+1);after=os.fstat(stream.fileno())
        fingerprint=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
        require(_directory(path.parent)[1]==parent_id and actual==raw
            and fingerprint(before)==fingerprint(after)==fingerprint(path.lstat()))
    return True


class RenewalDeliveryHeld(RuntimeError):pass


def provision_renewal(package,profiles,materialization_receipt,*,home_token,reader_token,intent_key):
    """Deliver fresh renewal credentials into the new attempt custody only.

    Retained old custody, intents and profiles are never read, written or
    removed. Any uncertainty yields one generic held error and preserves the
    exact partial fresh files: no cleanup, no chmod repair, no retry. This
    module is not an issuance or activation authority.
    """
    try:
        return _provision_renewal(package,profiles,materialization_receipt,
            home_token=home_token,reader_token=reader_token,intent_key=intent_key)
    except Exception:
        raise RenewalDeliveryHeld(
            'Renewal credential delivery unconfirmed; preserve custody and evidence') from None


def _provision_renewal(package,profiles,materialization_receipt,*,home_token,reader_token,intent_key):
    # Lazy import so the original first-time module still imports on its own.
    from cloud_renewal_profiles import RenewalProfiles,build_renewal_profiles
    require(os.name=='posix')
    require(type(home_token) is str and _HOME_TOKEN.fullmatch(home_token)
        and type(reader_token) is str and CONTEXT_TOKEN.fullmatch(reader_token)
        and type(intent_key) is bytes and len(intent_key)==32)
    require(type(profiles) is RenewalProfiles)
    attempt=profiles.metadata['attemptId']
    expected=build_renewal_profiles(package,attempt_id=attempt)
    require(set(profiles.files)==set(expected.files))
    for name,raw in profiles.files.items():
        require(type(raw) is bytes and raw==expected.files[name])
    require(set(profiles.metadata)==set(expected.metadata))
    for key,value in profiles.metadata.items():
        want=expected.metadata[key]
        require(type(value) is type(want) and value==want)
    receipt_keys={'schema','home','attemptId','root','publicManifestSha256',
        'profileManifestSha256','homeProfileSha256','readerProfileSha256',
        'createdFiles','publicCodeReused','newCustodyEmpty','activated',
        'credentialsCreated','configChanged','oldCustodyTouched'}
    require(type(materialization_receipt) is dict
        and set(materialization_receipt)==receipt_keys)
    meta=expected.metadata
    root=Path(meta['root'])
    want={
        'schema':'onoes-cloud-renewal-profiles-materialized/v1','home':meta['home'],
        'attemptId':meta['attemptId'],'root':str(root),
        'publicManifestSha256':meta['publicManifestSha256'],
        'profileManifestSha256':meta['profileManifestSha256'],
        'homeProfileSha256':meta['homeProfileSha256'],
        'readerProfileSha256':meta['readerProfileSha256'],
        'createdFiles':sorted(str(root/'review'/Path(name).name) for name in expected.files),
        'publicCodeReused':True,'newCustodyEmpty':True,'activated':False,
        'credentialsCreated':False,'configChanged':False,'oldCustodyTouched':False}
    for key,value in want.items():
        got=materialization_receipt[key]
        require(type(got) is type(value) and got==value)
    require(all(type(path) is str for path in materialization_receipt['createdFiles']))
    require(verify_public_files(package) is True)
    fresh={Path(package.home)/name:raw for name,raw in expected.files.items()}
    # Verify the two fresh generated profile files on disk using the expected
    # (rebuilt) paths, then parse bindings from those actual verified bytes.
    profile_raw={}
    for path,raw in fresh.items():
        require(path.is_absolute() and path.resolve(strict=True)==path)
        _,parent_id=_directory(path.parent)
        check=_read_private(path,len(raw),parent_id)[0]
        require(check==raw)
        profile_raw[str(path)]=raw
    home_name=next(n for n in profile_raw if n.endswith('/home-profile.json'))
    reader_name=next(n for n in profile_raw if n.endswith('/shared-reader.json'))
    hp=json.loads(profile_raw[home_name])
    rp=json.loads(profile_raw[reader_name])
    require(hp['agent_id']=='cyony' and rp['principal_id']=='context-cyony'
        and rp['project_id']=='onoes-mesh')
    custody=Path(meta['custodyDirectory']);_,custody_id=_directory(custody)
    intents=Path(meta['intentDirectory']);_directory(intents)
    require(not any(custody.iterdir()) and not any(intents.iterdir()))
    values={
        'home.json':encoded({'schema':'onoes-mind/posix-home-credential/v1','agent_id':'cyony',
            'binding_sha256':hp['home_binding_sha256'],'token':home_token}),
        'context.json':encoded({'schema':'onoes-mind/posix-context-credential/v1',
            'principal_id':'context-cyony','binding_sha256':rp['binding_sha256'],'token':reader_token}),
        'intent.key':intent_key}
    for name,raw in values.items():
        require(_directory(custody)[1]==custody_id)
        fd=os.open(custody/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
    fd=os.open(custody,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
    require(PosixHomeCredential(custody/'home.json',agent_id='cyony',
        binding_sha256=hp['home_binding_sha256']).read()==home_token)
    require(PosixContextCredential(custody/'context.json',principal_id='context-cyony',
        binding_sha256=rp['binding_sha256']).read()==reader_token)
    require(_read_private(custody/'intent.key',32,custody_id)[0]==intent_key)
    require(verify_public_files(package) is True)
    for path,raw in fresh.items():
        _,parent_id=_directory(path.parent)
        require(_read_private(path,len(raw),parent_id)[0]==raw)
    require(not any(intents.iterdir()))
    return {'schema':'onoes-cloud-renewal-custody-delivery/v1','agentId':'cyony',
        'readerPrincipal':'context-cyony','attemptId':meta['attemptId'],
        'publicManifestSha256':meta['publicManifestSha256'],
        'profileManifestSha256':meta['profileManifestSha256'],
        'files':{n:sha(v) for n,v in values.items()},
        'sdkReadbackVerified':True,'configChanged':False,'modelCalls':0,
        'credentialsPrinted':False,'oldCustodyTouched':False}
