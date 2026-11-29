# QFN080 real client qualification, synthetic Linux fixture only.
"""Execute the actual cloud_client_entry._run_checked('qualify-held', ...) code
against the real package plus the synthetic TLS fixture.

This is synthetic qualification evidence only: it is not live activation and it
is not proof of the old R9 cause. Linux only.
"""
import importlib.metadata
import json
import os
import ssl
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from test_native_client_package import (
    build_package,
    context_store,
    public_files,
    shared,
    tls_home,
)

from cloud_client_package import load_bundle, materialize, write_bundle
from cloud_client_package import PackageConflict, encoded, sha

from onoes_mind.agent_home_http import home_binding_sha256

# The child script must not interpolate parent pytest objects: it receives the
# request as JSON on stdin and performs the real switch/qualification itself.
# No mocks: the real portable_owner_switch, cloud_client_package, SDK, provider,
# subprocess and MCP_CHECK paths all execute.
CHILD = r'''
import hashlib
import json
import sys
from pathlib import Path

request = json.loads(sys.stdin.read())
home = request['home']
meta = request['meta']


# The parent already exported HERMES_HOME=str(home) before this import, so the
# real Hermes home override comes from the environment, never from an in-process
# patch.

# Verify every package file BEFORE importing any SDK/switch module: the pins
# are relative to the Hermes HOME, not the SDK root, and no package module is
# importable yet under -I.
for name, expected in request['filePins'].items():
    candidate = Path(home) / name
    assert candidate.is_file(), name
    assert hashlib.sha256(candidate.read_bytes()).hexdigest() == expected, name

sys.path[:0] = [meta['sdkRoot'], '/integration', '/opt/hermes']

from cloud_client_package import load_bundle
from cloud_client_package import sha
import cloud_client_entry as entry

package = load_bundle(request['packagePath'], request['bundleSha256'])
# The ORIGINAL public package identity is never counterfeited: the selected
# profile metadata (renewal or first-time) is verified explicitly instead.
assert package.descriptor() == request['package']

if request['renewalAttempt'] is not None:
    # Rebuild the fresh renewal profiles from the verified integration source
    # and prove every fresh profile file on disk byte-equals the rebuild.
    from cloud_renewal_profiles import build_renewal_profiles

    rebuilt = build_renewal_profiles(package, attempt_id=request['renewalAttempt'])
    assert rebuilt.descriptor() == meta
    for name, raw in rebuilt.files.items():
        assert (Path(home) / name).read_bytes() == raw, name

# Match real select/qualify phases: bind the installed plugin before switch validation.
evidence = Path(request['evidence'])
entry.installed({'home': home, 'evidence': str(evidence)}, package)
from portable_owner_switch import install_switch, prepare_switch, rollback_switch

switch_plan = prepare_switch(
    home=home,
    home_profile=meta['homeProfile'],
    home_sha256=meta['homeProfileSha256'],
    reader_profile=meta['readerProfile'],
    reader_sha256=meta['readerProfileSha256'],
    reader_python=meta['readerPython'],
    agent_id='cyony',
    project_id=request['project'],
    principal_id=request['principal'],
    expected_config_sha256=request['configSha256'],
)

installed_config = Path(home) / 'config.yaml'

switch_receipt = None
try:
    switch_receipt = install_switch(
        switch_plan,
        backup_directory=Path(home) / 'owner-backup',
        assert_quiescent=lambda: True,
    )

    plan = {
        'home': home,
        'evidence': str(evidence),
        'selectedConfigurationSha256': sha(installed_config.read_bytes()),
        'gateway': {'sha256': '1' * 64},
        'handoffQuery': 'clientpackagehandoff',
        'handoffRecordId': request['recordId'],
        'minimumHandoffRevision': 7,
    }

    held_calls = []

    def held():
        held_calls.append(1)
        return True

    if request['renewalAttempt'] is not None:
        # Qualify the NEW renewal profiles through the extracted production
        # helper: real provider recall plus the dedicated stdio MCP reader.
        result = entry.qualify_selected_profiles(plan, meta, held)
    else:
        result = entry._run_checked(
            'qualify-held', '2' * 64, (plan, None, held, None, package, None)
        )

    assert result == {
        'verified': True,
        'privateProviderReadback': True,
        'sharedMcpReadback': True,
        'modelCalls': 0,
    }

    qualification = json.loads((evidence / 'HELD-QUALIFICATION.json').read_bytes())
    assert qualification['schema'] == 'onoes-cloud-held-qualification/v1'
    assert qualification['clientReadback'] is True
    assert qualification['sharedMcpReadback'] is True
    assert qualification['modelCalls'] == 0
    assert len(held_calls) >= 2

    print(json.dumps({
        'verified': True,
        'heldCalls': len(held_calls),
        'readOnlyQualification': True,
    }))
finally:
    if switch_receipt is not None:
        assert rollback_switch(
            switch_plan, switch_receipt, assert_quiescent=lambda: True
        )['restored']
'''


@pytest.fixture
def mesh_shared(tls_home, context_store, tmp_path):
    """The real shared endpoint/credential purpose, bound to synthetic Onoes-Mesh.

    The legacy shared fixture intentionally uses fixture-one. Keep that baseline
    and the production exact-project guard unchanged; this separate fixture
    exercises the actual Mesh binding with disposable credentials only.
    """
    from onoes_mind.agent_context import AgentContextBinding, ProjectContextReader
    from onoes_mind.agent_home_http import AgentHomeServer
    from onoes_mind.context_enrollment import enroll_context_reader
    from onoes_mind.project_context_http import (
        ProjectReadEndpoint, RemoteProjectContextClient, context_binding_sha256,
    )
    from onoes_mind.project_tool_grant import ReviewedProjectToolGrant

    writer, store, _, remember = context_store
    _, host, _, home_client = tls_home
    binding = AgentContextBinding(store, 'context-cyony', 'onoes-mesh')
    tokens = {}

    def save(token):
        tokens['cyony'] = token
        return True

    enroll_context_reader(writer, binding, operator_token='synthetic-operator', save_new_token=save)
    reader = ProjectContextReader(store.database_path, binding=binding)
    prior = host.project_readers
    try:
        grant = ReviewedProjectToolGrant(tmp_path/'mesh-tool-grant.json', binding, 'fixture:mesh-renewal')
        grant.path.write_bytes(grant.document())
        endpoint = ProjectReadEndpoint(reader, grant)
        configured = AgentHomeServer(tuple(host.homes.values()), project_readers=(endpoint,))
        host.project_readers = configured.project_readers

        def client():
            home = home_client()
            return RemoteProjectContextClient(home.base_url, principal_id=binding.principal_id,
                project_id=binding.project_id, scope_id=store.scope_id,
                binding_sha256=context_binding_sha256(binding),
                credential_provider=lambda:tokens['cyony'], ssl_context=home._tls_context, timeout=2)

        def shared_fact(event, claim):
            return remember(event, claim, project='onoes-mesh')

        yield {'writer':writer, 'host':host, 'tokens':tokens, 'client':client,
            'remember':shared_fact, 'readers':{'cyony':reader}, 'grants':{'cyony':grant}}
    finally:
        host.project_readers = prior
        reader.close()


def _qualify_native_client(tls_home, shared, tmp_path, *, renewal=False):
    assert importlib.metadata.version('mcp') == '2.3.0'
    _, server, _, home_client = tls_home
    reader = shared['client']()
    home = tmp_path / 'qualification-home'
    home.mkdir(mode=0o700)
    assert reader.base_url == home_client().base_url

    sdk = public_files(Path('/staged-sdk'))
    sdk = {
        name: raw
        for name, raw in sdk.items()
        if name.startswith('onoes_mind/') or name == 'scripts/remote_project_stdio.py'
    }
    package = build_package(
        home=str(home),
        base_url=reader.base_url,
        home_binding_sha256=home_binding_sha256(server.homes['cyony'].binding),
        context_binding_sha256=reader.binding_sha256,
        principal_id=reader.principal_id,
        project_id=reader.project_id,
        python_resolved=str(Path(sys.executable).resolve()),
        python_sha256=sha(Path(sys.executable).resolve().read_bytes()),
        native_purelib=sysconfig.get_path('purelib'),
        sdk_files=sdk,
        plugin_files=public_files(Path(__file__).parent / 'onoes_mind_provider'),
        mcp_files=public_files(Path('/reader-deps')),
        settings_files=public_files(Path('/reader-extra')),
    )
    original = b'''# Existing profile, untouched by client materialization.
model: {default: existing-cloud-model}
memory: {memory_enabled: true, user_profile_enabled: true}
mcp_servers:
  blender: {command: existing-blender-server, env: {KEEP: '${DO_NOT_EXPAND}'}}
'''
    (home / 'config.yaml').write_bytes(original)
    bundle = tmp_path / 'qualification-client.zip'
    stamp = write_bundle(package, bundle)
    package = load_bundle(bundle, stamp['sha256'])
    receipt = materialize(package)
    assert (home / 'config.yaml').read_bytes() == original
    assert receipt['readerVersion'] == '1.26.0'
    assert receipt['credentialsCreated'] is False

    private = home / 'onoes-mind' / 'cyony' / 'custody'

    def put(path, raw):
        path.write_bytes(raw)
        path.chmod(0o600)

    # Synthetic tokens/key only: production materialization deliberately supplies none.
    home_binding = home_binding_sha256(server.homes['cyony'].binding)
    if renewal:
        # Retained OLD custody: same correct binding/schema, poisoned token
        # strings. These must never be selected by the new renewal profiles.
        put(private / 'home.json', encoded({
            'schema': 'onoes-mind/posix-home-credential/v1',
            'agent_id': 'cyony',
            'binding_sha256': home_binding,
            'token': 'retired-synthetic-home-token',
        }))
        put(private / 'context.json', encoded({
            'schema': 'onoes-mind/posix-context-credential/v1',
            'principal_id': reader.principal_id,
            'binding_sha256': reader.binding_sha256,
            'token': 'retired-synthetic-reader-token',
        }))
        retained_intent_key = os.urandom(32)
        put(private / 'intent.key', retained_intent_key)
        retained_journal = home / 'onoes-mind' / 'cyony' / 'intents' / 'retained-journal.txt'
        retained_journal.write_bytes(b'Retained old custody intent journal; never rewritten.')
        retained = {}
        for name in ('home.json', 'context.json', 'intent.key'):
            old = private / name
            retained[str(old)] = (old.read_bytes(), os.stat(old).st_mode)
        retained[str(retained_journal)] = (
            retained_journal.read_bytes(),
            os.stat(retained_journal).st_mode,
        )
        assert len(retained) == 4

        from cloud_renewal_install import materialize_renewal_profiles
        from cloud_renewal_profiles import build_renewal_profiles

        attempt_id = 'synthetic-renewal-qualification'
        layout = build_renewal_profiles(package, attempt_id=attempt_id)

        from cloud_custody_delivery import (
            provision_renewal, verify_public_files, RenewalDeliveryHeld,
        )

        install_receipt = materialize_renewal_profiles(
            package,
            layout,
            assert_public=lambda: verify_public_files(package),
            assert_quiescent=lambda: True,
        )
        assert install_receipt['newCustodyEmpty'] is True
        assert install_receipt['oldCustodyTouched'] is False

        # Exercise the real fresh-only delivery primitive before actual native
        # provider + dedicated stdio MCP qualification. Tokens are fixture-only.
        active_private = Path(layout.metadata['custodyDirectory'])
        fresh_args = dict(
            home_token=home_client().credential_provider(),
            reader_token=shared['tokens']['cyony'],
            intent_key=os.urandom(32),
        )
        delivery = provision_renewal(package, layout, install_receipt, **fresh_args)
        assert set(delivery) == {
            'schema', 'agentId', 'readerPrincipal', 'attemptId',
            'publicManifestSha256', 'profileManifestSha256', 'files',
            'sdkReadbackVerified', 'configChanged', 'modelCalls',
            'credentialsPrinted', 'oldCustodyTouched',
        }
        assert delivery['schema'] == 'onoes-cloud-renewal-custody-delivery/v1'
        assert delivery['agentId'] == 'cyony'
        assert delivery['readerPrincipal'] == 'context-cyony'
        assert delivery['attemptId'] == attempt_id
        assert delivery['publicManifestSha256'] == layout.metadata['publicManifestSha256']
        assert delivery['profileManifestSha256'] == layout.metadata['profileManifestSha256']
        assert delivery['sdkReadbackVerified'] is True
        assert delivery['modelCalls'] == 0
        for flag in ('configChanged', 'credentialsPrinted', 'oldCustodyTouched'):
            assert delivery[flag] is False
        fresh_before = {
            p.name: (p.read_bytes(), os.stat(p).st_mode)
            for p in active_private.iterdir()
        }
        assert set(fresh_before) == {'home.json', 'context.json', 'intent.key'}
        assert all(mode & 0o777 == 0o600 for _, mode in fresh_before.values())
        assert delivery['files'] == {name: sha(raw) for name, (raw, _) in fresh_before.items()}
        serialized = json.dumps(delivery)
        for key in ('home_token', 'reader_token'):
            assert fresh_args[key] not in serialized
        assert fresh_args['intent_key'].hex() not in serialized
        with pytest.raises(RenewalDeliveryHeld):
            provision_renewal(package, layout, install_receipt, **fresh_args)
        assert {
            p.name: (p.read_bytes(), os.stat(p).st_mode)
            for p in active_private.iterdir()
        } == fresh_before
    else:
        put(private / 'home.json', encoded({
            'schema': 'onoes-mind/posix-home-credential/v1',
            'agent_id': 'cyony',
            'binding_sha256': home_binding,
            'token': home_client().credential_provider(),
        }))
        put(private / 'context.json', encoded({
            'schema': 'onoes-mind/posix-context-credential/v1',
            'principal_id': reader.principal_id,
            'binding_sha256': reader.binding_sha256,
            'token': shared['tokens']['cyony'],
        }))
        put(private / 'intent.key', os.urandom(32))
    (home / 'owner-backup').mkdir(mode=0o700)
    memories = home / 'memories'
    memories.mkdir(mode=0o700)
    for name in ('MEMORY.md', 'USER.md'):
        put(memories / name, b'Existing native curated original.')

    doc = {
        'author': 'nims',
        'revision': 7,
        'marker': 'clientpackagehandoff',
        'next_action': 'Read the current measured specification',
    }
    shared['remember']('qualification-shared-seed', json.dumps(doc))

    records = shared['client']().read({'query': 'clientpackagehandoff'})['records']
    record, = records
    record_id = record['record_id']

    # Evidence lives outside the package home and never inside the bundle tree.
    evidence = tmp_path / 'qualification-evidence'
    evidence.mkdir(mode=0o700)
    (evidence / 'MATERIALIZED.json').write_bytes(json.dumps(receipt, sort_keys=True).encode())
    (evidence / 'MATERIALIZED.json').chmod(0o600)

    meta = layout.descriptor() if renewal else package.descriptor()
    request = {
        'home': str(home),
        'package': package.descriptor(),
        'packagePath': str(bundle),
        'bundleSha256': stamp['sha256'],
        'project': reader.project_id,
        'principal': reader.principal_id,
        'configSha256': sha(original),
        'recordId': record_id,
        'evidence': str(evidence),
        'meta': meta,
        'renewalAttempt': attempt_id if renewal else None,
        'filePins': {name: sha(raw) for name, raw in package.files.items()},
    }

    env = dict(os.environ)
    # Trust the existing synthetic fixture CA only in this test child. Production
    # profiles and the reader bootstrap have no certificate override.
    trusted = home_client()._tls_context.get_ca_certs(binary_form=True)
    assert len(trusted) == 1
    ca = tmp_path / 'fixture-ca.pem'
    put(ca, ssl.DER_cert_to_PEM_cert(trusted[0]).encode())
    env['SSL_CERT_FILE'] = str(ca)
    # Native MCP starts children with a reduced environment, so the fake CA
    # belongs in a separate test-only startup file for this disposable reader.
    # Leave the actual packaged dependency bootstrap and its receipt unchanged.
    site = (
        Path(meta['readerPython']).parents[1]
        / 'lib'
        / f'python{sys.version_info.major}.{sys.version_info.minor}'
        / 'site-packages'
    )
    put(
        site / 'synthetic-fixture-ca.pth',
        ('import os; os.environ["SSL_CERT_FILE"]=' + repr(str(ca)) + '\n').encode(),
    )

    env['HERMES_HOME'] = str(home)
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', CHILD],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        env=env,
        timeout=70,
    )
    assert result.returncode == 0, result.stderr[-4000:]
    response = json.loads(result.stdout)
    assert sorted(response) == ['heldCalls', 'readOnlyQualification', 'verified']
    assert response['verified'] is True
    assert response['readOnlyQualification'] is True
    assert response['heldCalls'] >= 2

    qualification = json.loads((evidence / 'HELD-QUALIFICATION.json').read_bytes())
    assert qualification['schema'] == 'onoes-cloud-held-qualification/v1'
    assert qualification['clientReadback'] is True
    assert qualification['sharedMcpReadback'] is True
    assert qualification['modelCalls'] == 0

    import hermes_yaml as yaml

    restored_config = yaml.safe_load((home / 'config.yaml').read_text())
    assert restored_config == yaml.safe_load(original.decode())
    for name in ('MEMORY.md', 'USER.md'):
        assert (memories / name).read_bytes() == b'Existing native curated original.'

    snapshot = (home / 'config.yaml').read_bytes()
    with pytest.raises(PackageConflict):
        materialize(package)
    assert (home / 'config.yaml').read_bytes() == snapshot

    if renewal:
        # Every retained OLD custody/intent byte AND mode is untouched, so the
        # poisoned old paths were never overwritten nor selected by the new
        # profiles (real auth would have failed on those retired tokens).
        for path, (raw, mode) in retained.items():
            observed = os.stat(path)
            assert observed.st_mode == mode
            assert Path(path).read_bytes() == raw
        # The fresh renewal profile files still equal the built layout bytes.
        for name, raw in layout.files.items():
            assert (home / name).read_bytes() == raw
        # The new active synthetic custody remains retained too: no cleanup
        # beyond the pytest-owned temporary lifecycle.
        for name in ('home.json', 'context.json', 'intent.key'):
            fresh = active_private / name
            assert fresh.is_file()
            assert os.stat(fresh).st_mode & 0o777 == 0o600


@pytest.mark.skipif(sys.platform != 'linux', reason='native client package is Linux-only')
def test_qualify_held_real_entry_synthetic_tls(tls_home, shared, tmp_path):
    _qualify_native_client(tls_home, shared, tmp_path)


@pytest.mark.skipif(sys.platform != 'linux', reason='native client package is Linux-only')
def test_qualify_held_renewal_paths_preserves_retained_custody(tls_home, mesh_shared, tmp_path):
    _qualify_native_client(tls_home, mesh_shared, tmp_path, renewal=True)
