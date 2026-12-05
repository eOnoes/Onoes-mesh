import pathlib
import re

_SHA_RE = re.compile(r'^[0-9a-f]{64}$')
_RUN_RE = re.compile(r'^[0-9a-f]{32}$')


def _hold():
    return ValueError("Exact memory transition held; preserve the same attempt.")


def _is_abs_canonical(s):
    if not isinstance(s, str) or '..' in s:
        return False
    p = pathlib.Path(s)
    return p.is_absolute() and p.resolve() == p


def _validate_plan(plan, plan_sha256):
    if not isinstance(plan, dict):
        raise _hold()
    if set(plan.keys()) != {'schema', 'operation', 'intentPath', 'targets'}:
        raise _hold()
    if plan['schema'] != 'onoes-exact-memory-phase/v1':
        raise _hold()
    if plan['operation'] not in ('observe', 'stop'):
        raise _hold()
    if not isinstance(plan_sha256, str) or not _SHA_RE.fullmatch(plan_sha256):
        raise _hold()
    targets = plan['targets']
    if not isinstance(targets, list) or len(targets) != 2:
        raise _hold()
    kinds = set()
    idents = set()
    for t in targets:
        if not isinstance(t, dict):
            raise _hold()
        if set(t.keys()) != {'kind', 'profilePath', 'profileSha256', 'approvalPath', 'approvalSha256', 'expected'}:
            raise _hold()
        k = t['kind']
        if k not in ('writer', 'reader'):
            raise _hold()
        kinds.add(k)
        for f in ('profilePath', 'approvalPath'):
            if not _is_abs_canonical(t[f]):
                raise _hold()
        for f in ('profileSha256', 'approvalSha256'):
            if not isinstance(t[f], str) or not _SHA_RE.fullmatch(t[f]):
                raise _hold()
        exp = t['expected']
        if not isinstance(exp, dict):
            raise _hold()
        if set(exp.keys()) != {'pid', 'creationTicks', 'runId'}:
            raise _hold()
        pid = exp['pid']
        ct = exp['creationTicks']
        if type(pid) is not int or pid <= 0:
            raise _hold()
        if type(ct) is not int or ct <= 0:
            raise _hold()
        rid = exp['runId']
        if not isinstance(rid, str) or not _RUN_RE.fullmatch(rid):
            raise _hold()
        ident = (pid, ct)
        if ident in idents:
            raise _hold()
        idents.add(ident)
    if kinds != {'writer', 'reader'}:
        raise _hold()
    pp = {t['profilePath'] for t in targets}
    ap = {t['approvalPath'] for t in targets}
    if pp & ap:
        raise _hold()
    if len(pp) != 2 or len(ap) != 2:
        raise _hold()
    if plan['operation'] == 'observe' and plan['intentPath'] is not None:
        raise _hold()
    if plan['operation'] == 'stop':
        ip = plan['intentPath']
        if not isinstance(ip, str) or not _is_abs_canonical(ip):
            raise _hold()


def _validate_services(services):
    if not isinstance(services, dict):
        raise _hold()
    if set(services.keys()) != {'reader', 'writer'}:
        raise _hold()


def _order_targets(targets):
    w = next(t for t in targets if t['kind'] == 'writer')
    r = next(t for t in targets if t['kind'] == 'reader')
    return [w, r]


def _redacted(t, state_dict):
    return {
        'kind': t['kind'],
        'profileSha256': t['profileSha256'],
        'pid': state_dict['pid'],
        'creationTicks': state_dict['creationTicks'],
        'runId': state_dict['runId'],
        'state': state_dict['state'],
        'ready': state_dict['ready'],
        'processLive': state_dict['processLive'],
    }


def _check_identity(t, state_dict):
    exp = t['expected']
    if state_dict['pid'] != exp['pid']:
        raise _hold()
    if state_dict['creationTicks'] != exp['creationTicks']:
        raise _hold()
    if state_dict['runId'] != exp['runId']:
        raise _hold()


def _check_running(t, state_dict):
    _check_identity(t, state_dict)
    if state_dict['state'] != 'running':
        raise _hold()
    if state_dict['ready'] is not True:
        raise _hold()
    if state_dict['processLive'] is not True:
        raise _hold()


def _protected_paths(t, service_profile, base_role):
    paths = set()
    for f in ('credentialPath', 'outcomePath', 'terminalPath', 'attemptPath',
              'readyPath', 'stopPath', 'keyEnrollmentPath', 'authorityBindingPath', 'historyPath'):
        for role in (service_profile, base_role):
            v = role.get(f)
            if v is not None:
                paths.add(str(pathlib.Path(v).resolve()))
    paths.add(t['profilePath'])
    paths.add(t['approvalPath'])
    return paths


def _control_memory(plan, services, *, plan_sha256, hash_file, write_once, monotonic, sleep):
    _validate_plan(plan, plan_sha256)
    _validate_services(services)
    targets = _order_targets(plan['targets'])
    svc_map = {'writer': services['writer'], 'reader': services['reader']}
    observed = []
    for t in targets:
        svc = svc_map[t['kind']]
        pp = pathlib.Path(t['profilePath'])
        ap = pathlib.Path(t['approvalPath'])
        if hash_file(pp) != t['profileSha256']:
            raise _hold()
        if hash_file(ap) != t['approvalSha256']:
            raise _hold()
        profile, base_role, _binding = svc.checked_profile(t['profilePath'], t['profileSha256'], t['approvalPath'])
        state = svc.service_state(t['profilePath'], t['profileSha256'], t['approvalPath'])
        _check_running(t, state)
        observed.append((t, svc, profile, base_role, state))
    if plan['operation'] == 'observe':
        redacted = [_redacted(t, s) for t, _, _, _, s in observed]
        return {'schema': 'onoes-exact-memory-phase-result/v1', 'status': 'observed', 'automaticRetry': False, 'targets': redacted}
    stop_paths = []
    all_protected = set()
    for t, _, profile, base_role, _ in observed:
        rid = t['expected']['runId']
        sp = svc_map[t['kind']].stop_target(profile, rid)
        sp_str = str(sp)
        if not _is_abs_canonical(sp_str):
            raise _hold()
        if sp.parent != pathlib.Path(profile['stopPath']).parent:
            raise _hold()
        if sp.exists() or sp.is_symlink():
            raise _hold()
        stop_paths.append(sp_str)
        all_protected |= _protected_paths(t, profile, base_role)
    if stop_paths[0] == stop_paths[1]:
        raise _hold()
    intent_path = pathlib.Path(plan['intentPath'])
    if intent_path.exists() or intent_path.is_symlink():
        raise _hold()
    if not intent_path.parent.is_dir():
        raise _hold()
    intent_str = str(intent_path)
    if intent_str in stop_paths:
        raise _hold()
    if intent_str in all_protected:
        raise _hold()
    for sp in stop_paths:
        if sp in all_protected:
            raise _hold()
    redacted_obs = [_redacted(t, s) for t, _, _, _, s in observed]
    write_once(intent_path, {'schema': 'onoes-exact-memory-phase-intent/v1', 'planSha256': plan_sha256, 'operation': 'stop', 'targets': redacted_obs})
    marker_paths = []
    for i, (t, svc, profile, base_role, _) in enumerate(observed):
        pp = pathlib.Path(t['profilePath'])
        ap = pathlib.Path(t['approvalPath'])
        if hash_file(pp) != t['profileSha256']:
            raise _hold()
        if hash_file(ap) != t['approvalSha256']:
            raise _hold()
        state = svc.service_state(t['profilePath'], t['profileSha256'], t['approvalPath'])
        _check_running(t, state)
        rid = t['expected']['runId']
        mp = pathlib.Path(stop_paths[i])
        marker_paths.append(mp)
        write_once(mp, {'profileSha256': t['profileSha256'], 'runId': rid, 'pid': t['expected']['pid'], 'creationTicks': t['expected']['creationTicks'], 'stop': True})
    deadline = monotonic() + 90.0
    while True:
        all_stopped = True
        for i, (t, svc, profile, base_role, _) in enumerate(observed):
            pp = pathlib.Path(t['profilePath'])
            ap = pathlib.Path(t['approvalPath'])
            if hash_file(pp) != t['profileSha256']:
                raise _hold()
            if hash_file(ap) != t['approvalSha256']:
                raise _hold()
            state = svc.service_state(t['profilePath'], t['profileSha256'], t['approvalPath'])
            _check_identity(t, state)
            if not (state['state'] == 'stopped' and state['processLive'] is False and state['ready'] is False):
                all_stopped = False
        if all_stopped:
            break
        if monotonic() >= deadline:
            raise _hold()
        sleep(0.2)
    redacted_final = []
    for t, svc, profile, base_role, _ in observed:
        _rehash = hash_file(pathlib.Path(t['profilePath']))
        if _rehash != t['profileSha256']:
            raise _hold()
        _rehash = hash_file(pathlib.Path(t['approvalPath']))
        if _rehash != t['approvalSha256']:
            raise _hold()
        state = svc.service_state(t['profilePath'], t['profileSha256'], t['approvalPath'])
        _check_identity(t, state)
        if state.get('state') != 'stopped' or state.get('processLive') is not False or state.get('ready') is not False:
            raise _hold()
        redacted_final.append(_redacted(t, state))
    return {'schema': 'onoes-exact-memory-phase-result/v1', 'status': 'stopped', 'automaticRetry': False, 'targets': redacted_final}

def control_memory(plan, services, *, plan_sha256, hash_file, write_once, monotonic, sleep):
    try:
        return _control_memory(plan, services, plan_sha256=plan_sha256, hash_file=hash_file, write_once=write_once, monotonic=monotonic, sleep=sleep)
    except Exception:
        raise ValueError("Exact memory transition held; preserve the same attempt.") from None