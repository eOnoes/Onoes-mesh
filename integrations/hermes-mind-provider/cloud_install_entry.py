"""Owner-approved finite cloud enrollment, using the existing native controls.

Inactive on import. No agent/model calls, scheduler, PC restart, retry or direct
database writes. Source/runtime swaps happen only after authoritative retirement;
unknown transport or partial actor startup holds before revocation/restoration.
"""
from copy import deepcopy
import ast,base64,hashlib,importlib.util,json,os,re,secrets,subprocess,sys,traceback
from pathlib import Path

DECISION='approve_cyony_private_home_and_mesh_reader'
LEGACY_DECISION='approve_cyony_private_home_and_mesh_reader_with_exact_legacy_case_policy'
TASK='ONOes Mesh Workroom Recovery'


class InstallHeld(RuntimeError):pass


def require(ok):
    if not ok:raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    path=Path(path);require(path.is_absolute() and path.resolve(strict=True)==path and path.stat().st_size<=1048576)
    def unique(pairs):
        result={}
        for key,value in pairs:require(key not in result);result[key]=value
        return result
    value=json.loads(path.read_bytes(),object_pairs_hook=unique);require(type(value) is dict)
    return value


def save(path,value,*,raw=False):
    from onoes_mind.enrollment_store import qualify_private_storage
    path=Path(path);qualify_private_storage(path.parent)
    body=value if raw else json.dumps(value,sort_keys=True,allow_nan=False).encode()
    with path.open('xb') as stream:stream.write(body);stream.flush();os.fsync(stream.fileno())
    qualify_private_storage(path,kind='file')


def load(path,name,pin):
    path=Path(path);require(path.resolve(strict=True)==path and digest(path)==pin)
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
    return module


def _validated(action):
    """Malformed gate input becomes a sanitized hold; never echo input data."""
    try:return action()
    except (InstallHeld,ValueError,OSError,OverflowError,TypeError,AttributeError,KeyError,IndexError,ImportError):
        raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts') from None


def _qualify_renewal_owner_contract(plan,owner,authorization):
    """Pure metadata binding for the renewal child owner grant; no file access.

    This is the child owner grant, distinct from the master v3 grant and the
    legacy case descriptor; nothing here resolves, reads or translates an old
    grant. Malformed shapes become a sanitized hold via _validated.
    """
    return _validated(lambda:_qualify_renewal_owner_contract_metadata(plan,owner,authorization))


def _qualify_renewal_owner_contract_metadata(plan,owner,authorization):
    def held():raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')
    def nonempty(value):return type(value) is str and value!=''
    def hash64(value):return type(value) is str and re.fullmatch('[a-f0-9]{64}',value) is not None
    if type(plan) is not dict or type(owner) is not dict or type(authorization) is not dict:held()
    require(plan['schema']=='onoes-cloud-renewal-window/v1')
    require(owner['schema']=='onoes-cloud-owner-renewal-operation/v1')
    require(owner['workspace']==plan['workspace'] and owner['sdk']==plan['sdk']
        and owner['evidence']==plan['evidence']['owner'])
    access=owner['access'];require(type(access) is dict)
    require(access=={'agentId':'cyony','privateScope':'agent/cyony/private',
        'readerPrincipal':'context-cyony','sharedProject':'onoes-mesh','sharedReadOnly':True,
        'curatedSources':[]})
    require(type(access['sharedReadOnly']) is bool and type(access['curatedSources']) is list)
    require(all(type(access[k]) is str for k in ('agentId','privateScope','readerPrincipal','sharedProject')))
    require(hash64(plan['owner']['planSha256']))
    require(authorization=={'schema':'onoes-cloud-owner-operation-authorization/v1','owner':'Eddie',
        'decision':'approve_cyony_existing_home_and_mesh_reader_renewal',
        'planSha256':plan['owner']['planSha256']})
    epochs=owner['expectedRevokedEpochs'];require(type(epochs) is dict and set(epochs)=={'cyony','context-cyony'})
    require(all(type(v) is int and v>=2 for v in epochs.values()))
    for name in ('historicalAdmission','historicalRevocation'):
        anchor=owner[name]
        require(type(anchor) is dict and set(anchor)=={'path','sha256'}
            and nonempty(anchor['path']) and hash64(anchor['sha256']))
    return True


def _qualify_windows_template_bindings(plan,body):
    """Fail-safe Windows template binding readiness; never imports or executes helpers.

    Reads public source files only. A missing or malformed explicit binding
    holds before downtime; no guessed defaults are permitted.
    """
    def held():raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')
    def canonical_file(path):
        require(type(path) is str and os.path.isabs(path))
        require(os.path.normcase(os.path.normpath(path))==os.path.normcase(path))
        require(not os.path.islink(path))
        resolved=Path(path).resolve(strict=True)
        require(resolved==Path(os.path.normpath(path)))
        stat=os.lstat(path)
        require(stat.st_mode&0o170000==0o100000)
        return Path(path)
    try:
        if type(plan) is not dict or type(body) is not dict:held()
        windows=plan['windows'];pins=plan['sourcePins']
        require(type(windows) is dict and type(pins) is dict)
        entry=canonical_file(windows['entryPath'])
        require(digest(entry)==windows['entrySha256'])
        for name in ('cutoverSha256','nativeControlsPath','nativeControlsSha256'):
            require(name in body and type(body[name]) is str)
        for name in ('cutoverSha256','nativeControlsSha256'):
            value=body[name]
            require(re.fullmatch('[a-f0-9]{64}',value) is not None)
        cutover=canonical_file(str(entry.parent/'cloud_windows_cutover.py'))
        controls=canonical_file(body['nativeControlsPath'])
        require(controls.parent==cutover.parent and str(controls)!=str(cutover)
            and str(controls)!=str(entry) and str(cutover)!=str(entry))
        require(str(cutover) in pins and pins[str(cutover)]==body['cutoverSha256'])
        require(str(controls) in pins and pins[str(controls)]==body['nativeControlsSha256'])
        require(digest(cutover)==body['cutoverSha256'] and digest(controls)==body['nativeControlsSha256'])
        require(len(controls.read_bytes())<=1048576)
        tree=ast.parse(controls.read_bytes(),filename='controls')
        require(any(type(node) is ast.ClassDef and node.name=='MindRoles' for node in tree.body))
        return True
    except InstallHeld:raise
    except Exception:held()


def _qualify_owner_backup_bindings(plan,owner,profile):
    """Cross-check the planned before-backup against owner-body and profile references.

    Pure input comparison only: no file access, path resolution or normalization.
    A stale owner backup, profile or archive reference holds before downtime.
    """
    def held():raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')
    def nonempty(value):return type(value) is str and value!=''
    def hash64(value):return nonempty(value) and re.fullmatch('[a-f0-9]{64}',value) is not None
    try:
        if type(plan) is not dict or type(owner) is not dict or type(profile) is not dict:held()
        backups=plan['backups'];require(type(backups) is dict)
        selected=backups['before'];require(type(selected) is dict)
        descriptor=owner['beforeBackup'];require(type(descriptor) is dict)
        for field in ('entryPath','entrySha256','profilePath','profileSha256'):
            require(nonempty(descriptor[field]) and descriptor[field]==selected[field])
        require(hash64(descriptor['entrySha256']) and hash64(descriptor['profileSha256']))
        require(nonempty(selected['resultPath']) and nonempty(owner['beforeBackupResult'])
            and nonempty(profile['resultPath'])
            and owner['beforeBackupResult']==selected['resultPath']==profile['resultPath'])
        archive=owner['beforeArchive'];archive2=profile['encryptedBackup']
        require(nonempty(archive) and nonempty(archive2) and archive==archive2)
        return True
    except InstallHeld:raise
    except Exception:held()


def _qualify_owner_tool_grant_bindings(plan,writer_profile):
    """Read-only before-downtime guard for the owner tool-grant pointer.

    Requires the reviewed writer-profile row to point at one canonical regular
    file already pinned in master plan.sourcePins with an exact lowercase SHA256
    match. Never creates, writes or activates a grant; native owner validation
    of the SDK grant document still happens later, unchanged.
    """
    def held():raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')
    def canonical_file(path):
        require(type(path) is str and os.path.isabs(path))
        require(Path(path).resolve(strict=True)==Path(path))
        require(os.lstat(path).st_mode&0o170000==0o100000)
        return Path(path)
    try:
        if type(plan) is not dict or type(writer_profile) is not dict:held()
        require(plan['readerPrincipal']=='context-cyony' and plan['sharedProject']=='onoes-mesh')
        rows=writer_profile['projectReaderBindings'];require(type(rows) is list)
        selected=[]
        for row in rows:
            require(type(row) is dict)
            binding=row['binding'];require(type(binding) is dict)
            if binding['principal_id']=='context-cyony' and binding['project_id']=='onoes-mesh':
                selected.append(row)
        require(len(selected)==1)
        grant=canonical_file(selected[0]['toolGrantPath'])
        pins=plan['sourcePins'];require(type(pins) is dict)
        pin=pins[str(grant)]
        require(type(pin) is str and re.fullmatch('[a-f0-9]{64}',pin) is not None)
        require(digest(grant)==pin)
        return True
    except (KeyError,TypeError,ValueError,AttributeError,OSError,InstallHeld):held()


def _qualify_renewal_history(plan,owner,service):
    """EARLY read-only renewal provenance gate; local metadata and receipt reads only.

    A real reviewed renewal plan selected a historical ADMITTED.json completion
    receipt, but the live owner renew path requires an ADMIT-ATTEMPT.json
    attempt receipt carrying schema onoes-cloud-owner-attempt/v1. Hash-only
    preflight passed and then live admission refused. This gate refuses that
    mismatch before any downtime can occur: it strictly validates the historical
    attempt receipt shape and re-computes the service binding fingerprint from
    the already-verified selected service metadata. Completion is never accepted
    as attempt proof; no fallback, sibling-guess, SDK import, DB open, key use,
    custody class, process, network or write happens here, and receipt bytes are
    never normalized. Malformed input becomes a sanitized hold via _validated.
    """
    return _validated(lambda:_qualify_renewal_history_metadata(plan,owner,service))


def _qualify_renewal_history_metadata(plan,owner,service):
    def nonempty(value):return type(value) is str and value!=''
    def hash64(value):return type(value) is str and re.fullmatch('[a-f0-9]{64}',value) is not None
    def canonical_file(path):
        require(type(path) is str and nonempty(path) and os.path.isabs(path))
        require(not os.path.islink(path))
        require(os.path.normcase(os.path.normpath(path))==os.path.normcase(path))
        resolved=Path(path).resolve(strict=True)
        require(resolved==Path(os.path.normpath(path)))
        require(os.lstat(path).st_mode&0o170000==0o100000)
        return Path(path)
    if type(plan) is not dict or type(owner) is not dict or type(service) is not dict:
        raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')
    require(plan['schema']=='onoes-cloud-renewal-window/v1')
    require(plan['agentId']=='cyony' and plan['readerPrincipal']=='context-cyony'
        and plan['sharedProject']=='onoes-mesh')
    # Both historical anchors: exact {path,sha256}, canonical absolute existing
    # regular files, then the hash pin must match before the strict read.
    anchors={}
    for name in ('historicalAdmission','historicalRevocation'):
        anchor=owner[name]
        require(type(anchor) is dict and set(anchor)=={'path','sha256'}
            and nonempty(anchor['path']) and hash64(anchor['sha256']))
        location=canonical_file(anchor['path'])
        require(digest(location)==anchor['sha256'])
        anchors[name]=location
    # Historical admission must be an attempt receipt, never a completion:
    # exact keys, attempt schema, valid identifiers and original references.
    admission=read(anchors['historicalAdmission'])
    require(set(admission)=={'schema','attemptId','reviewSha256','bindingSha256'})
    require(admission['schema']=='onoes-cloud-owner-attempt/v1')
    require(re.fullmatch('[a-z0-9][a-z0-9_-]{0,95}',admission['attemptId']) is not None
        and admission['attemptId']!=owner['attemptId'])
    for name in ('reviewSha256','bindingSha256'):require(hash64(admission[name]))
    require(admission['reviewSha256']!=plan['owner']['planSha256'])
    # Revocation receipt: exact keys, exact ordered principals, strict booleans.
    revocation=read(anchors['historicalRevocation'])
    require(set(revocation)=={'revokedPrincipals','recordsAndCustodyRetained','retryAuthorized'})
    require(type(revocation['revokedPrincipals']) is list
        and revocation['revokedPrincipals']==['cyony','context-cyony'])
    require(revocation['recordsAndCustodyRetained'] is True and revocation['retryAuthorized'] is False)
    # Bind the historical attempt fingerprint to the selected service metadata:
    # exactly one cyony home row and one context-cyony/onoes-mesh reader
    # binding, same store dictionaries, shared project store scope.
    homes=service['agentHomeBindings'];readers=service['projectReaderBindings']
    require(type(homes) is list and type(readers) is list)
    selected_homes=[]
    for row in homes:
        require(type(row) is dict)
        if row.get('agent_id')=='cyony':selected_homes.append(row)
    require(len(selected_homes)==1)
    home=selected_homes[0]
    require(set(home)=={'store','agent_id'})
    selected_readers=[]
    for row in readers:
        require(type(row) is dict)
        binding=row.get('binding');require(type(binding) is dict)
        if binding.get('principal_id')=='context-cyony' and binding.get('project_id')=='onoes-mesh':
            selected_readers.append(binding)
    require(len(selected_readers)==1)
    reader=selected_readers[0]
    require(set(reader)=={'store','principal_id','project_id'})
    store=home['store']
    require(type(store) is dict and reader['store']==store)
    require(store['scope_id']=='project/onoes-mind/shared')
    computed=hashlib.sha256(json.dumps({'home':home,'reader':reader},sort_keys=True,
        separators=(',',':'),allow_nan=False).encode()).hexdigest()
    require(computed==admission['bindingSha256'])
    return True


def _qualify_backup_writer_gates(before_profile,after_profile):
    """EARLY metadata-only backup writer-gate guard; pure comparison, no I/O.

    The combined flow retires the OLD Windows/reader/writer, takes the before
    backup, admits/renews, takes the after backup and only then starts the NEW
    Windows/reader/writer. An after-backup profile whose writerGate referenced
    the NEW writer (kind stopped) named receipts that never existed: the real
    original-writer stop receipt lives in the before profile. This gate accepts
    only exact stopped kind, a strict {kind,attemptPath,readyPath,profileSha256}
    gate dict, canonical absolute nonempty receipt paths without traversal,
    differing attempt/ready paths, a lowercase-64-hex profile hash and strict
    dictionary equality between the before and after gates. Absent, new or
    not_started receipts are never accepted as proof the old writer stopped.
    No receipt file contents are inspected here — the original writer is still
    live at preflight and actual stop proof stays the backup runtime's job.
    Malformed input becomes a sanitized hold via _validated; supplied data is
    never echoed in error text.
    """
    return _validated(lambda:_qualify_backup_writer_gates_metadata(before_profile,after_profile))


def _qualify_backup_writer_gates_metadata(before_profile,after_profile):
    def held():raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')
    def hash64(value):return type(value) is str and re.fullmatch('[a-f0-9]{64}',value) is not None
    def canonical_path(value):
        require(type(value) is str and value!='')
        path=Path(value)
        require(path.is_absolute() and not path.is_reserved())
        require(not any(part=='..' for part in path.parts))
        require(value==str(path))
        return path
    if type(before_profile) is not dict or type(after_profile) is not dict:held()
    for profile in (before_profile,after_profile):
        gate=profile['writerGate']
        require(type(gate) is dict and set(gate)=={'kind','attemptPath','readyPath','profileSha256'})
        require(gate['kind']=='stopped')
        attempt=canonical_path(gate['attemptPath']);ready=canonical_path(gate['readyPath'])
        require(attempt!=ready and hash64(gate['profileSha256']))
    # Same original writer receipts and profile hash in both profiles; strict
    # dictionary equality admits no unreviewed path aliases.
    require(before_profile['writerGate']==after_profile['writerGate'])
    return True


def _authorized(auth,plan,pin,legacy):
    if legacy:
        return auth=={'schema':'onoes-cloud-install-authorization/v2','owner':'Eddie',
            'decision':LEGACY_DECISION,'planSha256':pin,'legacyCaseSha256':plan['legacyCasePolicy']['sha256']}
    return auth=={'schema':'onoes-cloud-install-authorization/v1','owner':'Eddie',
        'decision':DECISION,'planSha256':pin}


def owner_authorization(plan,pin,authorization):
    """Exact owner authorization; a legacy descriptor never relaxes the v1 form."""
    return _validated(lambda:_owner_authorization(plan,pin,authorization))


def _owner_authorization(plan,pin,authorization):
    if type(plan) is not dict or type(pin) is not str or not re.fullmatch('[a-f0-9]{64}',pin):
        raise InstallHeld('Cloud installation held; retain the exact owner window and native receipts')
    auth=authorization
    require(type(auth) is dict)
    if plan.get('schema')=='onoes-cloud-renewal-window/v1':
        # Renewal exec stays held until a future adapter; this only binds the
        # unchanged canonical legacy policy/accounting to a NEW explicit v3
        # grant. Two exact forms: no legacyCasePolicy key -> exact 4-key v3;
        # present key -> descriptor-validated + exact 5-key v3 carrying the
        # matching legacyCaseSha256. A None/malformed descriptor never falls
        # back to the 4-key form and a 5-key v3 never validates without a
        # descriptor. No legacy actor retirement, no old-receipt completion.
        require(plan['agentId']=='cyony'
            and plan['readerPrincipal']=='context-cyony' and plan['sharedProject']=='onoes-mesh'
            and type(plan['modelCalls']) is int and plan['modelCalls']==0
            and plan['maintenanceTask']==TASK)
        if 'legacyCasePolicy' in plan:
            descriptor=plan['legacyCasePolicy']
            require(type(descriptor) is dict
                and set(descriptor)=={'path','sha256','originalAttempts'}
                and type(descriptor['sha256']) is str
                and re.fullmatch('[a-f0-9]{64}',descriptor['sha256']))
            require(auth=={'schema':'onoes-cloud-install-authorization/v3','owner':'Eddie',
                'decision':'approve_cyony_existing_home_and_mesh_reader_renewal_window','planSha256':pin,
                'legacyCaseSha256':descriptor['sha256']})
        else:
            require(auth=={'schema':'onoes-cloud-install-authorization/v3','owner':'Eddie',
                'decision':'approve_cyony_existing_home_and_mesh_reader_renewal_window','planSha256':pin})
        return auth
    if 'legacyCasePolicy' not in plan:
        require(_authorized(auth,plan,pin,False))
        return auth
    descriptor=plan['legacyCasePolicy']
    require(type(descriptor) is dict and set(descriptor)=={'path','sha256','originalAttempts'}
        and type(descriptor['sha256']) is str and re.fullmatch('[a-f0-9]{64}',descriptor['sha256']))
    require(_authorized(auth,plan,pin,True))
    return auth


def test_accounting(plan,pin,authorization):
    """Test accounting only; never proof of production retirement."""
    return _validated(lambda:_test_accounting(plan,pin,authorization))


def _test_accounting(plan,pin,authorization):
    auth=_owner_authorization(plan,pin,authorization)
    retirement=plan['remoteTestRetirement']
    require(digest(retirement['path'])==retirement['sha256'])
    known=read(retirement['path'])
    if 'legacyCasePolicy' not in plan:
        require(known.get('remaining')==0 and known.get('verified') is True)
        return None
    descriptor=plan['legacyCasePolicy']
    helper=Path(__file__).with_name('cloud_legacy_case_policy.py')
    require(str(helper) in plan['sourcePins'])
    module=load(helper,'cloud_legacy_case_policy',plan['sourcePins'][str(helper)])
    require(digest(descriptor['path'])==descriptor['sha256'])
    policy=read(descriptor['path'])
    require(Path(descriptor['path']).read_bytes()==json.dumps(policy,sort_keys=True,
        separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii'))
    attempts=descriptor['originalAttempts']
    require(type(attempts) is dict and set(attempts)=={'r12','r13'})
    for actor in module.EXPECTED_ACTORS:
        item=attempts[actor['label']]
        require(type(item) is dict and set(item)=={'path','sha256'}
            and item['sha256']==actor['originalAttemptSha256'])
        read(item['path'])
        require(digest(item['path'])==item['sha256'])
    return module.validate_policy(policy,known,auth,plan_sha256=pin,policy_sha256=descriptor['sha256'])


def approved_inputs(path,pin,authorization):
    """Validate the complete source and owner contract before SDK or helper imports."""
    require(os.name=='nt' and sys.flags.isolated==1 and sys.dont_write_bytecode
        and type(pin) is str and re.fullmatch('[a-f0-9]{64}',pin) and digest(path)==pin)
    plan=read(path);auth=read(authorization)
    require(('legacyCasePolicy' in plan)==('legacyCaseSha256' in auth))
    owner_authorization(plan,pin,auth)
    require(plan['schema'] in ('onoes-cloud-install-window/v1','onoes-cloud-renewal-window/v1')
        and plan['agentId']=='cyony'
        and plan['readerPrincipal']=='context-cyony' and plan['sharedProject']=='onoes-mesh'
        and type(plan['modelCalls']) is int and plan['modelCalls']==0
        and plan['maintenanceTask']==TASK)
    sdk=Path(plan['sdk']);workspace=Path(plan['workspace']);python=Path(plan['python'])
    require(all(p.is_absolute() and p.resolve(strict=True)==p for p in (sdk,workspace,python))
        and Path(sys.executable).resolve()==python and digest(python)==plan['pythonSha256'])
    required={Path(__file__).with_name(n) for n in ('cloud_install_entry.py','cloud_install_window.py',
        'cloud_phase_runner.py','cloud_windows_task.py','cloud_source_selection.py','private_mind_route.py')}
    if 'legacyCasePolicy' in plan:required.add(Path(__file__).with_name('cloud_legacy_case_policy.py'))
    if plan['schema']=='onoes-cloud-renewal-window/v1':
        # The renewal source cohort requires its exact new helper and renewal
        # SDK sources pinned before any SDK import; missing pins deny here.
        required.update(Path(__file__).with_name(n) for n in ('cloud_owner_entry.py','cloud_owner_phase.py',
            'cloud_renewal.py','cloud_renewal_profiles.py','cloud_renewal_install.py','cloud_custody_delivery.py',
            'cloud_client_package.py','cloud_client_entry.py','cloud_client_renewal_entry.py',
            'cloud_curated_transfer.py','portable_owner_switch.py','owner_profile_switch.py',
            'cloud_gateway_entry.py','cloud_native_gateway.py'))
        required.update(sdk/'onoes_mind'/n for n in ('enrollment_review.py','enrollment_renewal.py','enrollment_revocation.py'))
    required.update((sdk/'onoes_mind').rglob('*.py'));required.update((sdk/'onoes_mind/migrations').glob('*.sql'))
    core=workspace/'integrations'
    require(plan['core']['rolesPath']==str(core/'mind-recovery-candidate/recall_process_candidate.py')
        and plan['core']['launcherModulePath']==str(core/'mesh_launcher_window.py'))
    required.update(Path(plan['core'][k]) for k in ('rolesPath','launcherModulePath','atomicModulePath'))
    require(sdk/'onoes_mind/__init__.py' in required and all(str(p) in plan['sourcePins'] for p in required))
    for filename,expected in plan['sourcePins'].items():
        p=Path(filename);require(p.is_absolute() and p.resolve(strict=True)==p and digest(p)==expected)
    # Test accounting only; this never proves production retirement, which the
    # unchanged native window enforces separately. Unapproved evidence must not
    # import the SDK.
    test_accounting(plan,pin,auth)
    sys.path[:0]=[str(Path(__file__).parent),str(sdk)]
    import onoes_mind
    require(Path(onoes_mind.__file__).resolve().parents[1]==sdk)
    from onoes_mind.enrollment_store import qualify_private_storage
    for item in (path,authorization):qualify_private_storage(Path(item),kind='file')
    require(set(plan['evidence'])=={'journal','transport','task','source','windows','owner','private'})
    for item in plan['evidence'].values():qualify_private_storage(Path(item))
    locations=list(map(Path,plan['evidence'].values()))
    require(len(set(locations))==len(locations) and all(not list(p.iterdir()) for p in locations
        if p!=Path(plan['evidence']['private'])))
    return plan


class CombinedWindow:
    def __init__(self,plan,pin,authorization):
        from cloud_phase_runner import NativePhases
        from cloud_windows_task import Binding,TaskWindow
        import cloud_source_selection as selection
        import private_mind_route as routes
        self.plan=plan;self.pin=pin;self.execution=deepcopy(plan)
        self.authorization=authorization
        self.test_disposition=test_accounting(self.plan,self.pin,self.authorization)
        self.root={k:Path(v) for k,v in plan['evidence'].items()}
        self.phase=NativePhases(self.execution,pin,authorization,self.root['transport'])
        self.task=TaskWindow(Binding(**plan['taskBinding']),self.root['task'])
        self.selection=selection;self.routes=routes
        core=plan['core'];pins=plan['sourcePins']
        self.roles=load(core['rolesPath'],'cloud_window_unchanged_roles',pins[core['rolesPath']])
        self.launcher=load(core['launcherModulePath'],'cloud_window_unchanged_launcher',pins[core['launcherModulePath']])
        self.atomic=load(core['atomicModulePath'],'cloud_window_original_atomic',pins[core['atomicModulePath']])
        self.windows_body=read(plan['windows']['templatePath'])
        self.owner_body=read(plan['owner']['planPath'])
        self.before_route=read(plan['route']['beforePath'])
        self.proposed_route=routes.prepare(self.before_route,hostname=plan['route']['hostname'],
            expected_sha256=plan['route']['beforeSha256'])
        source=plan['sourceSelection'];replacements={}
        for target,item in source['replacements'].items():
            raw=Path(item['afterPath']).read_bytes();require(hashlib.sha256(raw).hexdigest()==item['afterSha256'])
            replacements[target]={**item,'after':raw}
        self.changes=selection.prepare(workspace=plan['workspace'],wrapper=source['wrapper'],replacements=replacements,
            original_startup=source['originalStartup'],original_sha256=source['originalStartupSha256'],
            new_startup=source['newStartup'],new_sha256=source['newStartupSha256'],
            expected_wrapper_sha256=source['wrapperSha256'])

    def _qualify_writer_sdk(self,service):
        if not self._renewal_mode():return True
        require(type(service) is dict)
        runtime_path=service.get('serviceRuntimeProfilePath')
        reviewed=service.get('serviceRuntimeProfileSha256')
        require(type(runtime_path) is str and runtime_path
            and type(reviewed) is str and re.fullmatch(r'[0-9a-f]{64}',reviewed))
        path=Path(runtime_path)
        require(path.is_absolute() and path.resolve(strict=True)==path)
        require(digest(path)==reviewed)
        runtime=read(path)
        require(digest(path)==reviewed)
        sdk=self.plan.get('sdk')
        require(type(runtime) is dict and type(runtime.get('runtime')) is dict)
        source=runtime['runtime'].get('mindSource')
        require(type(source) is str and source and type(sdk) is str and sdk)
        source_path=Path(source);sdk_path=Path(sdk)
        require(source_path.is_absolute() and sdk_path.is_absolute() and source_path==sdk_path)
        return True


    def preflight(self,pin,evidence):
        require(pin==self.pin and Path(evidence)==self.root['journal'])
        _qualify_windows_template_bindings(self.plan,self.windows_body)
        require(test_accounting(self.plan,self.pin,self.authorization)==self.test_disposition)
        b=self.task.binding;state=self.task.status()
        require(b.task_name==TASK and b.task_path=='\\' and state['definitionSha256']==b.original_sha256
            and state['otherDefinitionSha256']==b.other_sha256 and state['enabled']==b.original_enabled)
        w=self.plan['windows'];require(digest(w['templatePath'])==w['templateSha256']
            and not os.path.lexists(w['planPath']) and not os.path.lexists(w['authorizationPath']))
        require(self.windows_body['schema']=='onoes-cloud-windows-phases/v1'
            and self.windows_body['workspace']==self.plan['workspace'] and self.windows_body['agentId']=='cyony'
            and self.windows_body['evidence']==str(self.root['windows'])
            and self.windows_body['maintenance']['powershell']==b.powershell
            and self.windows_body['maintenance']['powershellSha256']==b.powershell_sha256)
        require(digest(self.plan['owner']['planPath'])==self.plan['owner']['planSha256']
            and self.owner_body['evidence']==str(self.root['owner']))
        for value in (self.plan['windows'],self.plan['owner']):
            require(digest(value['entryPath'])==value['entrySha256'])
        owner_auth=read(self.plan['owner']['authorizationPath'])
        if self.plan.get('schema')=='onoes-cloud-renewal-window/v1':
            require(_qualify_renewal_owner_contract(self.plan,self.owner_body,owner_auth) is True)
        else:
            require(owner_auth=={'schema':'onoes-cloud-owner-operation-authorization/v1','owner':'Eddie',
                'decision':DECISION,'planSha256':self.plan['owner']['planSha256']})
        pinned_profiles={}
        for which in ('before','after'):
            value=self.plan['backups'][which]
            require(digest(value['entryPath'])==value['entrySha256']
                and digest(value['profilePath'])==value['profileSha256']
                and digest(value['approvalPath'])==value['approvalSha256'])
            profile=read(value['profilePath'])
            require(profile['archiveCredentialMode']=='windows-local'
                and profile['resultPath']==value['resultPath']
                and not os.path.lexists(profile['resultPath']) and not os.path.lexists(profile['attemptPath']))
            if which=='before':_qualify_owner_backup_bindings(self.plan,self.owner_body,profile)
            pinned_profiles[which]=profile
        # EARLY writer-gate metadata guard: the after-backup profile must name
        # exactly the original writer stop receipts already pinned in the before
        # profile, never the not-yet-started new writer. Metadata only; actual
        # stop proof remains the unchanged backup runtime responsibility.
        require(_qualify_backup_writer_gates(pinned_profiles['before'],pinned_profiles['after']) is True)
        operator=read(self.owner_body['operator']['path'])['binding']
        require(all(self.plan['canonicalBinding'][k]==operator[k] for k in (
            'database_path','store_id','environment','authority_ref','file_device','file_inode')))
        writer=self.owner_body['writer']
        require(digest(writer['path'])==writer['sha256'])
        service=read(writer['path'])
        require(self._qualify_writer_sdk(service) is True)
        _qualify_owner_tool_grant_bindings(self.plan,service)
        homes=[r for r in service['agentHomeBindings'] if r['agent_id']=='cyony']
        readers=[r['binding'] for r in service['projectReaderBindings']
            if r['binding']['principal_id']=='context-cyony' and r['binding']['project_id']=='onoes-mesh']
        require(len(homes)==len(readers)==1 and homes[0]['store']==readers[0]['store'])
        require(all(homes[0]['store'][k]==operator[k] for k in (
            'database_path','store_id','environment','authority_ref','file_device','file_inode')))
        if self._renewal_mode():
            # EARLY renewal provenance gate: the historical admission receipt
            # must be an attempt receipt bound to this exact service metadata.
            # Holds before any downtime, task pause or mutable callback.
            require(_qualify_renewal_history(self.plan,self.owner_body,service) is True)
        for target,item in self.plan['sourceSelection']['replacements'].items():
            require(self.windows_body['old']['sourcePins'][target]==item['beforeSha256']
                and self.windows_body['new']['sourcePins'][target]==item['afterSha256']
                and self.owner_body['sourcePins'][target]==item['afterSha256'])
        require(not any(os.path.lexists(self.root['private']/name) for name in (
            'WINDOWS-PLAN-DERIVATION.json','NEW-CLIENT-INTENT.dpapi','ROUTE-ADD-ATTEMPT.json','WINDOW-FINALIZED.json')))
        if self.plan.get('schema')!='onoes-cloud-renewal-window/v1':
            require(not os.path.lexists(self.owner_body['curatedTransport'])
                and not os.path.lexists(self.owner_body['curatedCaptureReceipt']))
        # The known old public receipt is retained by the native cutover, never
        # replaced on the strength of an HTTP response or local PID alone.
        require(digest(Path(self.plan['workspace']).parent/'workroom-ab-preview-process.json')
            ==self.windows_body['originalOwnerSha256'])
        require(self.routes.fingerprint(self.route_status())==self.routes.fingerprint(self.before_route))
        return True

    def windows(self,phase,label):return self.phase.local('windows',phase,label=label)
    def gateway(self,phase,label):return self.phase.remote('gateway',phase,label=label)
    def client(self,phase,label,stdin=None):return self.phase.remote('client',phase,label=label,stdin=stdin)

    def quiesce_gateway(self):
        require(self.gateway('stop','gateway-initial-stop')['verified'] is True)
        result=self.task.pause();require(result['readyForCutover'] is True)
        body=deepcopy(self.windows_body)
        body['maintenance']['disabledDefinitionSha256']=result['definitionSha256']
        # The sole dynamic child-plan change is the exact post-pause task XML
        # hash, derived from the reviewed original + unchanged-other-settings.
        value=self.execution['windows'];save(value['planPath'],body);child_pin=digest(value['planPath'])
        save(value['authorizationPath'],{'schema':'onoes-cloud-windows-authorization/v1','owner':'Eddie',
            'decision':'approve_scoped_cloud_mind_window','planSha256':child_pin})
        value['planSha256']=child_pin
        save(self.root['private']/'WINDOWS-PLAN-DERIVATION.json',{'masterPlanSha256':self.pin,
            'templateSha256':value['templateSha256'],'disabledDefinitionSha256':result['definitionSha256'],
            'childPlanSha256':child_pin,'onlyChangedField':'maintenance.disabledDefinitionSha256'})
        require(self.windows('inspect-old','windows-inspect-old')['ownerSha256']==body['originalOwnerSha256'])
        return {'verified':True}

    def retire_windows(self):return self.windows('retire-old','windows-retire-old')

    def backup_before(self):
        result=self.phase.backup('before',label='backup-before');require(result['archiveRehearsal']=='PASS')
        return {'verified':True}

    def materialize_client(self):return self.client('materialize','client-public-materialize')

    def _renewal_mode(self):return self.plan.get('schema')=='onoes-cloud-renewal-window/v1'

    def capture_curated(self):
        if self._renewal_mode():
            # The canonical home already exists in the renewal child
            # owner plan; no client capture/export call, native file read,
            # import or policy creation happens here. File drift stays a
            # separate preflight/reconcile gate, never automatic ingestion.
            require(type(self.owner_body['access']['curatedSources']) is list
                and self.owner_body['access']['curatedSources']==[])
            return {'verified':True,'curatedCapturePerformed':False,'curatedImported':False}
        receipt=self.client('capture','client-curated-capture')
        raw=self.client('export-curated','client-curated-export');require(type(raw) is bytes
            and hashlib.sha256(raw).hexdigest()==receipt['transportSha256'])
        require(receipt['approvedSourceIdentities']==self.owner_body['curatedSourceIdentities'])
        save(self.owner_body['curatedTransport'],raw,raw=True)
        save(self.owner_body['curatedCaptureReceipt'],receipt)
        return {'verified':True}

    def assert_retired(self,window):
        window.assert_held();require(not window.abandoned);self.task.assert_paused()
        workspace=Path(self.plan['workspace']);require(not os.path.lexists(workspace.parent/'workroom-ab-preview-process.json'))
        for label in ('old','new'):
            attempt=self.root['windows']/(label+'-retire-ATTEMPT.json')
            if label=='new' and not (self.root['windows']/'new-start-ATTEMPT.json').exists():continue
            value=read(attempt);result=read(self.root['windows']/(label+'-retire-RESULT.json'))
            require(result['verified'] is True and result['ownerSha256']==value['ownerSha256']
                and digest(self.root['windows']/(label+'-owner.json'))==value['ownerSha256'])
            actors=[value,*value['peers'].values()]
            require(all(not self.roles.same_process_alive(a['pid'],a['creationTicks']) for a in actors))
        return True

    def install_source(self):
        with self.launcher.MeshLauncherWindow(self.plan['workspace'],self.plan['launcherSha256']) as window:
            return self.selection.install(self.changes,evidence=self.root['source'],atomic_replace=self.atomic.atomic_replace,
                assert_quiescent=lambda:self.assert_retired(window))

    def _confirmed_renewal(self):
        """Exact 10-field owner renewal receipt; malformed or partial proof holds.

        Pure receipt validation via the existing strict read(); no token reads,
        issuance or SDK imports. Two confirmed owner receipts must exist before
        backup-after/service-start.
        """
        receipt=read(self.root['owner']/'RENEWED.json')
        require(set(receipt)=={'schema','state','attemptId','privateAuthenticated',
            'sharedAuthenticated','receiptCount','recordsAndCustodyRetained',
            'curatedImported','modelCalls','remoteDelivery'})
        require(receipt['schema']=='onoes-cloud-owner-renewal-result/v1')
        require(receipt['state']=='renewed')
        require(receipt['attemptId']==self.owner_body['attemptId'])
        require(receipt['privateAuthenticated'] is True and receipt['sharedAuthenticated'] is True)
        require(type(receipt['receiptCount']) is int and receipt['receiptCount']==2)
        require(receipt['recordsAndCustodyRetained'] is True)
        require(receipt['curatedImported'] is False and receipt['remoteDelivery'] is False)
        require(type(receipt['modelCalls']) is int and receipt['modelCalls']==0)
        return True

    def admit_cyony(self):
        if self._renewal_mode():
            result=self.phase.local('owner','renew',label='owner-renew')
            require(type(result) is dict and result.get('verified') is True
                and result.get('action')=='renew' and result.get('state')=='renewed')
            require(self._confirmed_renewal() is True)
            return result
        return self.phase.local('owner','admit',label='owner-admit')

    def backup_after(self):
        result=self.phase.backup('after',label='backup-after');require(result['archiveRehearsal']=='PASS')
        return {'verified':True}

    def route_status(self):
        value=self.plan['route'];exe=Path(value['executable'])
        require(exe.is_absolute() and exe.resolve(strict=True)==exe and digest(exe)==value['executableSha256'])
        done=subprocess.run([str(exe),'serve','status','--json'],stdin=subprocess.DEVNULL,capture_output=True,
            timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
        require(done.returncode==0 and len(done.stdout)<=262144)
        result=json.loads(done.stdout);require(type(result) is dict);return result

    def route_command(self,which):
        exe=Path(self.plan['route']['executable'])
        require(exe.resolve(strict=True)==exe and digest(exe)==self.plan['route']['executableSha256'])
        args=self.routes.commands()[which]
        done=subprocess.run([self.plan['route']['executable'],*args[1:]],stdin=subprocess.DEVNULL,
            capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        require(done.returncode==0)

    def start_windows(self):
        result=self.windows('start-new','windows-start-new');require(result['verified'] is True)
        require(self.routes.fingerprint(self.route_status())==self.routes.fingerprint(self.before_route))
        save(self.root['private']/'ROUTE-ADD-ATTEMPT.json',{'masterPlanSha256':self.pin,'automaticRetry':False})
        self.route_command('add')
        require(self.routes.fingerprint(self.route_status())==self.routes.fingerprint(self.proposed_route))
        save(self.root['private']/'ROUTE-ADDED.json',{'verified':True,'privateOnly':True})
        return {'verified':True}

    def deliver_client(self):
        if self._renewal_mode():
            # Confirmed owner renewal receipts gate any SDK/token path in the
            # renewal window; the unchanged custody/seal/delivery body below
            # uses the exact same SDK types and binding from the writer profile
            # with fresh renewal custody paths.
            require(self._confirmed_renewal() is True)
        from onoes_mind.recall_binding import RecallBinding
        from onoes_mind.agent_home import AgentHomeBinding,WindowsAgentHomeCustody
        from onoes_mind.agent_context import AgentContextBinding
        from onoes_mind.context_host import WindowsReaderCustody
        from onoes_mind.runtime_keys import _crypt
        if not self._renewal_mode():
            require(read(self.root['owner']/'ADMITTED.json')['state']=='admitted')
        # Custody entropy includes the complete enrolled binding, not just the
        # database identity. Reuse the exact native service rows; operator
        # metadata can refer to the same DB with a different review reference.
        writer=self.owner_body['writer'];require(digest(writer['path'])==writer['sha256'])
        profile=read(writer['path'])
        homes=[r for r in profile['agentHomeBindings'] if r['agent_id']=='cyony']
        readers=[r['binding'] for r in profile['projectReaderBindings']
            if r['binding']['principal_id']=='context-cyony' and r['binding']['project_id']=='onoes-mesh']
        require(len(homes)==len(readers)==1 and homes[0]['store']==readers[0]['store'])
        store=RecallBinding(**homes[0]['store'])
        private=WindowsAgentHomeCustody(Path(self.owner_body['privateCustody']),AgentHomeBinding(store,'cyony'))
        shared=WindowsReaderCustody(Path(self.owner_body['sharedCustody']),AgentContextBinding(store,'context-cyony','onoes-mesh'))
        key=secrets.token_bytes(32);entropy=hashlib.sha256(('onoes-cloud-intent-key/v1\0'+self.pin).encode()).digest()
        sealed=_crypt(key,entropy,protect=True)
        save(self.root['private']/'NEW-CLIENT-INTENT.dpapi',sealed,raw=True)
        require(_crypt((self.root['private']/'NEW-CLIENT-INTENT.dpapi').read_bytes(),entropy,protect=False)==key)
        payload=json.dumps({'homeToken':private.read(),'readerToken':shared.read(),
            'intentKeyBase64':base64.b64encode(key).decode()}).encode()
        try:return self.client('deliver','client-credential-delivery',payload)
        finally:key=payload=sealed=None

    def select_configuration(self):return self.client('select','client-configuration-select')

    def qualify_held(self):
        require(self.windows('inspect-new','windows-inspect-new-held')['verified'] is True)
        return self.client('qualify-held','client-qualify-held')

    def release_gateway(self):return self.gateway('release','gateway-new-release')

    def qualify_running(self):
        require(self.windows('inspect-new','windows-inspect-new-running')['verified'] is True)
        return self.gateway('verify-running','gateway-new-running')

    def hold_for_rollback(self):
        # A lost command acknowledgement must be reconciled, not compensated
        # by acting over a possibly still active source/credential writer.
        require(not list(self.root['transport'].glob('*-TRANSPORT-UNKNOWN.json')))
        require(self.gateway('rehold','gateway-rollback-hold')['verified'] is True)
        self.task.assert_paused()
        started=self.root['windows']/'new-start-ATTEMPT.json'
        if started.exists():
            require((self.root['windows']/'new-start-RESULT.json').exists())
            require(not (self.root['windows']/'new-retire-ATTEMPT.json').exists())
            require(self.windows('retire-new','windows-retire-new')['verified'] is True)
        if (self.root['windows']/'old-retire-ATTEMPT.json').exists():
            with self.launcher.MeshLauncherWindow(self.plan['workspace'],self.plan['launcherSha256']) as window:
                self.assert_retired(window)
        else:
            require(not (self.root['source']/'SOURCE-SELECTION-ATTEMPT.json').exists())
            require(self.windows('inspect-old','windows-inspect-never-retired')['verified'] is True)
        return {'verified':True}

    def revoke_new_access(self):
        if self._renewal_mode():
            owner=self.root['owner']
            if os.path.lexists(owner/'RENEW-ATTEMPT.json'):
                result=self.phase.local('owner','revoke-renewed',label='owner-renewed-access-revoke')
                require(type(result) is dict and result.get('verified') is True
                    and result.get('action')=='revoke-renewed' and result.get('state')=='renewed_access_revoked')
                receipt=read(owner/'RENEWAL-REVOKED.json')
                require(set(receipt)=={'schema','state','attemptId','revokedPrincipals',
                    'recordsAndCustodyRetained','retryAuthorized'})
                require(receipt['schema']=='onoes-cloud-owner-renewal-revoked/v1'
                    and receipt['state']=='renewed_access_revoked'
                    and receipt['attemptId']==self.owner_body['attemptId'])
                require(type(receipt['revokedPrincipals']) is list
                    and receipt['revokedPrincipals']==['cyony','context-cyony']
                    and receipt['recordsAndCustodyRetained'] is True and receipt['retryAuthorized'] is False)
                return {'verified':True,'newAccessRevoked':True,'recordsAndCustodyRetained':True}
            require(not any(os.path.lexists(owner/name) for name in
                ('RENEWED.json','RENEWED-cyony.json','RENEWED-context-cyony.json')))
            require(not os.path.lexists(Path(self.owner_body['privateCustody'])/'agent-home.dpapi')
                and not os.path.lexists(Path(self.owner_body['sharedCustody'])/'context-reader.dpapi'))
            return {'verified':True,'newAccessNeverAttempted':True}
        if (self.root['owner']/'ADMIT-ATTEMPT.json').exists():
            return self.phase.local('owner','revoke',label='owner-new-access-revoke')
        require(not (self.root['owner']/'ADMITTED.json').exists())
        require(not (Path(self.owner_body['privateCustody'])/'agent-home.dpapi').exists()
            and not (Path(self.owner_body['sharedCustody'])/'context-reader.dpapi').exists())
        return {'verified':True,'newAccessNeverAttempted':True}

    def restore_configuration(self):return self.client('restore','client-original-configuration')

    def restore_windows(self):
        route_attempt=self.root['private']/'ROUTE-ADD-ATTEMPT.json'
        current=self.route_status()
        host=self.routes.target(self.plan['route']['hostname'])
        require(current.get('AllowFunnel',{}).get(host,False) is False
            and current.get('TCP',{}).get('8453')=={'HTTPS':True}
            and current.get('Web',{}).get(host,{}).get('Handlers',{}).get('/')=={'Proxy':self.routes.MESH_PROXY})
        if route_attempt.exists() and self.routes.fingerprint(current)!=self.routes.fingerprint(self.before_route):
            expected=self.routes.rollback(current,original=self.before_route,proposed=self.proposed_route,
                hostname=self.plan['route']['hostname'])
            save(self.root['private']/'ROUTE-REMOVE-ATTEMPT.json',{'automaticRetry':False})
            self.route_command('remove');require(self.route_status()==expected)
        if not (self.root['windows']/'old-retire-ATTEMPT.json').exists():
            return {'verified':True,'windowsNeverRetired':True}
        with self.launcher.MeshLauncherWindow(self.plan['workspace'],self.plan['launcherSha256']) as window:
            self.selection.restore(evidence=self.root['source'],atomic_replace=self.atomic.atomic_replace,
                assert_quiescent=lambda:self.assert_retired(window))
        require(self.windows('restore-original','windows-original-owner-beforeimage')['verified'] is True)
        return self.windows('start-original','windows-original-start')

    def qualify_original_held(self):
        require(self.windows('inspect-old','windows-original-inspect-held')['verified'] is True)
        return self.client('qualify-original-held','client-original-qualify-held')

    def release_original_gateway(self):return self.gateway('release-original','gateway-original-release')

    def qualify_original_running(self):
        require(self.windows('inspect-old','windows-original-inspect-running')['verified'] is True)
        return self.gateway('verify-original-running','gateway-original-running')


def main():
    require(len(sys.argv)==4)
    path,pin,auth=sys.argv[1:];plan=approved_inputs(path,pin,auth)
    from cloud_install_window import install_once
    adapter=CombinedWindow(plan,pin,read(auth))
    # Quarantined legacy test accounting (UNKNOWN retirement retained), never a
    # remaining0 claim; the strict legacy-free path writes no extra file.
    if adapter.test_disposition is not None:
        save(Path(plan['evidence']['private'])/'LEGACY-TEST-ACCOUNTING.json',adapter.test_disposition)
    result=install_once(adapter,plan['evidence']['journal'],pin)
    # Re-enable the original recovery trigger only after either complete new
    # health or complete original health. A failure here holds this final stage
    # instead of launching a second source/credential rollback over healthy apps.
    adapter.task.restore()
    save(Path(plan['evidence']['private'])/'WINDOW-FINALIZED.json',{'verified':True,
        'originalRecoveryTaskSettingRestored':True,'installed':result['installed'],'restored':result['restored']})
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as error:
        print('Cloud installation held; preserve private custody, native receipts and the original window. Do not rerun.',file=sys.stderr)
        print(json.dumps({'errorType':type(error).__name__,'frames':[
            {'file':Path(f.filename).name,'function':f.name,'line':f.lineno}
            for f in traceback.extract_tb(error.__traceback__)[-12:]],'messagesAndLocalsExcluded':True}),file=sys.stderr)
        raise SystemExit(1)
