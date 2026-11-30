"""Owner-invoked backup window for an existing Mind store; inactive by default."""
import argparse
from dataclasses import asdict
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

HERE=Path(__file__).resolve().parent
SCHEMA='onoes-mind-existing-backup-window/v1'
DECISION='approve_exact_mind_existing_backup'
WINDOWS_LOCAL='windows-local'
FAILURE_SCHEMA='onoes-mind-backup-failure/v1'
FAILURE_ERROR_TYPE='BackupHeld'
FAILURE_OWN_FILE='project_backup_entry.py'
FAILURE_OWN_FUNCTIONS=frozenset(('require','digest','unique','source_paths','read_profile','checked_profile',
    'writer_gate','preview','windows_backup_password','verify_completed_archive','run_backup','main','<module>'))


def backup_failure_metadata(error):
    """Return fixed own-source frame metadata for a backup failure, or None; never touch IO."""
    try:
        if isinstance(error,SystemExit):return None
        frames=[]
        tb=getattr(error,'__traceback__',None)
        nodes=0
        while tb is not None and nodes<256:
            nodes+=1
            frame=tb.tb_frame
            if frame.f_globals is globals() and frame.f_code.co_filename==__file__:
                name=frame.f_code.co_name
                if name in FAILURE_OWN_FUNCTIONS:
                    line=tb.tb_lineno
                    if type(line) is int and line>0:
                        frames.append(dict(file=FAILURE_OWN_FILE,function=name,line=line))
            tb=tb.tb_next
        if not frames:return None
        return dict(schema=FAILURE_SCHEMA,errorType=FAILURE_ERROR_TYPE,frames=frames[-12:],privateStdioExcluded=True)
    except Exception:return None


def require(ok):
    if not ok: raise ValueError('Mind backup window validation failed; preserve existing files.')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def unique(pairs):
    out={}
    for k,v in pairs:
        require(k not in out);out[k]=v
    return out


def _recovery_source(value=None):
    """Return HERE by default; otherwise require an absolute canonical existing helper-family directory."""
    if value is None:return HERE
    require(type(value) is str and value);path=Path(value)
    require(path.is_absolute() and path.is_dir())
    require(path.resolve(strict=True)==path)
    require((path/'project_backup_entry.py').is_file())
    return path


def source_paths(runtime,*,recovery_source=None):
    require(type(runtime) is dict and set(runtime)=={'python','pwsh','mindSource'})
    base=Path(runtime['mindSource'])
    require(base.is_absolute() and base.resolve()==base and (base/'onoes_mind/__init__.py').is_file())
    paths={Path(runtime['python']).resolve(),Path(runtime['pwsh']).resolve()}
    family=_recovery_source(recovery_source)
    if family==HERE:
        paths.update(p for p in HERE.glob('*.py') if not p.name.startswith('test'))
        paths.update(HERE.glob('*.ps1'))
    else:
        paths.update(p for p in family.glob('*.py') if not p.name.startswith('test'))
        paths.update(family.glob('*.ps1'))
        paths.discard(family/'project_backup_entry.py')
        paths.add(Path(__file__).resolve())
    for pattern in ('*.py','*.mjs','*.ps1','migrations/*.sql'):
        paths.update((base/'onoes_mind').glob(pattern))
    return paths


def read_profile(path,expected_sha):
    require(os.name=='nt');path=Path(path)
    require(path.is_absolute() and path.resolve()==path)
    with path.open('rb') as stream:raw=stream.read(65537)
    require(len(raw)<=65536 and hashlib.sha256(raw).hexdigest()==expected_sha)
    p=json.loads(raw,object_pairs_hook=unique)
    require(type(p) is dict and set(p)-{'archiveCredentialMode','recoverySource'}=={'schema','ownerSid','runtime','sourceHashes','binding',
        'keyEnrollmentPath','authorityBindingPath','historyPath','sourceDirectory','stagingDirectory',
        'rehearsalDirectory','encryptedBackup','archiveTool','attemptPath','resultPath','reviewRef','writerGate'}
        and p['schema']==SCHEMA and p.get('archiveCredentialMode','operator') in ('operator',WINDOWS_LOCAL))
    if 'recoverySource' in p:require(type(p['recoverySource']) is str and p['recoverySource'])
    family=_recovery_source(p.get('recoverySource'))
    pins=p['sourceHashes'];require(type(pins) is dict and {Path(n) for n in pins}==source_paths(p['runtime'],recovery_source=p.get('recoverySource'))
        and all(type(h) is str and re.fullmatch('[a-f0-9]{64}',h) and digest(n)==h for n,h in pins.items())
        and Path(p['runtime']['python']).resolve()==Path(sys.executable).resolve())
    sys.path.insert(0,str(family));sys.path.insert(0,p['runtime']['mindSource'])
    for name,expected in [('onoes_mind',Path(p['runtime']['mindSource'])/'onoes_mind/__init__.py'),
        *[(n,family/(n+'.py')) for n in ('recall_process_candidate','project_backup_candidate',
            'checkpointed_ledger_candidate','checkpoint_candidate','persistent_authority','operator_setup_entry','encrypted_backup_candidate')]]:
        spec=importlib.util.find_spec(name);require(spec is not None and Path(spec.origin).resolve()==expected)
    from onoes_mind.enrollment_store import qualify_private_storage
    from checkpoint_candidate import read_plain
    from project_events_candidate import EventBinding,identifier
    qualify_private_storage(path,kind='file');root=qualify_private_storage(path.parent)
    require(read_plain(path,65536)==raw)
    b=EventBinding(**p['binding']);require(identifier(b.store_id) and identifier(b.environment)
        and type(b.authority_ref) is str and 1<=len(b.authority_ref)<=300)
    sid=subprocess.run([p['runtime']['pwsh'],'-NoLogo','-NoProfile','-NonInteractive','-Command',
        '[Security.Principal.WindowsIdentity]::GetCurrent().User.Value'],capture_output=True,text=True,
        timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    require(sid.returncode==0 and sid.stdout.strip()==p['ownerSid'])
    return p,b,root


def checked_profile(path,expected_sha,approval_path=None):
    p,b,root=read_profile(path,expected_sha)
    from onoes_mind.enrollment_store import qualify_private_storage
    from checkpoint_candidate import read_plain
    database=qualify_private_storage(Path(b.database_path),kind='file')
    require(database.resolve()==database);s=database.stat();require((s.st_dev,s.st_ino)==(b.file_device,b.file_inode))
    require(Path(p['keyEnrollmentPath'])==database.parent/'key-enrollment.json'
        and Path(p['authorityBindingPath'])==database.parent/'checkpoint-authority-binding.json'
        and Path(p['historyPath'])==Path(str(database)+'.deletions.jsonl'))
    for name in ('keyEnrollmentPath','authorityBindingPath','historyPath'):qualify_private_storage(Path(p[name]),kind='file')
    folders=[qualify_private_storage(Path(p[n])) for n in ('sourceDirectory','stagingDirectory','rehearsalDirectory')]
    require(all(not any(f.iterdir()) and f.is_absolute() and f.resolve()==f
        and not f.is_relative_to(database.parent) and not database.parent.is_relative_to(f) for f in folders)
        and all(not a.is_relative_to(b) and not b.is_relative_to(a) for i,a in enumerate(folders) for b in folders[i+1:]))
    outputs=[Path(p[n]) for n in ('attemptPath','resultPath')]
    if p.get('archiveCredentialMode')==WINDOWS_LOCAL:
        outputs.append(Path(p['resultPath']).with_suffix('.archive.dpapi'))
    require(len(set(outputs))==len(outputs) and all(n.is_absolute() and n.parent==root and n.resolve()==n and not os.path.lexists(n) for n in outputs))
    archive=Path(p['encryptedBackup']);require(archive.is_absolute() and archive.suffix.lower()=='.7z'
        and archive.parent.is_dir() and archive.resolve()==archive and not os.path.lexists(archive)
        and all(not archive.is_relative_to(f) for f in [database.parent,*folders]))
    from encrypted_backup_candidate import TOOL_SHA256
    require(digest(p['archiveTool'])==TOOL_SHA256 and Path(p['archiveTool']).resolve()==Path(p['archiveTool']))
    require(type(p['reviewRef']) is str and 1<=len(p['reviewRef'])<=240 and not re.search(r'[\x00-\x1f\x7f]',p['reviewRef']))
    writer_gate(p,b)
    if approval_path is not None:
        a=json.loads(read_plain(qualify_private_storage(Path(approval_path),kind='file'),65536),object_pairs_hook=unique)
        require(a==dict(decision=DECISION,ownerSid=p['ownerSid'],profileSha256=expected_sha,
            storeId=b.store_id,environment=b.environment,reviewRef=p['reviewRef']))
    return p,b


def writer_gate(p,b):
    import recall_process_candidate as roles
    from onoes_mind.enrollment_store import qualify_private_storage
    gate=p['writerGate'];require(type(gate) is dict and set(gate)=={'kind','attemptPath','readyPath','profileSha256'}
        and gate['kind'] in ('not_started','stopped') and type(gate['profileSha256']) is str
        and re.fullmatch('[a-f0-9]{64}',gate['profileSha256']))
    a,r=Path(gate['attemptPath']),Path(gate['readyPath'])
    require(a!=r and all(n.is_absolute() and n.resolve()==n and n.parent.is_dir() for n in (a,r)))
    if gate['kind']=='not_started':require(not os.path.lexists(a) and not os.path.lexists(r));return
    for n in (a,r):qualify_private_storage(n,kind='file')
    attempt=roles.plain_json(a);ready=roles.plain_json(r)
    require(attempt.get('schema')=='onoes-mind-project-service-attempt/v1' and attempt.get('state')=='started'
        and ready.get('schema')=='onoes-mind-project-service-owner/v1' and ready.get('state')=='stopped'
        and ready.get('storeId')==b.store_id and ready.get('environment')==b.environment
        and all(attempt.get(n)==ready.get(n) for n in ('profileSha256','runId','pid','creationTicks'))
        and attempt.get('profileSha256')==gate['profileSha256']
        and type(attempt.get('runId')) is str and re.fullmatch('[A-Za-z0-9:_-]{1,100}',attempt['runId'])
        and ready.get('scopeId')=='project/onoes-mind/shared'
        and type(attempt.get('pid')) is int and attempt['pid']>0
        and type(attempt.get('creationTicks')) is int and attempt['creationTicks']>0
        and not roles.same_process_alive(attempt['pid'],attempt['creationTicks']))


def preview(path,sha):
    p,b=checked_profile(path,sha)
    return dict(schema=SCHEMA,ready=True,storeId=b.store_id,environment=b.environment,
        encryptedBackup=p['encryptedBackup'],createsNothing=True,keysRead=False,sourceLedgerOpened=False,
        sourcePins=len(p['sourceHashes']),writerGate=p['writerGate']['kind'],
        archiveCredentialMode=p.get('archiveCredentialMode','operator'))


def windows_backup_password(path,profile_sha,*,create=False):
    """Use a sealed per-archive secret on the same Windows account."""
    from checkpoint_candidate import read_plain
    from encrypted_backup_candidate import save_new
    from onoes_mind.enrollment_store import qualify_private_storage
    from onoes_mind.runtime_keys import _crypt

    require(type(profile_sha) is str and re.fullmatch('[a-f0-9]{64}',profile_sha))
    destination=Path(path)
    entropy=hashlib.sha256(b'onoes-mind/local-archive/v1\0'+bytes.fromhex(profile_sha)).digest()
    if create:
        qualify_private_storage(destination.parent)
        password=secrets.token_hex(32)
        save_new(destination,_crypt(password.encode('ascii'),entropy,protect=True))
    data=read_plain(qualify_private_storage(destination,kind='file'),2048)
    recovered=_crypt(data,entropy,protect=False).decode('ascii')
    require(re.fullmatch('[a-f0-9]{64}',recovered) and (not create or recovered==password))
    return recovered


def verify_completed_archive(path,sha):
    """Reopen a completed Windows-local archive in memory without the live ledger."""
    profile,binding,root=read_profile(path,sha)
    from checkpoint_candidate import SnapshotReceipt,read_plain
    from encrypted_backup_candidate import decode_bundle
    from onoes_mind.enrollment_store import qualify_private_storage

    def read_receipt(filename):
        return json.loads(read_plain(qualify_private_storage(filename,kind='file'),65536),object_pairs_hook=unique)

    require(profile.get('archiveCredentialMode')==WINDOWS_LOCAL)
    attempt_path=Path(profile['attemptPath'])
    result_path=Path(profile['resultPath'])
    require(attempt_path!=result_path and attempt_path.parent==result_path.parent==root)
    attempt,result=read_receipt(attempt_path),read_receipt(result_path)
    require(attempt.get('schema')==SCHEMA and attempt.get('profileSha256')==sha
        and attempt.get('state')==attempt.get('phase')=='complete')
    archive=Path(profile['encryptedBackup'])
    custody=result_path.with_suffix('.archive.dpapi')
    require(archive.is_absolute() and archive.suffix.lower()=='.7z'
        and result.get('archive')==str(archive) and result.get('archiveCredentialPath')==str(custody)
        and result.get('archiveCredentialMode')==WINDOWS_LOCAL and result.get('windowSchema')==SCHEMA
        and result.get('profileSha256')==sha and result.get('status')=='backup_complete_inactive'
        and result.get('archiveRehearsal')=='PASS' and result.get('projectReceiptReadback')=='PASS'
        and (result.get('storeId'),result.get('environment'))==(binding.store_id,binding.environment))
    publication=result.get('archivePublication')
    if publication is None:
        export=read_receipt(Path(profile['stagingDirectory'])/'archive-export-receipt.json')
        require(export.get('archive')==str(archive) and export.get('archiveSha256')==result.get('archiveSha256'))
        publication=export['publication']
    published=SnapshotReceipt(**publication)
    require((published.store_id,published.environment)==(binding.store_id,binding.environment))
    password=windows_backup_password(custody,sha)
    try:
        files=decode_bundle(archive,profile['archiveTool'],password,result.get('archiveSha256'),published)
        require(hashlib.sha256(files['snapshot.sqlite']).hexdigest()==published.database_sha256
            and hashlib.sha256(files['snapshot.sqlite.meta']).hexdigest()==published.metadata_sha256
            and read_receipt(result_path)==result and read_receipt(attempt_path)==attempt)
    finally:password=None
    return dict(status='archive_verified',archive=str(archive),entriesVerified=len(files),
        archiveCredentialMode=WINDOWS_LOCAL,sourceLedgerOpened=False,currentAuthorityQualified=False)


def run_backup(path,sha,approval_path,password=None):
    p,b=checked_profile(path,sha,approval_path)
    import recall_process_candidate as roles
    from checkpoint_candidate import publish_snapshot_candidate,read_plain
    from checkpointed_ledger_candidate import CheckpointedLedgerCandidate
    from persistent_authority import AuthorityBinding,PersistentAuthorityCandidate
    from onoes_mind.runtime_keys import unprotect_runtime_keys
    from project_backup_candidate import archive_prepared_project_backup
    from encrypted_backup_candidate import password_bytes,save_new
    local=p.get('archiveCredentialMode')==WINDOWS_LOCAL
    if local:require(password is None)
    else:password_bytes(password)
    record=dict(schema=SCHEMA,profileSha256=sha,pid=os.getpid(),
        creationTicks=roles.current_ticks(),state='started',phase='keys')
    roles.private_new_json(p['attemptPath'],record)
    def phase(name,state='started'):
        # Retain only a password-free phase on the exact exclusive owned attempt.
        from onoes_mind.enrollment_store import qualify_private_storage
        target=qualify_private_storage(Path(p['attemptPath']),kind='file')
        with target.open('r+',encoding='utf-8') as marker:
            require(json.load(marker)==record)
            record.update(phase=name,state=state);marker.seek(0);json.dump(record,marker)
            marker.truncate();marker.flush();os.fsync(marker.fileno())
    ledger=keys=None
    try:
        writer_gate(p,b)
        if local:
            phase('archive_custody')
            custody=Path(p['resultPath']).with_suffix('.archive.dpapi')
            password=windows_backup_password(custody,sha,create=True)
        package=json.loads(read_plain(Path(p['keyEnrollmentPath']),16384),object_pairs_hook=unique)
        require(set(package)=={'schema','storeId','environment','recovery_envelope','runtime_envelope'}
            and package['schema']=='onoes-mind-key-enrollment/v1' and package['storeId']==b.store_id
            and package['environment']==b.environment)
        authority=PersistentAuthorityCandidate(AuthorityBinding(**roles.plain_json(p['authorityBindingPath'])))
        keys=unprotect_runtime_keys(package['runtime_envelope'],store_id=b.store_id,environment_id=b.environment)
        ledger=CheckpointedLedgerCandidate(b.database_path,p['historyPath'],authority,store_id=b.store_id,
            environment=b.environment,**keys)
        source=Path(p['sourceDirectory'])
        phase('snapshot')
        publication=publish_snapshot_candidate(ledger,source/'project-snapshot.sqlite',authority,
            store_id=b.store_id,environment=b.environment)
        ledger.close();ledger=None;keys=None
        save_new(source/'encrypted-key-enrollment.json',(json.dumps(package)+'\n').encode());package=None
        save_new(source/'snapshot-deletion-history.jsonl',read_plain(Path(p['historyPath']),4*1024*1024))
        phase('archive')
        result=archive_prepared_project_backup(source,p['stagingDirectory'],p['rehearsalDirectory'],
            p['encryptedBackup'],p['archiveTool'],password,publication=publication,authority=authority,
            review_ref=p['reviewRef'])
        writer_gate(p,b)
        require(digest(path)==sha and all(digest(n)==h for n,h in p['sourceHashes'].items()))
        stat=Path(b.database_path).stat();require((stat.st_dev,stat.st_ino)==(b.file_device,b.file_inode))
        result.update(windowSchema=SCHEMA,profileSha256=sha,status='backup_complete_inactive',
            sourceLedgerOpened=True,newKeysCreated=False,newCredentialsCreated=False,serviceStarted=False)
        if local:
            result.update(archiveCredentialMode=WINDOWS_LOCAL,archiveCredentialPath=str(custody),
                archivePublication=asdict(publication))
        phase('result')
        roles.private_new_json(p['resultPath'],result)
        phase('complete','complete')
        return result
    except Exception:
        # No guessed cleanup, retry, secret-bearing exception text or false success.
        try:phase(record['phase'],'failed_outcome_unknown')
        except Exception:pass
        raise RuntimeError('Backup did not complete. Preserve this attempt and its artifacts for review; do not rerun.') from None
    finally:
        if ledger is not None:ledger.close()
        keys=password=None


def main(argv=None):
    parser=argparse.ArgumentParser(description='Preview or explicitly back up an existing Mind store; never initializes one.')
    parser.add_argument('--profile',required=True);parser.add_argument('--sha',required=True)
    parser.add_argument('--approval')
    actions=parser.add_mutually_exclusive_group()
    actions.add_argument('--run',action='store_true')
    actions.add_argument('--verify-archive',action='store_true')
    a=parser.parse_args(argv)
    if a.verify_archive:
        require(a.approval is None)
        print(json.dumps(verify_completed_archive(a.profile,a.sha),indent=2));return 0
    if not a.run:print(json.dumps(preview(a.profile,a.sha),indent=2));return 0
    require(a.approval is not None)
    profile,_=checked_profile(a.profile,a.sha,a.approval)
    from project_backup_candidate import prompt_archive_password
    password=None
    try:
        if profile.get('archiveCredentialMode')==WINDOWS_LOCAL:
            print('Backing up Mind with Windows account protection. No password entry is needed.',flush=True)
        else:
            print('Backing up the existing Mind store. Enter your saved archive password locally. Access remains unchanged.',flush=True)
            password=prompt_archive_password()
        result=run_backup(a.profile,a.sha,a.approval,password)
        print('Backup COMPLETE. Encrypted backup and recovery readback passed.')
        print('Encrypted backup: '+result['archive'])
        return 0
    finally:password=None


if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as error:
        print('Backup did not complete. Keep this window and its artifacts for Nims. Do not rerun or share a password.',file=sys.stderr)
        metadata=backup_failure_metadata(error)
        if metadata is not None:print(json.dumps(metadata,sort_keys=True),file=sys.stderr)
        raise SystemExit(1)
