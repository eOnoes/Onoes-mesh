"""Synthetic tests of the actual native stop method; no real service or pidfd."""
import json
from types import SimpleNamespace

import pytest
import cloud_native_gateway as native

POLLIN, POLLNVAL = 1, 32
ORIGINAL = (4242, 1000.5)


def sample(up='false', pid='-1', ready='false', wanted='false'):
    return [up, pid, ready, wanted]


@pytest.fixture
def case(tmp_path, monkeypatch):
    g = native.NativeGateway.__new__(native.NativeGateway)
    g.home = tmp_path / 'home'; g.home.mkdir()
    g.evidence = tmp_path / 'evidence'; g.evidence.mkdir()
    g.marker = g.home / 'drain.json'
    g.unit = 'gateway-default'
    g.principal = 'mesh-cloud-window:synthetic'
    g.plan_sha256 = 'a' * 64
    g.slot_identity = (1, 2)
    g.original = g.body = g.pidfd = None
    c = SimpleNamespace(g=g, clock=0., samples=[sample()], reads=0,
        mask=POLLIN, stops=0, source_checks=0, finalizations=0,
        final_lock=None, exit_fields=['0', '-1'], state={
            'gateway_state': 'stopped', 'desired_state': 'running'})

    def write_drain(*, principal, suppress_notification, home):
        assert principal == g.principal and suppress_notification and home == g.home
        body = {'principal': principal, 'requested_at': '2026-01-01T00:00:00+00:00'}
        g.marker.write_text(json.dumps(body), encoding='utf-8')
        return body

    def fields(unit, *names):
        assert unit == g.unit
        if names == ('exitcode', 'signum'):
            return list(c.exit_fields)
        assert names == ('up', 'pid', 'ready', 'wantedup')
        value = c.samples[min(c.reads, len(c.samples) - 1)]
        c.reads += 1
        return list(value)

    def stop(unit):
        assert unit == g.unit
        c.stops += 1

    def finalize(unit, desired):
        assert unit == g.unit and desired == 'stopped'
        assert c.mask & POLLIN and c.stops == 1
        c.state['desired_state'] = desired
        c.finalizations += 1

    def source_check():
        c.source_checks += 1

    def sleep(seconds):
        assert seconds == .1
        c.clock += seconds

    class Poll:
        def register(self, fd, event):
            assert fd == 7 and event == POLLIN
        def poll(self, milliseconds):
            assert milliseconds == 0
            return [(7, c.mask)] if c.mask else []

    def pidfd_open(pid, flags):
        assert (pid, flags) == (ORIGINAL[0], 0)
        return 7

    g.identity = lambda: ORIGINAL
    g._snapshot = lambda identity, fresh: {'desired_state': 'running'}
    g._drained = lambda: True
    g._sources = source_check
    g.manager = SimpleNamespace(stop=stop, _svstat_fields=fields)
    g.drain = SimpleNamespace(write_drain_request=write_drain,
        read_drain_request=lambda home: json.loads(g.marker.read_bytes()),
        drain_requested=lambda home: g.marker.is_file())
    g.status = SimpleNamespace(get_running_pid_identity_strict=lambda path: c.final_lock,
        read_runtime_status=lambda path: dict(c.state))
    g.service_api = SimpleNamespace(_write_gateway_desired_state=finalize)
    monkeypatch.setattr(native.os, 'pidfd_open', pidfd_open, raising=False)
    monkeypatch.setattr(native.os, 'readlink', lambda path: 'anon_inode:[pidfd]')
    monkeypatch.setattr(native.select, 'POLLIN', POLLIN, raising=False)
    monkeypatch.setattr(native.select, 'POLLNVAL', POLLNVAL, raising=False)
    monkeypatch.setattr(native.select, 'poll', Poll, raising=False)
    monkeypatch.setattr(native.time, 'monotonic', lambda: c.clock)
    monkeypatch.setattr(native.time, 'sleep', sleep)
    return c


@pytest.mark.parametrize('ready', ['true', 'false'])
def test_transient_wantedup_waits_for_native_down_and_original_kernel_exit(case, ready):
    c = case
    c.samples = [sample('true', str(ORIGINAL[0]), ready, 'true'),
                 sample(ready=ready, wanted='true'), sample(ready=ready)]
    result = c.g.quiesce_and_stop(seconds=1)
    assert c.reads == 3 and c.clock == .2 and c.stops == 1
    assert c.source_checks == 1 and c.finalizations == 1
    assert result['verified'] and result['kernelRetirementConfirmed']
    assert result['nativeOwnerRetired'] and result['markerRetained']
    assert (result['pid'], result['start']) == ORIGINAL
    assert (result['nativeExitCode'], result['nativeSignalNumber']) == ('0', '-1')
    assert result['stoppedIntentFinalizedAfterRetirement']
    assert json.loads((c.g.evidence / 'GATEWAY-STOPPED.json').read_bytes()) == result
    assert c.g.marker.is_file()


def held(c):
    with pytest.raises(native.GatewayHeld):
        c.g.quiesce_and_stop(seconds=1)
    assert not (c.g.evidence / 'GATEWAY-STOPPED.json').exists()
    assert c.finalizations == 0 and c.stops == 1
    assert c.g.marker.is_file()


@pytest.mark.parametrize('up,pid', [('true', str(ORIGINAL[0])), ('false', '-1')])
def test_wantedup_remaining_true_uses_original_deadline(case, up, pid):
    case.samples = [sample(up, pid, wanted='true')]
    held(case)
    assert 1 <= case.clock < 1.2 and case.reads < 14


def test_stopped_looking_without_kernel_pollin_stays_held(case):
    case.mask = 0
    held(case)
    evidence = json.loads((case.g.evidence / 'GATEWAY-STOP-HELD.json').read_bytes())
    assert evidence['kernelEvents'] == [] and evidence['originalPid'] == ORIGINAL[0]
    assert case.clock >= 1


def test_invalid_original_pidfd_never_reports_stopped(case):
    case.mask = POLLIN | POLLNVAL
    held(case)
    assert case.clock == 0


@pytest.mark.parametrize('value', [
    sample('true', '9999'), sample('false', str(ORIGINAL[0])),
    sample('true', '-1'), sample('true', '04242'),
    sample('yes'), sample(ready='maybe'), sample(wanted='maybe'),
    sample(up=True), sample(pid=-1), sample(ready=False), sample(wanted=False),
])
def test_malformed_or_replacement_native_sample_is_rejected(case, value):
    case.samples = [value]
    held(case)
    assert case.clock == 0


@pytest.mark.parametrize('code,signal', [('1', '-1'), ('0', '9'), ('0', '0')])
def test_unclean_native_exit_does_not_issue_completion(case, code, signal):
    case.exit_fields = [code, signal]
    held(case)


def test_original_pid_lock_must_be_released(case):
    case.final_lock = ORIGINAL
    held(case)
