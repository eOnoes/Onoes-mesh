"""Owner-rollout live CONNECT child for the catalog198 cutover.

Connect phase: verifies the pinned cutover plan, the fixed freeze and
rehearsal proof, all profile/package/source pins, then runs the existing
native startup/launch/reader/writer APIs inside one held launcher window.
This child NEVER installs or restores files, NEVER rolls back, NEVER edits
wrappers, tasks, profiles or credentials, and NEVER performs HTTP, model or
private-memory reads. Retire is a separate planned phase after connect: it
retires ONLY the exact generation proven by the saved CONNECTED result, via
the pinned native retire_pair helper inside one held launcher window. No
broad process control, no PID kills, no retries.
Connect success leaves the new gateway and both memory services RUNNING.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

C = Path('C:/Users/eMitchell109/Documents/ChatGPT/Nims Chat')
R = Path('D:/App-Data/Onoes-Mesh')
LIVE = R / 'mesh-workroom-ab'
STAGE = C / 'catalog198-live-rollout'
REPO = R / 'worktrees/mesh-worker-status-162-20261202'
FREEZE = C / 'catalog198-runtime-qa/CURRENT-STATE210.json'
PROOF = R / 'QA/mesh-native-memory-catalog201-r1/ROUNDTRIP209-FINAL-REVIEW.json'
MANIFEST = C / 'catalog198-runtime-qa/MANIFEST.json'
FREEZE_SHA = '06f69d5992b7c051b8cd4ddf07276aa7204bcd7cb161fa95355e21a320f7252e'
PROOF_SHA = '4b17668ed0879eb4cca2a80f5ba76001a3f6536b7d70b58531b7e9690b421fa5'
NEWMIND = R / 'Runtime-Code/Mind-shared-handoff-eef6bbc-20261203-r1'
BRIDGE_PATH = REPO / 'integrations/mesh_capture_bridge_candidate.py'
BRIDGE_SHA = '1fe026d7ef2d3779e855f3864d8c95abaf4fdf4210e3269ce6288ba7459459a5'
BOOTSTRAP_PATH = REPO / 'integrations/mesh_bootstrap_pair_candidate.py'
BOOTSTRAP_SHA = '24f1cca94fc7fd5cb385033178cb47c3911fb5a566c3ca23a00b365939aae85a'
RETIRE_PATH = REPO / 'integrations/mesh_retire_pair_candidate.py'
RETIRE_SHA = 'eeab62a96ccc60ba7e86096b3d139b7c670a430116f7cd907fd7f03d6814692f'
PLAN_NAME = 'CUTOVER-PLAN.json'
PLAN_KEYS = {'schema', 'action', 'stateFreezeSha256', 'rehearsalProofSha256', 'previousOwner'}
PREVIOUS_KEYS = {'pid', 'creationTicks', 'receiptSha256'}
RESULT = STAGE / 'CONNECTED-RESULT.json'
FAILED_RESULT = STAGE / 'FAILED-CONNECT-RESULT.json'
RETIRE_RESULT = STAGE / 'RETIRED-RESULT.json'
FAILED_RETIRE_RESULT = STAGE / 'FAILED-RETIRE-RESULT.json'
REQUIRED_ROLES = {'startup', 'reader-runtime', 'reader-service', 'writer-service',
                  'writer-view', 'reader-approval', 'writer-approval'}
GATEWAY_PORT = 4320
OWNED = []
BOOT = []
_SHA_RE = re.compile('[0-9a-f]{64}')


class Refuse(Exception):
    """Pre-validation refusal: no native action, no result write."""


def write_result_exclusive(path, payload_json):
    """Create the result file exclusively; never overwrite, never delete evidence."""
    with open(path, 'x', encoding='utf-8') as handle:
        handle.write(payload_json)
        handle.flush()
        os.fsync(handle.fileno())


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strict_int(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise Refuse()
    return value


def strict_sha(value):
    if not isinstance(value, str) or _SHA_RE.fullmatch(value) is None:
        raise Refuse()
    return value


def canonical(path):
    resolved = Path(path).resolve(strict=True)
    if resolved != Path(path):
        raise Refuse()
    return resolved


def remember(child):
    if isinstance(child, subprocess.Popen) and all(c is not child for c, _ in OWNED):
        OWNED.append((child, roles.creation_ticks(child._handle)))


def remember_error(error):
    remember(getattr(error, 'child', None))
    handles = getattr(error, 'handles', None)
    if isinstance(handles, (list, tuple)):
        for child in handles:
            remember(child)
    pair = getattr(error, 'pair', None)
    if pair is not None:
        remember(getattr(pair, 'mesh', None))


def verify_ref(ref):
    if not isinstance(ref, dict):
        raise Refuse()
    return canonical(ref['path']), strict_sha(ref['sha256'])


def load_module(name, path, expected_sha):
    if digest(path) != expected_sha:
        raise Refuse()
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_plan(plan_path, *, retiring=False):
    if plan_path != STAGE / PLAN_NAME:
        raise Refuse()
    canonical(plan_path)
    if canonical(STAGE) != STAGE:
        raise Refuse()
    if (os.path.lexists(FAILED_RESULT) or os.path.lexists(RETIRE_RESULT)
            or os.path.lexists(FAILED_RETIRE_RESULT)):
        raise Refuse()
    if retiring:
        if canonical(RESULT) != RESULT or not RESULT.is_file():
            raise Refuse()
    elif os.path.lexists(RESULT):
        raise Refuse()
    actual_plan_sha = strict_sha(digest(plan_path))
    plan = json.loads(plan_path.read_bytes())
    if not isinstance(plan, dict) or set(plan) != PLAN_KEYS:
        raise Refuse()
    if plan['schema'] != 'onoes-mesh-catalog-cutover/v1':
        raise Refuse()
    if plan['action'] != 'connect_new_generation':
        raise Refuse()
    if plan['stateFreezeSha256'] != FREEZE_SHA or plan['rehearsalProofSha256'] != PROOF_SHA:
        raise Refuse()
    if digest(FREEZE) != FREEZE_SHA or digest(PROOF) != PROOF_SHA:
        raise Refuse()
    proof = json.loads(PROOF.read_bytes())
    if proof.get('status') != 'PASS_FULL_SYNTHETIC_UPDATE_AND_ROLLBACK':
        raise Refuse()
    if proof.get('allTestActorsRetiredRechecked') is not True:
        raise Refuse()
    if proof.get('liveDeploymentNotYetQualified') is not True:
        raise Refuse()
    freeze = json.loads(FREEZE.read_bytes())
    if freeze.get('status') != 'EXACT_CURRENT_STATE_FROZEN_NO_CUTOVER':
        raise Refuse()
    if freeze.get('cutoverNotRun') is not True:
        raise Refuse()
    previous = plan['previousOwner']
    if not isinstance(previous, dict) or set(previous) != PREVIOUS_KEYS:
        raise Refuse()
    pid = strict_int(previous['pid'])
    ticks = strict_int(previous['creationTicks'])
    receipt_sha = strict_sha(previous['receiptSha256'])
    if pid != freeze.get('ownerPid') or receipt_sha != freeze.get('ownerReceiptSha256'):
        raise Refuse()
    refs = freeze['profiles']['proposed']
    if not isinstance(refs, dict) or len(refs) != 12 or not REQUIRED_ROLES.issubset(refs):
        raise Refuse()
    for ref in refs.values():
        verify_ref(ref)
    for ref in freeze['profiles']['originals'].values():
        verify_ref(ref)
    for ref in list(refs.values()) + list(freeze['profiles']['originals'].values()):
        if digest(ref['path']) != ref['sha256']:
            raise Refuse()
    manifest = json.loads(MANIFEST.read_bytes())
    if Path(manifest['candidateRoot']) != NEWMIND or canonical(NEWMIND) != NEWMIND:
        raise Refuse()
    pins = manifest['sourceHashes']
    if not isinstance(pins, dict) or len(pins) != 60:
        raise Refuse()
    for name, value in pins.items():
        path = Path(name)
        if not path.is_relative_to(NEWMIND / 'onoes_mind'):
            raise Refuse()
        if digest(path) != strict_sha(value):
            raise Refuse()
    canonical(LIVE)
    files = freeze['sourceFiles']
    if not isinstance(files, list) or len(files) != 3:
        raise Refuse()
    required_files = {'server.mjs', 'lib/mind-recall.mjs', 'public/mind-workspace.mjs'}
    seen_paths = set()
    for row in files:
        if not isinstance(row, dict) or set(row) != {'relativePath', 'beforeSha256', 'afterSha256'}:
            raise Refuse()
        rel = row['relativePath']
        if not isinstance(rel, str) or rel in seen_paths:
            raise Refuse()
        seen_paths.add(rel)
        strict_sha(row['beforeSha256'])
        after = strict_sha(row['afterSha256'])
        if digest(LIVE / rel) != after:
            raise Refuse()
    if seen_paths != required_files:
        raise Refuse()
    return actual_plan_sha, freeze, previous


def retire_new_generation(*, actual_plan_sha, refs, handoff, selected, recovery,
                          reader_args, writer_args):
    """Retire ONLY the exact generation proven by the saved CONNECTED result."""
    retirement = load_module('mesh_retire_pair_candidate', RETIRE_PATH, RETIRE_SHA)
    connected_sha = strict_sha(digest(RESULT))
    connected = json.loads(RESULT.read_bytes())
    if not isinstance(connected, dict) or set(connected) != {
            'schema', 'status', 'startupSha256', 'planSha256', 'gateway',
            'ownerReceiptSha256', 'warmProcessChanges', 'automaticRetry'}:
        raise Refuse()
    if connected['schema'] != 'onoes-mesh-catalog-live-child/v1':
        raise Refuse()
    if connected['status'] != 'CONNECTED_NOT_HTTP_QUALIFIED':
        raise Refuse()
    if connected['planSha256'] != actual_plan_sha:
        raise Refuse()
    if connected['startupSha256'] != strict_sha(refs['startup']['sha256']):
        raise Refuse()
    if type(connected['warmProcessChanges']) is not int or connected['warmProcessChanges'] != 0:
        raise Refuse()
    if connected['automaticRetry'] is not False:
        raise Refuse()
    gateway = connected['gateway']
    if not isinstance(gateway, dict) or set(gateway) != {
            'pid', 'creationTicks', 'port', 'reader', 'writer'}:
        raise Refuse()
    if gateway['port'] != GATEWAY_PORT:
        raise Refuse()
    saved = {'pid': strict_int(gateway['pid']),
             'creationTicks': strict_int(gateway['creationTicks']),
             'port': GATEWAY_PORT}
    for name in ('reader', 'writer'):
        peer = gateway[name]
        if not isinstance(peer, dict) or set(peer) != {'pid', 'creationTicks'}:
            raise Refuse()
        saved[name] = {'pid': strict_int(peer['pid']),
                       'creationTicks': strict_int(peer['creationTicks'])}
    if len({saved['pid'], saved['reader']['pid'], saved['writer']['pid']}) != 3:
        raise Refuse()
    receipt_sha = strict_sha(connected['ownerReceiptSha256'])
    if digest(R / 'workroom-ab-preview-process.json') != receipt_sha:
        raise Refuse()
    observations = []
    try:
        with window_cls(
                LIVE, digest(LIVE / 'integrations/restart-workroom-preview.ps1')) as window:
            owner = startup.owner_record(window, handoff, selected, roles)
            if not owner['live'] or owner['mode'] != 'connected':
                raise Refuse()
            rs = reader.service_state(*reader_args)
            ps = writer.service_state(*writer_args)
            if any(s['ready'] is not True or s['processLive'] is not True for s in (rs, ps)):
                raise Refuse()
            record = owner['record']
            current = {'pid': strict_int(record['pid']),
                       'creationTicks': strict_int(record['creationTicks']),
                       'port': GATEWAY_PORT,
                       'reader': {'pid': strict_int(rs['pid']),
                                  'creationTicks': strict_int(rs['creationTicks'])},
                       'writer': {'pid': strict_int(ps['pid']),
                                  'creationTicks': strict_int(ps['creationTicks'])}}
            if current != saved:
                raise Refuse()
            for name, obs in (('reader', rs), ('writer', ps)):
                peer = record['peers'][name]
                if peer['pid'] != obs['pid'] or peer['creationTicks'] != obs['creationTicks']:
                    raise Refuse()
            retirement.retire_pair(window, roles=roles, recovery=recovery,
                                   writer=writer, reader=reader, gateway=current,
                                   writer_args=writer_args, reader_args=reader_args,
                                   node_executable=selected['connected']['nodeExecutable'],
                                   python_executable=sys.executable,
                                   gateway_entry=str(LIVE / 'serve.mjs'),
                                   handles=observations)
        for actor in (current, current['reader'], current['writer']):
            if roles.same_process_alive(actor['pid'], actor['creationTicks']):
                raise Refuse()
        if digest(RESULT) != connected_sha:
            raise Refuse()
        metadata = {'schema': 'onoes-mesh-catalog-live-child/v1',
                    'status': 'RETIRED_NEW_GENERATION',
                    'planSha256': actual_plan_sha,
                    'connectedResultSha256': connected_sha,
                    'gateway': current,
                    'allThreeExactActorsTerminal': True,
                    'automaticRetry': False}
        try:
            write_result_exclusive(RETIRE_RESULT, json.dumps(metadata, indent=2))
        except OSError:
            raise Refuse()
    except BaseException as error:
        failure = {'schema': 'onoes-mesh-catalog-live-child/v1',
                   'status': 'HELD_RETIRE_FAILED',
                   'errorType': type(error).__name__,
                   'planSha256': actual_plan_sha,
                   'automaticRetry': False,
                   'wholeWriterQuiescence': False}
        if connected_sha:
            failure['connectedResultSha256'] = connected_sha
        try:
            write_result_exclusive(FAILED_RETIRE_RESULT, json.dumps(failure, indent=2))
        except BaseException:
            pass  # evidence already on disk is never overwritten or deleted
        print(json.dumps(failure))
        return 1
    finally:
        for obs in observations:
            try:
                obs.close()
            except BaseException:
                pass
    print(json.dumps(metadata))
    return 0


def main():
    global startup, launch, roles, reader, writer, bridge, bootstrap, window_cls
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--plan', required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--action', choices=('connect', 'retire'), default='connect')
    arguments = parser.parse_args()
    plan_path = Path(arguments.plan)
    pin = arguments.sha256
    if _SHA_RE.fullmatch(pin) is None:
        raise Refuse()
    if digest(plan_path) != pin:
        raise Refuse()
    retiring = arguments.action == 'retire'
    actual_plan_sha, freeze, previous = validate_plan(plan_path, retiring=retiring)
    sys.path[:0] = [str(NEWMIND), str(LIVE / 'integrations'),
                    str(LIVE / 'integrations/mind-recovery-candidate')]
    import onoes_mind
    if Path(onoes_mind.__file__).resolve() != NEWMIND / 'onoes_mind/__init__.py':
        raise Refuse()
    import mesh_startup_candidate as startup
    import mesh_launch_candidate as launch
    import recall_process_candidate as roles
    import reader_service_process_candidate as reader
    import project_service_process_candidate as writer
    from mesh_launcher_window import MeshLauncherWindow
    bridge = load_module('mesh_capture_bridge_candidate', BRIDGE_PATH, BRIDGE_SHA)
    bootstrap = load_module('mesh_bootstrap_pair_candidate', BOOTSTRAP_PATH, BOOTSTRAP_SHA)
    window_cls = MeshLauncherWindow
    refs = freeze['profiles']['proposed']
    startup_sha = strict_sha(refs['startup']['sha256'])
    approved, handoff, memory, recovery = startup.checked_startup(refs['startup']['path'], startup_sha)
    if not isinstance(approved, dict) or not isinstance(handoff, dict):
        raise Refuse()
    if memory is None or recovery is None:
        raise Refuse()
    selected = startup.profiles(handoff)
    reader_args = (refs['reader-service']['path'], refs['reader-service']['sha256'],
                   refs['reader-approval']['path'])
    writer_args = (refs['writer-service']['path'], refs['writer-service']['sha256'],
                   refs['writer-approval']['path'])
    service, view, writer_binding = writer.checked_profile(*writer_args)
    writer.terminal_proof(view, writer_binding, service['operatorProfileSha256'])
    reader.checked_profile(*reader_args)
    if retiring:
        return retire_new_generation(actual_plan_sha=actual_plan_sha, refs=refs,
                                     handoff=handoff, selected=selected,
                                     recovery=recovery, reader_args=reader_args,
                                     writer_args=writer_args)
    try:
        with window_cls(LIVE, digest(LIVE / 'integrations/restart-workroom-preview.ps1')) as window:
            state, held = bridge.capture_once(
                window, startup=startup, launch=launch, roles=roles,
                approval_path=refs['startup']['path'], approval_sha=startup_sha,
                previous_receipt_path=R / 'workroom-ab-preview-process.json',
                previous_receipt_sha256=previous['receiptSha256'],
                previous_pid=previous['pid'], previous_creation_ticks=previous['creationTicks'])
            for child in held:
                remember(child)
            bootstrap.bootstrap_pair(window, roles=roles, reader=reader, writer=writer,
                                     reader_args=reader_args, writer_args=writer_args,
                                     handles=BOOT)
            for child, _ in BOOT:
                remember(child)
            state, held = startup.ensure_capture_first(
                window, approval_path=refs['startup']['path'], approval_sha=startup_sha)
            for child in held:
                if isinstance(child, BaseException):
                    remember_error(child)
                else:
                    remember(child)
            if any(isinstance(child, BaseException) for child in held):
                raise Refuse()
            if state['state'] != 'connected':
                raise Refuse()
            owner = startup.owner_record(window, handoff, selected, roles)
            if owner['mode'] != 'connected' or not owner['live']:
                raise Refuse()
            rs = reader.service_state(*reader_args)
            ps = writer.service_state(*writer_args)
            if rs['ready'] is not True or ps['ready'] is not True:
                raise Refuse()
            if rs['processLive'] is not True or ps['processLive'] is not True:
                raise Refuse()
            record = owner['record']
            for name, obs in (('reader', rs), ('writer', ps)):
                peer = record['peers'][name]
                if peer['pid'] != obs['pid'] or peer['creationTicks'] != obs['creationTicks']:
                    raise Refuse()
            warm, warm_held = startup.ensure_capture_first(
                window, approval_path=refs['startup']['path'], approval_sha=startup_sha)
            for child in warm_held:
                if isinstance(child, BaseException):
                    remember_error(child)
                else:
                    remember(child)
            if warm['state'] != 'observed_running' or warm['processChanges'] != 0 or warm_held:
                raise Refuse()
        metadata = {'schema': 'onoes-mesh-catalog-live-child/v1',
                    'status': 'CONNECTED_NOT_HTTP_QUALIFIED',
                    'startupSha256': startup_sha, 'planSha256': actual_plan_sha,
                    'gateway': {'pid': record['pid'], 'creationTicks': record['creationTicks'],
                                'port': GATEWAY_PORT,
                                'reader': {'pid': rs['pid'], 'creationTicks': rs['creationTicks']},
                                'writer': {'pid': ps['pid'], 'creationTicks': ps['creationTicks']}},
                    'ownerReceiptSha256': digest(R / 'workroom-ab-preview-process.json'),
                    'warmProcessChanges': 0, 'automaticRetry': False}
        metadata_json = json.dumps(metadata, indent=2)
        write_result_exclusive(RESULT, metadata_json)
    except BaseException as error:
        remember_error(error)
        for child, _ in BOOT:
            remember(child)
        cleanup_errors = []
        for child, stamp in reversed(OWNED):
            try:
                ticks = roles.creation_ticks(child._handle)
                if ticks != stamp:
                    raise AssertionError('owned child identity drifted')
                if child.poll() is None:
                    child.terminate()
                child.wait(timeout=30)
                if child.poll() is None:
                    raise AssertionError('owned child not terminal')
            except BaseException as cleanup:
                cleanup_errors.append(type(cleanup).__name__)
        terminal = not cleanup_errors
        failure = {'schema': 'onoes-mesh-catalog-live-child/v1', 'status': 'HELD_CONNECT_FAILED',
                   'errorType': type(error).__name__,
                   'knownChildPids': [child.pid for child, _ in OWNED],
                   'knownChildCreationTicks': [stamp for _, stamp in OWNED],
                   'knownChildCount': len(OWNED), 'knownChildrenTerminal': terminal,
                   'cleanupErrors': cleanup_errors,
                   'unknownNativeLaunch': any(hasattr(error, name)
                                              for name in ('child', 'handles', 'pair'))}
        try:
            write_result_exclusive(FAILED_RESULT, json.dumps(failure, indent=2))
        except BaseException as write_error:
            cleanup_errors.append(type(write_error).__name__)
            failure['cleanupErrors'] = cleanup_errors
        print(json.dumps(failure))
        raise SystemExit(1)
    print(json.dumps(metadata))
    return 0


if __name__ == '__main__':
    sys.exit(main())
