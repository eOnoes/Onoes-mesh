"""Finite native child transports for the enclosing, approved cloud installer.

No scheduler, supervisor, model calls or retries. The master owner entry still
owns the actual window, task pause, source selection and rollback sequencing.
Private stdin/stdout is never copied into generic phase journals.
"""
import hashlib,json,os,re,shlex,subprocess
from pathlib import Path

# Existing pinned route verified from Eddie's PC after owner phone verification. A new owner plan
# cannot silently substitute another authentication or forwarding recipe.
APPROVED_SSH_SHA256='23db00dd522117cfed33720aec1ebd99288c0f9c07b2e5805a9c1a48350e5f98'


class PhaseTransportHeld(RuntimeError):pass


def require(ok):
    if not ok:raise PhaseTransportHeld('Exact native phase is unconfirmed; preserve original receipts')


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path,value):
    with Path(path).open('xb') as stream:
        stream.write(json.dumps(value,sort_keys=True).encode());stream.flush();os.fsync(stream.fileno())


# Only the pinned cloud entry's own already-sanitized summary line may reach a
# generic journal. Nothing else in child stderr (prose, messages, locals, paths)
# is ever copied, stripped or reinterpreted.
FAILURE_METADATA_MAX_BYTES=65536
FAILURE_METADATA_MAX_LINE_CHARS=4096
FAILURE_METADATA_MAX_FRAMES=12
FAILURE_METADATA_KEYS=('errorType','frames','messagesAndLocalsExcluded')
FAILURE_METADATA_ERROR_TYPES=('GatewayHeld','EntryHeld','RuntimeError','ValueError','TypeError','OSError',
    'TimeoutExpired','FileNotFoundError','PermissionError','AssertionError',
    'OwnerHeld','ImportError','ModuleNotFoundError','ClientHeld')
FAILURE_METADATA_FRAME_KEYS=('file','function','line')
FAILURE_METADATA_FRAME_FILES=('cloud_gateway_entry.py','cloud_native_gateway.py','service_manager.py',
    'cloud_owner_entry.py','cloud_client_entry.py','cloud_client_renewal_entry.py')
FAILURE_METADATA_FRAME_FUNCTIONS=('main','run_phase','_run_phase','quiesce_and_stop','release_and_start',
    'resume_stopped','assert_stopped','identity','_snapshot','_drained','_owned_marker','_fields','_sources',
    'require','stop','_run_svc','_write_gateway_desired_state')
# File-specific owner allowance only: the pinned owner entry's own top-level
# handler frames. These names never join the shared global gateway list and no
# other file may use them.
FAILURE_METADATA_OWNER_ENTRY_BASENAMES=('cloud_owner_entry.py',)
FAILURE_METADATA_OWNER_FRAME_FUNCTIONS=('<module>','run','approved_inputs','read','require','_same_archive_path')
# File-specific client allowance only: the pinned client entry's own top-level
# handler frames. These names never join the shared global gateway list and no
# other file may use them.
FAILURE_METADATA_CLIENT_ENTRY_BASENAMES=('cloud_client_entry.py',)
FAILURE_METADATA_CLIENT_FRAME_FUNCTIONS=('<module>','run','_run_checked','approved','installed',
    'private_read','read','save','load','_reuse_public_materialization','switch_plan','require')
# File-specific renewal-client allowance only: the pinned renewal entry's own
# top-level handler frames. These names never join the shared global list nor
# the owner/old-client lists, and no other file may use them.
FAILURE_METADATA_RENEWAL_ENTRY_BASENAMES=('cloud_client_renewal_entry.py',)
FAILURE_METADATA_RENEWAL_FRAME_FUNCTIONS=('<module>','require','sha','digest','private_read','read','save',
    'load','switch_plan','approved','materialized','delivered','_run_checked','run')
# Fixed safe renewal error names, allowed ONLY when EVERY frame belongs to the
# renewal entry basename. They are deliberately NOT appended to the legacy
# FAILURE_METADATA_ERROR_TYPES list; the second tuple is parsed separately.
FAILURE_METADATA_RENEWAL_ERROR_TYPES=('RenewalDeliveryHeld','PackageConflict')
# SEPARATE exact qualification shape, parsed independently: the legacy three
# keys PLUS qualificationStage, the exact trusted qualification error name and
# the fixed six-stage enum. This never joins the legacy/renewal error tuples and
# demands ONLY renewal-entry frames.
FAILURE_METADATA_QUALIFICATION_ERROR_TYPE='ClientQualificationHeld'
FAILURE_METADATA_QUALIFICATION_STAGES=('boundary','private-provider','private-initialize','private-recall',
    'shared-mcp','receipt')
FAILURE_METADATA_QUALIFICATION_KEYS=FAILURE_METADATA_KEYS+('qualificationStage',)

# SEPARATE backup-window shape, parsed independently of every legacy/global
# tuple above: the pinned backup entry emits exactly this fixed schema/error
# name with its own source frames only. None of these names joins the global
# gateway/owner/client/renewal allow-lists and no backup filename does.
BACKUP_FAILURE_METADATA_MAX_BYTES=8192
BACKUP_FAILURE_METADATA_SCHEMA='onoes-mind-backup-failure/v1'
BACKUP_FAILURE_METADATA_ERROR_TYPE='BackupHeld'
BACKUP_FAILURE_METADATA_KEYS=('schema','errorType','frames','privateStdioExcluded')
BACKUP_FAILURE_METADATA_FRAME_KEYS=('file','function','line')
BACKUP_FAILURE_METADATA_FILE='project_backup_entry.py'
BACKUP_FAILURE_METADATA_FUNCTIONS=('require','digest','unique','source_paths','read_profile',
    'checked_profile','writer_gate','preview','windows_backup_password','verify_completed_archive',
    'run_backup','main','<module>')


def _reject_duplicate_keys(pairs):
    seen=set()
    for key,_ in pairs:
        if key in seen:raise ValueError('duplicate JSON object key')
        seen.add(key)
    return dict(pairs)


def _valid_failure_frame(frame):
    if type(frame) is not dict or set(frame)!=set(FAILURE_METADATA_FRAME_KEYS):return False
    if frame['file'] not in FAILURE_METADATA_FRAME_FILES:return False
    function=frame['function']
    # Owner frames are validated as a file-specific set BEFORE the existing
    # gateway logic, so no owner name ever widens the global gateway list.
    if frame['file'] in FAILURE_METADATA_RENEWAL_ENTRY_BASENAMES:
        # Renewal frames are validated as a file-specific set BEFORE the old
        # client/gateway fallback: renewal names never widen any other list.
        if function not in FAILURE_METADATA_RENEWAL_FRAME_FUNCTIONS:return False
    elif frame['file'] in FAILURE_METADATA_OWNER_ENTRY_BASENAMES:
        if function not in FAILURE_METADATA_OWNER_FRAME_FUNCTIONS:return False
    elif frame['file'] in FAILURE_METADATA_CLIENT_ENTRY_BASENAMES:
        # Client frames are likewise a file-specific set BEFORE the gateway
        # fallback: client names never widen the global list and owner-only
        # names never validate on the client entry.
        if function not in FAILURE_METADATA_CLIENT_FRAME_FUNCTIONS:return False
    else:
        # The pinned entry's top-level handler frames its own module under <module>;
        # accept that name ONLY for the exact cloud_gateway_entry.py file, never elsewhere.
        if function=='<module>':
            if frame['file']!='cloud_gateway_entry.py':return False
        elif function not in FAILURE_METADATA_FRAME_FUNCTIONS:return False
    line=frame['line']
    return type(line) is int and 1<=line<=100000


def parse_failure_metadata(stderr):
    """Return only the pinned entry's trusted sanitized summary, else None.

    Exact bytes, bounded size, strict UTF-8, strict JSON with exact keys, a
    true privacy flag, an allow-listed error type and safe frames only. The
    separate exact qualification shape (old three keys PLUS a fixed stage, the
    trusted qualification error name and renewal-entry frames only) is accepted
    independently; every legacy three-key path is byte-for-byte unchanged. Any
    ambiguity (two or more valid lines) yields None. Raw stderr never escapes.
    """
    if type(stderr) is not bytes or len(stderr)>FAILURE_METADATA_MAX_BYTES:return None
    try:text=stderr.decode('utf-8')
    except UnicodeDecodeError:return None
    found=[]
    for line in text.splitlines():
        if len(line)>FAILURE_METADATA_MAX_LINE_CHARS:continue
        stripped=line.strip()
        if not stripped.startswith('{') or not stripped.endswith('}'):continue
        try:candidate=json.loads(stripped,object_pairs_hook=_reject_duplicate_keys)
        except (ValueError,RecursionError):continue
        if type(candidate) is not dict or candidate.get('messagesAndLocalsExcluded') is not True:continue
        keys=set(candidate)
        frames=candidate['frames'] if 'frames' in candidate else None
        if type(frames) is not list or not 1<=len(frames)<=FAILURE_METADATA_MAX_FRAMES:continue
        if not all(_valid_failure_frame(f) for f in frames):continue
        if keys==set(FAILURE_METADATA_QUALIFICATION_KEYS):
            # Separate exact qualification shape: old three keys PLUS the fixed
            # stage. Any legacy/renewal error name here is refused; a legacy
            # name carrying a stage takes no branch below and stays None.
            if candidate['errorType']!=FAILURE_METADATA_QUALIFICATION_ERROR_TYPE:continue
            if (type(candidate['qualificationStage']) is not str
                or candidate['qualificationStage'] not in FAILURE_METADATA_QUALIFICATION_STAGES
                or not all(f['file'] in FAILURE_METADATA_RENEWAL_ENTRY_BASENAMES for f in frames)):continue
            found.append({'errorType':candidate['errorType'],
                'messagesAndLocalsExcluded':True,'qualificationStage':candidate['qualificationStage'],
                'frames':[dict(f) for f in frames]})
            continue
        if keys!=set(FAILURE_METADATA_KEYS):continue
        # Existing legacy names first, then the separate fixed renewal tuple; an
        # unknown name stays None either way.
        if (candidate['errorType'] not in FAILURE_METADATA_ERROR_TYPES
            and candidate['errorType'] not in FAILURE_METADATA_RENEWAL_ERROR_TYPES):continue
        # A renewal-only error name is trusted ONLY when every frame belongs to
        # the exact renewal entry basename; any old client/gateway/owner frame or
        # a mixed frame set yields None. Old error types keep old behaviour.
        if (candidate['errorType'] in FAILURE_METADATA_RENEWAL_ERROR_TYPES
            and not all(f['file'] in FAILURE_METADATA_RENEWAL_ENTRY_BASENAMES for f in frames)):continue
        found.append({'errorType':candidate['errorType'],
            'messagesAndLocalsExcluded':True,
            'frames':[dict(f) for f in frames]})
    if len(found)!=1:return None
    return found[0]


def parse_backup_failure_metadata(stderr):
    """Return only the pinned backup entry's own sanitized failure line, else None.

    Pure and separate from parse_failure_metadata: exact bytes <=8192, strict
    UTF-8, at most ONE JSON-object-looking line overall. A line is
    object-looking when it STARTS with '{', even without a closing '}'; any
    such line is attempted strictly, and a malformed or duplicate-key
    object-looking line rejects the whole parse. Only ordinary prose is
    ignored. Exact four keys with the fixed backup schema/error name and a
    true privacy flag. Frames are 1..12 entries with exact file/function/line
    keys, the literal own backup basename only, an allow-listed own function
    and an int (never bool) line 1..1000000. Raw stderr, paths and messages
    never escape; only clean copied metadata returns.
    """
    if type(stderr) is not bytes or len(stderr)>BACKUP_FAILURE_METADATA_MAX_BYTES:return None
    try:text=stderr.decode('utf-8')
    except UnicodeDecodeError:return None
    found=[]
    for line in text.splitlines():
        stripped=line.strip()
        # STARTING with '{' is object-looking even without a closing '}': an
        # incomplete object line must never be skipped as prose, because that
        # could silently accept another metadata line despite the ambiguity.
        if not stripped.startswith('{'):continue
        try:candidate=json.loads(stripped,object_pairs_hook=_reject_duplicate_keys)
        # Any malformed/duplicate-key object-looking line makes the whole line
        # set ambiguous: strict exact-schema parsing never tolerates or reuses it.
        except (ValueError,RecursionError):return None
        if type(candidate) is not dict:found.append(None);continue
        if (set(candidate)!=set(BACKUP_FAILURE_METADATA_KEYS)
            or candidate['schema']!=BACKUP_FAILURE_METADATA_SCHEMA
            or candidate['errorType']!=BACKUP_FAILURE_METADATA_ERROR_TYPE
            or candidate['privateStdioExcluded'] is not True):found.append(None);continue
        frames=candidate['frames']
        if type(frames) is not list or not 1<=len(frames)<=FAILURE_METADATA_MAX_FRAMES:found.append(None);continue
        ok=True
        for frame in frames:
            if type(frame) is not dict or set(frame)!=set(BACKUP_FAILURE_METADATA_FRAME_KEYS):ok=False;break
            if frame['file']!=BACKUP_FAILURE_METADATA_FILE:ok=False;break
            if frame['function'] not in BACKUP_FAILURE_METADATA_FUNCTIONS:ok=False;break
            line_number=frame['line']
            if type(line_number) is not int or not 1<=line_number<=1000000:ok=False;break
        if not ok:found.append(None);continue
        found.append({'schema':BACKUP_FAILURE_METADATA_SCHEMA,'errorType':BACKUP_FAILURE_METADATA_ERROR_TYPE,
            'privateStdioExcluded':True,'frames':[dict(f) for f in frames]})
    if len(found)!=1 or found[0] is None:return None
    return found[0]


# ---------------------------------------------------------------------------
# Writer-gate metadata OBSERVATION only. The core native backup entry still
# owns the real writer gate and quiescence proof; this helper merely records
# fixed yes/no predicate snapshots around the existing native attempt so a lost
# transient receipt state after rollback is still observable. It is NEVER an
# authoritative quiescence proof and never bypasses or replaces writer_gate.
# Output carries ONLY the fixed schema, the fixed boolean predicates below and
# captureComplete. No raw path, ID, PID, tick, run ID, hash, scope, environment,
# exception message, stdio or receipt content ever leaves this helper.
# ---------------------------------------------------------------------------
BACKUP_WRITER_GATE_SCHEMA='onoes-cloud-backup-writer-gate-metadata/v1'
BACKUP_WRITER_GATE_RECEIPT_MAX_BYTES=65536
BACKUP_WRITER_GATE_READ_BYTES=BACKUP_WRITER_GATE_RECEIPT_MAX_BYTES+1
BACKUP_WRITER_GATE_ATTEMPT_SCHEMA='onoes-mind-project-service-attempt/v1'
BACKUP_WRITER_GATE_READY_SCHEMA='onoes-mind-project-service-owner/v1'
BACKUP_WRITER_GATE_RUN_ID=re.compile('[A-Za-z0-9:_-]{1,100}')
BACKUP_WRITER_GATE_SCOPE=('project','onoes-mind','shared')
BACKUP_WRITER_GATE_CHECKS=('gateShapeValid','stoppedKind','profileHashValid','receiptPathsCanonical',
    'attemptRead','readyRead','privateFilesQualified','attemptSchemaValid','attemptStarted',
    'readySchemaValid','readyStopped','sameProfileHash','expectedProfileHash','sameRunId','runIdValid',
    'samePid','pidValid','sameCreationTicks','creationTicksValid','storeMatches','environmentMatches',
    'scopeMatches')
BACKUP_WRITER_GATE_KEYS=tuple(sorted(set(BACKUP_WRITER_GATE_CHECKS)|
    {'schema','privateStdioExcluded','authoritativeQuiescenceProof','captureComplete'}))


def _writer_gate_shape(gate):
    if type(gate) is not dict or set(gate)!={'kind','attemptPath','readyPath','profileSha256'}:return False
    if gate['kind']!='stopped':return False
    return type(gate['profileSha256']) is str and bool(re.fullmatch('[a-f0-9]{64}',gate['profileSha256']))


def _writer_gate_canonical_path(p):
    if type(p) is not str or not p:return None
    q=Path(p)
    # Canonical path only: q.resolve() must equal q itself. Compared as Path
    # objects (never str spellings) so slash/case variants are not mistaken.
    if not q.is_absolute() or '..' in q.parts or len(q.parts)<2:return None
    if q.resolve()!=q:return None
    if not q.parent.is_dir():return None
    return q


def _writer_gate_int(value):
    # Exact int (never bool) that is strictly positive.
    if type(value) is bool or type(value) is not int:return None
    return value if value>0 else None


def _writer_gate_read_receipt(path):
    """Privately read ONE profile-selected owned receipt; return a dict or None.

    Bounds and strictness mirror the existing parsers: at most 65537 bytes are
    read, more than 65536 bytes, non-UTF-8 text, duplicate JSON keys and any
    non-object document are all refused. The caller decides which flag to set;
    nothing here raises and nothing here echoes receipt content.
    """
    from onoes_mind.enrollment_store import qualify_private_storage
    qualified=qualify_private_storage(path,kind='file')
    with Path(qualified).open('rb') as stream:raw=stream.read(BACKUP_WRITER_GATE_READ_BYTES)
    if len(raw)>BACKUP_WRITER_GATE_RECEIPT_MAX_BYTES:return None
    text=raw.decode('utf-8')
    document=json.loads(text,object_pairs_hook=_reject_duplicate_keys)
    if type(document) is not dict:return None
    return document


def backup_writer_gate_metadata(body):
    """Fixed yes/no writer-gate snapshot; observability only, never authority.

    Reads ONLY the two profile-selected owned receipt paths. captureComplete
    means both metadata documents were privately read, NOT that every predicate
    passed. Process liveness is never queried: the core native backup remains
    the only quiescence proof. Malformed, missing or unavailable metadata always
    yields fixed False flags; only Exception is caught, never BaseException, and
    no exception message is ever evaluated or returned. The body is never
    mutated.
    """
    flags={name:False for name in BACKUP_WRITER_GATE_CHECKS}
    capture_complete=False
    try:
        gate=body.get('writerGate') if type(body) is dict else None
        flags['gateShapeValid']=_writer_gate_shape(gate)
        # stoppedKind/profileHashValid may be computed independently when the
        # gate is a dict; only the full _writer_gate_shape controls any read.
        if type(gate) is dict:
            flags['stoppedKind']=gate.get('kind')=='stopped'
            flags['profileHashValid']=(type(gate.get('profileSha256')) is str
                and bool(re.fullmatch('[a-f0-9]{64}',gate['profileSha256'])))
        if flags['gateShapeValid']:
            attempt_path=_writer_gate_canonical_path(gate['attemptPath'])
            ready_path=_writer_gate_canonical_path(gate['readyPath'])
            distinct=(attempt_path is not None and ready_path is not None
                and attempt_path!=ready_path)
            flags['receiptPathsCanonical']=distinct
            if distinct:
                try:attempt_document=_writer_gate_read_receipt(attempt_path)
                except Exception:attempt_document=None
                try:ready_document=_writer_gate_read_receipt(ready_path)
                except Exception:ready_document=None
                flags['attemptRead']=attempt_document is not None
                flags['readyRead']=ready_document is not None
                # Both owned metadata documents must be successfully read: a
                # malformed or missing document means NOT qualified.
                flags['privateFilesQualified']=(attempt_document is not None
                    and ready_document is not None)
                capture_complete=attempt_document is not None and ready_document is not None
                if capture_complete:
                    a=attempt_document;r=ready_document
                    a_run=a.get('runId');r_run=r.get('runId')
                    a_pid=a.get('pid');r_pid=r.get('pid')
                    a_ticks=a.get('creationTicks');r_ticks=r.get('creationTicks')
                    a_profile=a.get('profileSha256');r_profile=r.get('profileSha256')
                    flags['attemptSchemaValid']=attempt_document.get('schema')==BACKUP_WRITER_GATE_ATTEMPT_SCHEMA
                    flags['attemptStarted']=attempt_document.get('state')=='started'
                    flags['readySchemaValid']=ready_document.get('schema')==BACKUP_WRITER_GATE_READY_SCHEMA
                    flags['readyStopped']=ready_document.get('state')=='stopped'
                    same_profile=(type(a_profile) is str and type(r_profile) is str
                        and a_profile==r_profile)
                    flags['sameProfileHash']=same_profile
                    flags['expectedProfileHash']=(same_profile and a_profile==gate['profileSha256'])
                    # Format validity and cross-document equality are SEPARATE:
                    # each value must independently be an exact positive int /
                    # matching regex string; equality is its own distinct flag.
                    run_id_valid=(type(a_run) is str and type(r_run) is str
                        and bool(BACKUP_WRITER_GATE_RUN_ID.fullmatch(a_run))
                        and bool(BACKUP_WRITER_GATE_RUN_ID.fullmatch(r_run)))
                    flags['runIdValid']=run_id_valid
                    flags['sameRunId']=(run_id_valid and a_run==r_run)
                    pid_valid=(_writer_gate_int(a_pid) is not None
                        and _writer_gate_int(r_pid) is not None)
                    flags['pidValid']=pid_valid
                    flags['samePid']=(pid_valid and a_pid==r_pid)
                    ticks_valid=(_writer_gate_int(a_ticks) is not None
                        and _writer_gate_int(r_ticks) is not None)
                    flags['creationTicksValid']=ticks_valid
                    flags['sameCreationTicks']=(ticks_valid and a_ticks==r_ticks)
                    binding=body.get('binding')
                    if type(binding) is dict:
                        expected_store=binding.get('store_id')
                        expected_environment=binding.get('environment')
                        flags['storeMatches']=(type(expected_store) is str and bool(expected_store)
                            and r.get('storeId')==expected_store)
                        flags['environmentMatches']=(type(expected_environment) is str
                            and bool(expected_environment) and r.get('environment')==expected_environment)
                    scope=r.get('scopeId')
                    flags['scopeMatches']=(type(scope) is str
                        and tuple(scope.split('/'))==BACKUP_WRITER_GATE_SCOPE)
    except Exception:
        # Any unexpected body/shape fault keeps the fixed all-False snapshot.
        pass
    result={'schema':BACKUP_WRITER_GATE_SCHEMA,'privateStdioExcluded':True,
        'authoritativeQuiescenceProof':False,'captureComplete':capture_complete}
    for name in BACKUP_WRITER_GATE_CHECKS:result[name]=flags[name]
    return result


def execute_once(argv,*,evidence,label,stdin=None,private_stdout=False,timeout=180,backup_metadata=False):
    """Run one bounded child; a lost transport is never proof a peer retired."""
    from onoes_mind.enrollment_store import qualify_private_storage
    require(type(argv) is list and all(type(a) is str and '\x00' not in a for a in argv)
        and re.fullmatch('[a-z][a-z0-9-]{0,79}',label)
        and (stdin is None or type(stdin) is bytes) and type(private_stdout) is bool
        and isinstance(timeout,(int,float)) and 0<timeout<=600
        and type(backup_metadata) is bool)
    evidence=qualify_private_storage(Path(evidence))
    save(evidence/(label+'-TRANSPORT-ATTEMPT.json'),{'automaticRetry':False,'privateStdioExcluded':True})
    try:
        stream={'stdin':subprocess.DEVNULL} if stdin is None else {'input':stdin}
        result=subprocess.run(argv,**stream,capture_output=True,timeout=timeout,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except BaseException as error:
        save(evidence/(label+'-TRANSPORT-UNKNOWN.json'),{'errorType':type(error).__name__,
            'remoteActorRetirement':'NOT_PROVEN','automaticRetry':False,'privateStdioExcluded':True})
        raise PhaseTransportHeld('Native transport uncertain; reconcile existing actor and receipts, do not resend') from None
    # Child stderr may contain private data. Retain only its size/hash here;
    # authoritative native phase receipts, not arbitrary text, drive recovery.
    summary={'exitCode':result.returncode,'stdoutBytes':len(result.stdout),
        'stderrBytes':len(result.stderr),'stdoutSha256':hashlib.sha256(result.stdout).hexdigest(),
        'stderrSha256':hashlib.sha256(result.stderr).hexdigest(),'privateStdioExcluded':True}
    # Only the pinned entry's own trusted sanitized summary line may be journalled;
    # any other stderr text (prose, messages, locals, paths) stays unparsed and unsaved.
    if result.returncode!=0:
        # backup_metadata=True (the backup transport only) selects the separate
        # backup parser; the default False keeps the legacy parser unchanged.
        metadata=(parse_backup_failure_metadata(result.stderr) if backup_metadata
            else parse_failure_metadata(result.stderr))
        if metadata is not None:summary['failureMetadata']=metadata
    save(evidence/(label+'-TRANSPORT-RESULT.json'),summary)
    require(result.returncode==0 and len(result.stdout)<=262144)
    if private_stdout:return result.stdout
    value=json.loads(result.stdout)
    require(type(value) is dict)
    return value


class NativePhases:
    """Concrete commands for existing entries; no callback or shell expansion."""
    WINDOWS=('inspect-old','retire-old','start-new','inspect-new','retire-new','restore-original','start-original')
    GATEWAY=('stop','verify-stopped','release','verify-running','rehold','verify-rollback-stopped',
        'release-original','verify-original-running')
    CLIENT=('materialize','capture','export-curated','deliver','select','restore','qualify-held','qualify-original-held')
    # Renewal-window plan schema (separate source slice). Only these client phases
    # route through the renewal client entry; 'qualify-original-held' alone uses the
    # ORIGINAL pinned client entry as read-only original-config verification after
    # rollback. This is not an old enrollment retry and never a phase fallback.
    RENEWAL_CLIENT=('materialize','deliver','select','qualify-held','restore')
    RENEWAL_SCHEMA='onoes-cloud-renewal-window/v1'

    def __init__(self,plan,plan_sha256,authorization,evidence):
        # A NEW renewal plan is never a translated legacy plan: exact v3 auth,
        # exact decision, plan-hash bound. Renewal accepts the SAME two forms as
        # the master entry: no legacyCasePolicy key -> exact 4-key v3; present
        # key -> descriptor-validated + exact 5-key v3 with matching
        # legacyCaseSha256. This explicit extension preserves the completion
        # proof/_test_accounting requirements; it is not a guard bypass and no
        # unknown actor is retired. Old v1/v2 auth never blesses a renewal plan
        # and this helper is not activation authority; the master still refuses
        # the new schema until the next separate source slice. Construction
        # performs no operation and reads no policy file.
        self.renewal=False
        try:
            if type(plan) is dict and plan.get('schema')==self.RENEWAL_SCHEMA:
                # New mode only: hash-bound v3, either the exact 4-key form or
                # the exact 5-key form bound to a validated descriptor.
                self.renewal=True
                require(type(plan_sha256) is str and re.fullmatch('[a-f0-9]{64}',plan_sha256)
                    and type(authorization) is dict)
                if 'legacyCasePolicy' in plan:
                    descriptor=plan['legacyCasePolicy']
                    require(type(descriptor) is dict
                        and set(descriptor)=={'path','sha256','originalAttempts'}
                        and type(descriptor['sha256']) is str
                        and re.fullmatch('[a-f0-9]{64}',descriptor['sha256'])
                        and authorization=={'schema':'onoes-cloud-install-authorization/v3','owner':'Eddie',
                            'decision':'approve_cyony_existing_home_and_mesh_reader_renewal_window',
                            'planSha256':plan_sha256,'legacyCaseSha256':descriptor['sha256']})
                else:
                    require(authorization=={'schema':'onoes-cloud-install-authorization/v3','owner':'Eddie',
                        'decision':'approve_cyony_existing_home_and_mesh_reader_renewal_window','planSha256':plan_sha256})
            else:
                # Mirror the master entry owner_authorization contract exactly. No legacyCasePolicy key
                # keeps the old strict v1 form; a present descriptor demands an explicit hash-bound v2.
                # A null/malformed descriptor never falls back to v1 and v2 is never forged into v1.
                # Construction performs no operation; the entry still owns full pinned case/attempt checks.
                require(type(plan) is dict and type(plan_sha256) is str
                    and re.fullmatch('[a-f0-9]{64}',plan_sha256) and type(authorization) is dict)
                if 'legacyCasePolicy' not in plan:
                    require(authorization=={'schema':'onoes-cloud-install-authorization/v1','owner':'Eddie',
                        'decision':'approve_cyony_private_home_and_mesh_reader','planSha256':plan_sha256})
                else:
                    descriptor=plan['legacyCasePolicy']
                    require(type(descriptor) is dict and set(descriptor)=={'path','sha256','originalAttempts'}
                        and type(descriptor['sha256']) is str and re.fullmatch('[a-f0-9]{64}',descriptor['sha256'])
                        and authorization=={'schema':'onoes-cloud-install-authorization/v2','owner':'Eddie',
                            'decision':'approve_cyony_private_home_and_mesh_reader_with_exact_legacy_case_policy',
                            'planSha256':plan_sha256,'legacyCaseSha256':descriptor['sha256']})
                # The original master still rejects the renewal schema until the next separate slice.
                require(plan.get('schema')!='onoes-cloud-renewal-window/v1')
        except (AttributeError,TypeError,KeyError,IndexError):
            self.renewal=False
            raise PhaseTransportHeld('Exact native phase is unconfirmed; preserve original receipts') from None
        # The enclosing entry checks the raw master-plan SHA. This helper also
        # refuses a broader identity, scope or task regardless of child inputs.
        require(plan.get('schema') in ('onoes-cloud-install-window/v1',self.RENEWAL_SCHEMA)
            and plan.get('agentId')=='cyony'
            and plan.get('readerPrincipal')=='context-cyony' and plan.get('sharedProject')=='onoes-mesh'
            and plan.get('modelCalls')==0 and plan.get('maintenanceTask')=='ONOes Mesh Workroom Recovery')
        # New mode demands a strict int zero; bool or any other modelCalls value denies.
        if self.renewal:require(type(plan.get('modelCalls')) is int and plan.get('modelCalls')==0)
        self.plan=plan;self.evidence=Path(evidence)

    def local(self,kind,phase,*,label):
        # Renewal owner phases are strictly separate: renew/revoke-renewed only in
        # new mode, admit/revoke only in old mode. No fallback, and the exact
        # pinned owner entry and its command recipe stay unchanged in both modes.
        owner_phases=('renew','revoke-renewed') if self.renewal else ('admit','revoke')
        require(kind in ('windows','owner') and phase in (self.WINDOWS if kind=='windows' else owner_phases))
        value=self.plan[kind]
        expected='cloud_windows_entry.py' if kind=='windows' else 'cloud_owner_entry.py'
        entry=Path(value['entryPath']);python=Path(self.plan['python'])
        require(entry.name==expected and entry.is_absolute() and entry.resolve(strict=True)==entry
            and digest(entry)==value['entrySha256'] and digest(value['planPath'])==value['planSha256']
            and python.is_absolute() and python.resolve(strict=True)==python
            and digest(python)==self.plan['pythonSha256'])
        # The global transport ceiling stays 600. Windows mutating phases need
        # the full envelope for native role graceful-stop/readiness; every
        # other local phase keeps the default 180 explicitly.
        timeout=600 if kind=='windows' and phase in ('retire-old','retire-new','start-new','start-original') else 180
        return execute_once([str(python),'-I','-B',str(entry),phase,value['planPath'],
            value['planSha256'],value['authorizationPath']],evidence=self.evidence,label=label,timeout=timeout)

    def backup(self,which,*,label):
        from onoes_mind.enrollment_store import qualify_private_storage
        require(which in ('before','after'))
        value=self.plan['backups'][which];python=Path(self.plan['python']);entry=Path(value['entryPath'])
        require(entry.name=='project_backup_entry.py' and entry.is_absolute() and entry.resolve(strict=True)==entry
            and digest(entry)==value['entrySha256'] and digest(value['profilePath'])==value['profileSha256']
            and digest(value['approvalPath'])==value['approvalSha256']
            and python.is_absolute() and python.resolve(strict=True)==python
            and digest(python)==self.plan['pythonSha256'])
        profile=qualify_private_storage(Path(value['profilePath']),kind='file')
        qualify_private_storage(Path(value['approvalPath']),kind='file')
        body=json.loads(profile.read_bytes())
        require(body['archiveCredentialMode']=='windows-local' and body['resultPath']==value['resultPath']
            and not os.path.lexists(body['resultPath']) and not os.path.lexists(body['attemptPath']))
        # The existing native CLI intentionally prints prose. Execute its real
        # --run action, then qualify its own protected result rather than
        # interpreting a preview or the words "Backup COMPLETE" as evidence.
        # Observation only, before rollback can rewrite the transient writer
        # receipts: fixed yes/no snapshots of the writer-gate metadata. These
        # snapshots are NEVER a quiescence proof and never gate or bypass the
        # core native writer_gate; captureComplete=False changes nothing here.
        save(self.evidence/(label+'-WRITER-GATE-BEFORE.json'),backup_writer_gate_metadata(body))
        try:
            execute_once([str(python),'-I','-B',str(entry),'--profile',value['profilePath'],
                '--sha',value['profileSha256'],'--approval',value['approvalPath'],'--run'],
                evidence=self.evidence,label=label,timeout=600,private_stdout=True,backup_metadata=True)
        except Exception as error:
            # Fresh snapshot immediately after the native failure and before any
            # rollback. Only this OPTIONAL post-failure logging fault is
            # suppressed; the original exception always re-raises unchanged.
            # KeyboardInterrupt/SystemExit (BaseException) never reach here.
            try:
                save(self.evidence/(label+'-WRITER-GATE-FAILED.json'),backup_writer_gate_metadata(body))
            except Exception:pass
            # Bare re-raise: the SAME exception object always propagates; the
            # optional post-failure logging fault above never masks it.
            raise
        result_path=qualify_private_storage(Path(body['resultPath']),kind='file')
        result=json.loads(result_path.read_bytes())
        # Path identity only: exact str spellings compared as absolute pathlib Paths, so Windows
        # slash/case variants of the same location match. Never samefile/resolve: a hardlink,
        # symlink or relative alias to the same bytes stays a different archive.
        reported=Path(result['archive']) if type(result['archive']) is str else None
        approved=Path(body['encryptedBackup']) if type(body['encryptedBackup']) is str else None
        same=(reported is not None and approved is not None and reported.is_absolute()
            and approved.is_absolute() and '..' not in reported.parts and '..' not in approved.parts
            and reported==approved)
        require(result['profileSha256']==value['profileSha256'] and result['status']=='backup_complete_inactive'
            and result['archiveRehearsal']=='PASS' and same
            and digest(result['archive'])==result['archiveSha256'] and result['serviceStarted'] is False)
        return result

    def remote(self,kind,phase,*,label,stdin=None):
        # New mode: only the five renewal client phases use the renewal client
        # entry; exactly 'qualify-original-held' routes to the ORIGINAL pinned
        # client entry (read-only original-config verification after rollback).
        # capture/export-curated are disallowed in new mode; old mode keeps its
        # full whitelist and original client descriptor unchanged.
        if self.renewal:
            client_phases=self.RENEWAL_CLIENT+('qualify-original-held',)
            require(kind in ('gateway','client') and phase in (self.GATEWAY if kind=='gateway' else client_phases)
                and not (kind=='client' and phase in ('capture','export-curated')))
        else:
            require(kind in ('gateway','client') and phase in (self.GATEWAY if kind=='gateway' else self.CLIENT))
        require(stdin is None or (kind=='client' and phase=='deliver' and len(stdin)<=8192))
        remote=self.plan['remote'];value=remote[kind];ssh=remote['sshArgv']
        require(type(ssh) is list and ssh[-1]=='root@100.106.29.72'
            and re.fullmatch('[a-f0-9]{64}',remote['containerId'])
            and remote['python']=='/opt/hermes/.venv/bin/python3')
        # Pin the exact previously approved SSH recipe; caller cannot replace
        # it with a password, forwarding, host-key bypass or another route.
        require(hashlib.sha256(json.dumps(ssh,separators=(',',':')).encode()).hexdigest()
            ==remote['sshArgvSha256']==APPROVED_SSH_SHA256)
        options={ssh[i+1] for i,a in enumerate(ssh[:-1]) if a=='-o'}
        require({'BatchMode=yes','StrictHostKeyChecking=yes','ForwardAgent=no','ForwardX11=no',
            'ClearAllForwardings=yes','PasswordAuthentication=no','KbdInteractiveAuthentication=no',
            'IdentityAgent=none','IdentitiesOnly=yes','PreferredAuthentications=publickey','UpdateHostKeys=no'}<=options
            and '-T' in ssh and '-i' in ssh and not any(a in ssh for a in ('-n','-L','-R','-D','-A','-X','-Y','-tt')))
        if kind=='gateway':expected='cloud_gateway_entry.py'
        elif self.renewal and phase=='qualify-original-held':
            # Separately fixed descriptor: only this exact phase selects the
            # ORIGINAL client entry; no caller entry override, no other phase.
            # The whole descriptor (entry, plan hash, auth) swaps here, and
            # entryPath is read AFTER the swap so the new client basename never
            # validates the original route and vice versa.
            value=remote['originalClient'];expected='cloud_client_entry.py'
        elif self.renewal:expected='cloud_client_renewal_entry.py'
        else:expected='cloud_client_entry.py'
        entry=value['entryPath']
        require(entry.startswith('/opt/data/') and Path(entry).name==expected
            and re.fullmatch('[a-f0-9]{64}',value['planSha256']))
        command=shlex.join(['docker','exec','--user','10000:10000','-i',remote['containerId'],remote['python'],
            '-I','-B',entry,phase,value['planPath'],value['planSha256'],value['authorizationPath']])
        return execute_once(ssh+[command],evidence=self.evidence,label=label,stdin=stdin,
            private_stdout=(kind=='client' and phase=='export-curated'))
