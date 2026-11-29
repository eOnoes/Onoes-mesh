"""QFN087 pure inactive renewal profile builder.

Creates two NEW public profile BYTES plus metadata for a renewal attempt under
<home>/onoes-mind/cyony/renewals/<attemptId>/review. Retained old custody and
profiles are never touched: this module performs no filesystem, network,
subprocess, credential or runtime operation. A separately approved installer
would create the fresh paths later; nothing here materializes them.
"""
from dataclasses import dataclass
import json
import re
from types import MappingProxyType

from cloud_client_package import (CLIENT,SDK,TOOL,PackageConflict,absolute,
    build_package,encoded,require,sha,verify_package)

_ATTEMPT=re.compile(r'[a-z0-9][a-z0-9_-]{0,95}')
_HOME_KEYS=('credential_file','intent_key_file','journal_directory','review_ref')
_READER_KEYS=('credential_file','review_ref')


@dataclass(frozen=True)
class RenewalProfiles:
    files:object
    metadata:object

    def descriptor(self):
        return {**dict(self.metadata),'activated':False,'credentialsCreated':False,
            'configChanged':False,'oldCustodyTouched':False}


def _loads(raw):
    def unique(pairs):
        require(len({key for key,_ in pairs})==len(pairs))
        return dict(pairs)
    value=json.loads(raw,object_pairs_hook=unique)
    require(type(value) is dict)
    return value


def _build_renewal_profiles(package,*,attempt_id):
    verify_package(package)
    require(type(attempt_id) is str and _ATTEMPT.fullmatch(attempt_id))
    home=absolute(package.home)
    meta=dict(package.descriptor())
    require(meta['agentId']=='cyony' and meta['readerPrincipal']=='context-cyony')
    require(meta['sharedProject']=='onoes-mesh' and meta['sdkRoot']==str(home/SDK))
    require(meta['readerMcp']=='1.26.0' and meta['nativeMcpChanged'] is False)
    client=home/CLIENT
    old_home=str(client/'review/home-profile.json')
    old_reader=str(client/'review/shared-reader.json')
    require(meta['homeProfile']==old_home and meta['readerProfile']==old_reader)
    home_name=CLIENT+'/review/home-profile.json'
    reader_name=CLIENT+'/review/shared-reader.json'
    require(home_name in package.files and reader_name in package.files)
    require(sha(package.files[home_name])==meta['homeProfileSha256']
        and sha(package.files[reader_name])==meta['readerProfileSha256'])
    home_profile=_loads(package.files[home_name])
    reader_profile=_loads(package.files[reader_name])
    require(home_profile['schema']=='onoes-mind-hermes-provider/posix-v1'
        and home_profile['hermes_home']==package.home
        and home_profile['agent_id']=='cyony'
        and home_profile['mind_source']==str(home/SDK)
        and home_profile['home_endpoint']==meta['endpoint']
        and home_profile['shared_project_tool']==TOOL)
    require(home_profile['credential_file']==str(client/'custody/home.json')
        and home_profile['intent_key_file']==str(client/'custody/intent.key')
        and home_profile['journal_directory']==str(client/'intents'))
    require(reader_profile['schema']=='onoes-mind/remote-project-mcp/v1'
        and reader_profile['mind_source']==str(home/SDK)
        and reader_profile['principal_id']=='context-cyony'
        and reader_profile['project_id']=='onoes-mesh'
        and reader_profile['scope_id']=='project/onoes-mind/shared'
        and reader_profile['endpoint']==meta['endpoint']
        and reader_profile['credential_file']==str(client/'custody/context.json'))
    root=home/CLIENT/'renewals'/attempt_id
    relative_root=CLIENT+'/renewals/'+attempt_id
    new_home=dict(home_profile)
    new_home['credential_file']=str(root/'custody/home.json')
    new_home['intent_key_file']=str(root/'custody/intent.key')
    new_home['journal_directory']=str(root/'intents')
    new_home['review_ref']='owner-cyony-renewal-'+attempt_id+'/private'
    new_reader=dict(reader_profile)
    new_reader['credential_file']=str(root/'custody/context.json')
    new_reader['review_ref']='owner-cyony-renewal-'+attempt_id+'/shared'
    new_home_raw=encoded(new_home)
    new_reader_raw=encoded(new_reader)
    files={relative_root+'/review/home-profile.json':new_home_raw,
        relative_root+'/review/shared-reader.json':new_reader_raw}
    manifest={name:{'sha256':sha(raw),'bytes':len(raw)} for name,raw in sorted(files.items())}
    profile_manifest_sha256=sha(encoded(manifest))
    review_ref='owner-cyony-renewal-'+attempt_id
    metadata={'schema':'onoes-inactive-cloud-renewal-profiles/v1','home':package.home,
        'attemptId':attempt_id,'agentId':'cyony','readerPrincipal':'context-cyony',
        'sharedProject':'onoes-mesh','endpoint':meta['endpoint'],'root':str(root),
        'custodyDirectory':str(root/'custody'),'intentDirectory':str(root/'intents'),
        'homeProfile':str(root/'review/home-profile.json'),
        'homeProfileSha256':sha(new_home_raw),
        'readerProfile':str(root/'review/shared-reader.json'),
        'readerProfileSha256':sha(new_reader_raw),
        'readerPython':meta['readerPython'],'readerEntry':meta['readerEntry'],
        'sdkRoot':meta['sdkRoot'],'readerMcp':'1.26.0','nativeMcpChanged':False,
        'publicManifestSha256':package.manifest_sha256,
        'profileManifestSha256':profile_manifest_sha256,'reviewRef':review_ref}
    return RenewalProfiles(MappingProxyType(files),MappingProxyType(metadata))


def build_renewal_profiles(package,*,attempt_id):
    """Build credential-free profiles, reporting malformed inputs uniformly."""
    try:
        return _build_renewal_profiles(package,attempt_id=attempt_id)
    except (ValueError,TypeError,KeyError,AttributeError):
        raise PackageConflict('Inactive client package, interpreter or destination changed') from None
