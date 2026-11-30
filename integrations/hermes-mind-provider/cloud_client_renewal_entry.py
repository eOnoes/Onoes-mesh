"""Explicit cold client renewal, reusing installed code and the native hold.

Source only. No credential issuance, curated import, gateway start or retry.
The parent rollout must separately approve and pin this finite operation.
"""
from dataclasses import replace
import base64,hashlib,importlib.util,json,os,re,stat,sys,traceback
from pathlib import Path

PHASES=('materialize','deliver','select','qualify-held','restore')
PINNED=('cloud_client_entry.py','cloud_gateway_entry.py','cloud_native_gateway.py',
    'cloud_client_package.py','cloud_renewal_profiles.py','cloud_renewal_install.py',
    'cloud_custody_delivery.py','portable_owner_switch.py','owner_profile_switch.py',
    'cloud_curated_transfer.py')

class ClientHeld(RuntimeError):pass

def require(ok):
    if not ok:raise ClientHeld('Cloud client operation is unconfirmed; preserve the original window')

def sha(raw):return hashlib.sha256(raw).hexdigest()

def digest(path):return sha(Path(path).read_bytes())

def private_read(path,limit=262144):
    p=Path(path);require(p.is_absolute() and p.resolve(strict=True)==p)
    s=p.stat();require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid()
        and not stat.S_IMODE(s.st_mode)&0o077 and s.st_nlink==1 and s.st_size<=limit)
    return p.read_bytes()

def read(path):
    def unique(pairs):
        result={}
        for k,v in pairs:require(k not in result);result[k]=v
        return result
    result=json.loads(private_read(path),object_pairs_hook=unique);require(type(result) is dict);return result

def save(path,value,*,raw=False):
    data=value if raw else json.dumps(value,sort_keys=True,allow_nan=False).encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())

def load(name,pin):
    path=Path(__file__).with_name(name)
    require(path.resolve(strict=True)==path and digest(path)==pin)
    spec=importlib.util.spec_from_file_location(name.removesuffix('.py'),path)
    module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
    return module

def switch_plan(plan,layout,*,restore=False):
    api=load('portable_owner_switch.py',plan['executors']['portable_owner_switch.py'])
    meta=layout.descriptor();home=Path(plan['home'])
    args=dict(home=home,home_profile=meta['homeProfile'],home_sha256=meta['homeProfileSha256'],
        reader_profile=meta['readerProfile'],reader_sha256=meta['readerProfileSha256'],reader_python=meta['readerPython'],
        agent_id='cyony',project_id='onoes-mesh',principal_id='context-cyony',
        expected_config_sha256=plan['configurationBeforeSha256'])
    if not restore:return api,api.prepare_switch(**args)
    import hermes_yaml as yaml
    raw=private_read(Path(plan['evidence'])/'config-before/hermes-config-before-mind.yaml',1024*1024)
    require(sha(raw)==plan['configurationBeforeSha256'])
    original=yaml.safe_load(raw.decode('utf-8-sig'));require(type(original) is dict)
    prepared=api.PortableSwitch(home,Path(args['home_profile']),args['home_sha256'],Path(args['reader_profile']),
        args['reader_sha256'],Path(args['reader_python']),Path(meta['readerEntry']),'cyony','onoes-mesh','context-cyony',
        plan['configurationBeforeSha256'],raw,original,{})
    return api,replace(prepared,proposed=api.proposed_settings(prepared))


def approved(phase,plan_path,pin,auth_path):
    require(os.name=='posix' and sys.flags.isolated==1 and sys.dont_write_bytecode
        and phase in PHASES and type(pin) is str and re.fullmatch(r'[0-9a-f]{64}',pin)
        and digest(plan_path)==pin)
    plan=read(plan_path)
    require(plan['schema']=='onoes-cloud-client-renewal-operation/v1'
        and plan['agentId']=='cyony' and plan['readerPrincipal']=='context-cyony'
        and plan['sharedProject']=='onoes-mesh'
        and read(auth_path)=={'schema':'onoes-cloud-client-operation-authorization/v1',
            'owner':'Eddie','decision':'approve_cyony_existing_home_and_mesh_reader_renewal',
            'planSha256':pin}
        and digest(__file__)==plan['executors']['cloud_client_renewal_entry.py'])
    for name in PINNED:
        path=Path(__file__).with_name(name)
        require(path.resolve(strict=True)==path and digest(path)==plan['executors'][name])
    sys.path.insert(0,str(Path(__file__).parent))
    package_api=load('cloud_client_package.py',plan['executors']['cloud_client_package.py'])
    profiles=load('cloud_renewal_profiles.py',plan['executors']['cloud_renewal_profiles.py'])
    core=load('cloud_client_entry.py',plan['executors']['cloud_client_entry.py'])
    gateway=load('cloud_gateway_entry.py',plan['executors']['cloud_gateway_entry.py'])
    g=plan['gateway'];gate=gateway.approved_inputs(g['planPath'],g['sha256'],g['authorizationPath'])
    require(plan['home']==gate['home'] and plan['evidence']==gate['evidence'])
    stopped='verify-rollback-stopped' if phase=='restore' and (Path(plan['evidence'])/'rollback/GATEWAY-STOPPED.json').exists() else 'verify-stopped'
    def held():
        require(gateway.run_phase(stopped,g['planPath'],g['sha256'],g['authorizationPath'])['verified'] is True)
        return True
    held()
    package=package_api.load_bundle(plan['bundlePath'],plan['bundleSha256'])
    require(package.home==plan['home'] and package.descriptor()['endpoint']==plan['endpoint'])
    anchor=plan['priorPublicMaterialization']
    require(type(anchor) is dict and set(anchor)=={'path','sha256'})
    path=Path(anchor['path']);require(path.is_absolute() and path.name=='MATERIALIZED.json'
        and path.resolve(strict=True)==path and sha(private_read(path))==anchor['sha256'])
    core.installed({**plan,'evidence':str(path.parent)},package)
    # Only now is the verified installed SDK on the import path. Delivery uses it.
    load('cloud_renewal_install.py',plan['executors']['cloud_renewal_install.py'])
    load('cloud_custody_delivery.py',plan['executors']['cloud_custody_delivery.py'])
    layout=profiles.build_renewal_profiles(package,attempt_id=plan['renewalAttemptId'])
    expected=layout.descriptor();given=plan['renewalProfiles']
    require(type(given) is dict and set(given)==set(expected))
    for key,value in expected.items():require(type(given[key]) is type(value) and given[key]==value)
    return plan,gate,held,core,package,gateway,layout


def materialized(plan,layout):
    meta=layout.metadata;home=Path(plan['home']);root=Path(meta['root'])
    for name,raw in layout.files.items():require(private_read(home/name,len(raw)+1)==raw)
    expected={'schema':'onoes-cloud-renewal-profiles-materialized/v1','home':meta['home'],
        'attemptId':meta['attemptId'],'root':str(root),
        'publicManifestSha256':meta['publicManifestSha256'],
        'profileManifestSha256':meta['profileManifestSha256'],
        'homeProfileSha256':meta['homeProfileSha256'],'readerProfileSha256':meta['readerProfileSha256'],
        'createdFiles':sorted(str(home/name) for name in layout.files),
        'publicCodeReused':True,'newCustodyEmpty':True,'activated':False,
        'credentialsCreated':False,'configChanged':False,'oldCustodyTouched':False}
    saved=read(Path(plan['evidence'])/'RENEWAL-MATERIALIZED.json')
    require(set(saved)==set(expected))
    for key,value in expected.items():require(type(saved[key]) is type(value) and saved[key]==value)
    require(all(type(p) is str for p in saved['createdFiles']))
    return saved


def delivered(plan,layout):
    saved=read(Path(plan['evidence'])/'RENEWAL-DELIVERED.json');meta=layout.metadata
    expected={'schema':'onoes-cloud-renewal-custody-delivery/v1','agentId':'cyony',
        'readerPrincipal':'context-cyony','attemptId':meta['attemptId'],
        'publicManifestSha256':meta['publicManifestSha256'],
        'profileManifestSha256':meta['profileManifestSha256'],
        'sdkReadbackVerified':True,'configChanged':False,'modelCalls':0,
        'credentialsPrinted':False,'oldCustodyTouched':False}
    require(set(saved)==set(expected)|{'files'})
    for key,value in expected.items():require(type(saved[key]) is type(value) and saved[key]==value)
    require(type(saved['files']) is dict and set(saved['files'])=={'home.json','context.json','intent.key'})
    custody=Path(meta['custodyDirectory'])
    for name,pin in saved['files'].items():
        require(type(pin) is str and re.fullmatch(r'[0-9a-f]{64}',pin)
            and sha(private_read(custody/name,8192))==pin)
    return saved


def _run_checked(phase,pin,context):
    require(phase in PHASES)
    plan,gate,held,core,package,gateway,layout=context
    held();evidence=Path(plan['evidence']);home=Path(plan['home'])
    delivery=sys.modules['cloud_custody_delivery'];installer=sys.modules['cloud_renewal_install']
    require(delivery.verify_public_files(package) is True)
    # A failed early materialization/delivery must not require fresh files to
    # prove that the original configuration was never changed.
    if phase=='restore' and digest(home/'config.yaml')==plan['configurationBeforeSha256']:
        held();return {'verified':True,'originalConfigurationAlreadySelected':True}
    if phase in ('materialize','qualify-held'):
        # Native drift since the canonical import is denied before any attempt,
        # new profile or provider delegation. Receipt metadata only; restore stays independent.
        transfer=load('cloud_curated_transfer.py',plan['executors']['cloud_curated_transfer.py'])
        try:baseline=transfer.verify_native_baseline(home,
            expected_sources=plan['nativeBaseline'],assert_quiescent=held)
        except transfer.TransferHold:raise ClientHeld(
            'Cloud client operation is unconfirmed; preserve the original window') from None
        save(evidence/'NATIVE-BASELINE-MATERIALIZE.json' if phase=='materialize'
            else evidence/'NATIVE-BASELINE-QUALIFY-HELD.json',baseline)
    attempt={'planSha256':pin,'automaticRetry':False,'attemptId':plan['renewalAttemptId']}
    if phase=='materialize':
        save(evidence/'RENEWAL-MATERIALIZE-ATTEMPT.json',attempt)
        receipt=installer.materialize_renewal_profiles(package,layout,
            assert_public=lambda:delivery.verify_public_files(package),assert_quiescent=held)
        held();save(evidence/'RENEWAL-MATERIALIZED.json',receipt)
        return {'verified':True,'publicCodeReused':True,'credentialsCreated':False,'configChanged':False}
    receipt=materialized(plan,layout)
    if phase=='deliver':
        save(evidence/'RENEWAL-DELIVERY-ATTEMPT.json',attempt)
        raw=sys.stdin.buffer.read(8193);require(len(raw)<=8192)
        data=json.loads(raw);require(type(data) is dict and set(data)=={'homeToken','readerToken','intentKeyBase64'})
        result=delivery.provision_renewal(package,layout,receipt,
            home_token=data['homeToken'],reader_token=data['readerToken'],
            intent_key=base64.b64decode(data['intentKeyBase64'],validate=True))
        data=raw=None;held();save(evidence/'RENEWAL-DELIVERED.json',result)
        return {'verified':True,'custodyReadback':True}
    if phase=='select':
        delivered(plan,layout)
        require(gate['releasePins'][str(home/'config.yaml')]==plan['selectedConfigurationSha256'])
        api,prepared=switch_plan(plan,layout)
        save(evidence/'RENEWAL-CONFIG-ATTEMPT.json',attempt)
        folder=evidence/'config-before';require(not os.path.lexists(folder));folder.mkdir(mode=0o700)
        result=api.install_switch(prepared,backup_directory=folder,assert_quiescent=held)
        held();require(digest(home/'config.yaml')==plan['selectedConfigurationSha256'])
        save(evidence/'RENEWAL-CONFIG-SELECTED.json',result)
        return {'verified':True,'gatewayReleased':False}
    if phase=='qualify-held':
        delivered(plan,layout)
        # Fixed qualification stage only: the trusted core raises its own
        # ClientQualificationHeld; no real connection failure is inferred or fixed.
        return core.qualify_selected_profiles(plan,layout.descriptor(),held,diagnostics=True)
    # Original config differs: require the real confirmed switch receipt.
    receipt=read(evidence/'RENEWAL-CONFIG-SELECTED.json')
    api,prepared=switch_plan(plan,layout,restore=True)
    result=api.rollback_switch(prepared,receipt,assert_quiescent=held)
    held();require(digest(home/'config.yaml')==plan['configurationBeforeSha256'])
    save(evidence/'RENEWAL-CONFIG-RESTORED.json',result)
    return {'verified':True,'originalConfigurationRestored':True}


def run(phase,plan_path,pin,auth_path):
    context=approved(phase,plan_path,pin,auth_path)
    plan,_,_,_,_,gateway,_=context
    with gateway.operation_scope(plan['evidence'],plan['gateway']['sha256']):
        return _run_checked(phase,pin,context)


QUALIFICATION_STAGES=('boundary','private-provider','private-initialize','private-recall',
    'shared-mcp','receipt')


def failure_metadata(error):
    """Return only trusted own frames and an optional fixed qualification stage."""
    own=[{'file':Path(f.filename).name,'function':f.name,'line':f.lineno}
        for f in traceback.extract_tb(error.__traceback__)
        if Path(f.filename).name==Path(__file__).name]
    payload={'errorType':type(error).__name__,'frames':own[-12:],
        'messagesAndLocalsExcluded':True}
    core=sys.modules.get('cloud_client_entry')
    trusted=getattr(core,'ClientQualificationHeld',None)
    if (type(trusted) is type and type(error) is trusted
        and getattr(core,'QUALIFICATION_STAGES',())==QUALIFICATION_STAGES):
        stage=getattr(error,'qualification_stage',None)
        if type(stage) is str and stage in QUALIFICATION_STAGES:
            payload['qualificationStage']=stage
    return payload


if __name__=='__main__':
    try:
        require(len(sys.argv)==5)
        print(json.dumps(run(*sys.argv[1:]),sort_keys=True),flush=True)
    except Exception as error:
        print('Cloud renewal client held; preserve custody and receipts. Do not repeat.',file=sys.stderr)
        # Keep only this entry's own operation callsite frames; external SDK or
        # stdlib filenames, functions and private paths never reach the payload.
        # No extra filesystem resolve/read happens inside this handler.

        payload=failure_metadata(error)

        print(json.dumps(payload,sort_keys=True),file=sys.stderr)
        raise SystemExit(1)
