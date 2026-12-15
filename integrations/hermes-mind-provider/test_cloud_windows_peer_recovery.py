"""Exercise the real selection gate and receipt checks without launching services."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import cloud_native_mind_controls as controls

# The binding tests confirm the public launcher name was never imported.
spec = importlib.util.spec_from_file_location('isolated_cutover', Path(__file__).with_name('cloud_windows_cutover.py'))
cutover = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cutover)


@pytest.fixture
def pair(tmp_path, monkeypatch):
    peers = {'reader': dict(pid=11, creationTicks=21), 'writer': dict(pid=12, creationTicks=22)}
    result = tmp_path / 'old-retire-RESULT.json'
    result.write_text(json.dumps(dict(verified=True, ownerSha256='a'*64,
        originalOwnerArchived=True, memoryPeersRetired=peers, newSelectionStarted=False), sort_keys=True))
    prior = dict(live=False, archived=True, mode='connected', receiptSha256='a'*64,
                 record={'peers': {k:dict(v) for k,v in peers.items()}})
    current = dict(live=True, mode='connected', receiptSha256='b'*64, record=dict(pid=13,creationTicks=23))
    gateway = Mock(return_value=({'startupMode':'connected'}, []))
    startup = SimpleNamespace(ensure_capture_first=gateway,
        owner_record=lambda *args: current if gateway.called else prior)
    roles = ('writer', 'reader')
    monkeypatch.setattr(cutover, 'selection', lambda *args: ({},{},{},None,tmp_path))
    monkeypatch.setattr(cutover, 'role_inputs', lambda *args: {role:(role,) for role in roles})
    paths = {role:tuple(tmp_path/(role+'-'+name) for name in ('attempt','ready','stop')) for role in roles}
    states = {role:dict(peer, processLive=False, ready=False, state='stopped', runId='f'*32)
              for role,peer in peers.items()}
    for attempt,ready,_ in paths.values():
        attempt.touch()
        ready.touch()

    def state(role):
        service = SimpleNamespace(service_state=lambda: states[role])
        return controls.MindRoles._state(None, service, (), {}, paths[role])

    start = Mock()
    def run(label='restored'):
        return cutover.start_selection(window=None,startup=startup,roles=None,writer=None,reader=None,
            control=SimpleNamespace(state=state,start=start),retained=[],startup_path=None,startup_sha='c'*64,
            evidence=tmp_path,label=label)

    def held(label='restored'):
        with pytest.raises((cutover.CutoverHeld, controls.MindRolesHeld)):
            run(label)
        assert not (tmp_path/(label+'-start-ATTEMPT.json')).exists()
        start.assert_not_called()
        gateway.assert_not_called()

    return SimpleNamespace(run=run,held=held,paths=paths,states=states,result=result,
                           prior=prior,start=start,gateway=gateway)


@pytest.mark.parametrize('role', ['reader', 'writer'])
@pytest.mark.parametrize('fault', ['attempt', 'ready', 'both', 'pid', 'creationTicks', 'failed', 'running'])
def test_restore_checks_both_peers_before_starting_either(pair, role, fault):
    attempt,ready,_ = pair.paths[role]
    if fault in ('attempt','both'):
        attempt.unlink()
    if fault in ('ready','both'):
        ready.unlink()
    if fault in ('pid','creationTicks'):
        pair.states[role][fault] += 1
    if fault == 'failed':
        pair.states[role]['state'] = 'failed'
    if fault == 'running':
        pair.states[role].update(processLive=True, ready=True, state='running')
    pair.held()


@pytest.mark.parametrize('fault', ['missing','incomplete','truncated','unarchived','wrong_owner','live_owner','different_peer','different_retirement'])
def test_restore_requires_matching_retirement(pair, fault):
    proof = json.loads(pair.result.read_bytes())
    if fault == 'missing':
        pair.result.unlink()
    elif fault == 'incomplete':
        proof['verified'] = False
    elif fault == 'truncated':
        pair.result.write_bytes(pair.result.read_bytes()[:-1])
        pair.held()
        return
    elif fault == 'unarchived':
        pair.prior['archived'] = False
    elif fault == 'wrong_owner':
        pair.prior['receiptSha256'] = 'c'*64
    elif fault == 'live_owner':
        pair.prior['live'] = True
    elif fault == 'different_peer':
        pair.prior['record']['peers']['reader']['creationTicks'] += 1
    else:
        proof['memoryPeersRetired']['writer']['pid'] += 1
    if pair.result.exists():
        pair.result.write_text(json.dumps(proof, sort_keys=True))
    pair.held()


@pytest.mark.parametrize('role', ['reader', 'writer'])
def test_first_activation_refuses_a_used_slot(pair, role):
    other = 'writer' if role == 'reader' else 'reader'
    for path in pair.paths[other][:2]:
        path.unlink()
    pair.held('new')


@pytest.mark.parametrize('label', ['restored','new'])
def test_valid_pair_starts_once(pair, label):
    if label == 'new':
        for attempt,ready,_ in pair.paths.values():
            attempt.unlink()
            ready.unlink()
    assert pair.run(label)['verified']
    assert [c.args[0] for c in pair.start.call_args_list] == ['writer','reader']
    with pytest.raises((FileExistsError, cutover.CutoverHeld)):
        pair.run(label)
    assert pair.start.call_count == 2
    pair.gateway.assert_called_once()
