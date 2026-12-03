"""Bootstrap a FRESH already-approved managed reader/writer pair.

Not a launcher or authority: the caller pins modules, holds an exclusive
launcher window, installs the approved source and runs this in a FRESH
interpreter with ONE Mind source root. Grant/source/custody validation is
performed natively by the injected reader/writer/roles APIs. No credential
issuance, no retries, no module-cache tricks, no filesystem writes other
than os.path.lexists absence probes.
"""

import json
import math
import os
import time


class BootstrapHold(Exception):
    """Refusal or hold condition; handles list retains every launched child."""


_TRANSIENT = object()


def _check_timeout(timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise BootstrapHold("timeout must be a finite number in (0, 90]")
    if not math.isfinite(timeout):
        raise BootstrapHold("timeout must be a finite number in (0, 90]")
    if not (0 < timeout <= 90):
        raise BootstrapHold("timeout must be a finite number in (0, 90]")


def _observe(service_state, deadline):
    """One observation of the SAME known child.

    Missing/partial ready JSON during warming returns the _TRANSIENT sentinel
    so the poll loop keeps waiting on the SAME birth-checked live child until
    the deadline. Any other native error propagates unchanged.
    """
    try:
        return service_state()
    except FileNotFoundError:
        return _TRANSIENT
    except json.JSONDecodeError:
        return _TRANSIENT


def _wait_ready(window, child, stamp, roles, service_state, deadline, hold_message):
    """Poll the SAME known live child until ready; never relaunch or replace."""
    while True:
        window.assert_held()
        if child.poll() is not None:
            raise BootstrapHold(hold_message)
        if roles.creation_ticks(child._handle) != stamp:
            raise BootstrapHold(hold_message)
        if time.monotonic() >= deadline:
            raise BootstrapHold(hold_message)
        state = _observe(service_state, deadline)
        if time.monotonic() >= deadline:
            raise BootstrapHold(hold_message)
        if state is _TRANSIENT:
            if time.monotonic() >= deadline:
                raise BootstrapHold(hold_message)
            time.sleep(0.05)
            continue
        if state.get("pid") != child.pid or state.get("creationTicks") != stamp:
            raise BootstrapHold(hold_message)
        if state.get("processLive") is not True:
            raise BootstrapHold(hold_message)
        if state.get("ready") is True:
            return state
        if time.monotonic() >= deadline:
            raise BootstrapHold(hold_message)
        time.sleep(0.05)


def bootstrap_pair(window, *, roles, reader, writer, reader_args, writer_args,
                   handles, timeout=90):
    """Bootstrap a fresh managed reader/writer pair inside a held window.

    handles is a caller-owned list of (child, stamp) tuples; every launched
    child is appended immediately and retained on every error path. No
    close/stop/retry/removal happens here; native LaunchUnknown propagates
    unchanged with its child already retained.
    """
    window.assert_held()
    _check_timeout(timeout)

    # Both checked_profile calls run BEFORE anything is launched.
    reader_profile, reader_role, _rb = reader.checked_profile(*reader_args)
    writer_profile, writer_role, _wb = writer.checked_profile(*writer_args)
    targets = [
        reader_profile["attemptPath"], reader_profile["stopPath"],
        reader_role["readyPath"], reader_role["stopPath"],
        writer_profile["attemptPath"], writer_profile["readyPath"],
        writer_profile["stopPath"],
    ]
    if len(set(targets)) != 7:
        raise BootstrapHold("fresh targets must be seven distinct paths")
    for path in targets:
        if os.path.lexists(path):
            raise BootstrapHold("leftover target present before first launch")

    deadline = time.monotonic() + timeout

    child, stamp = reader.launch_service(*reader_args)
    handles.append((child, stamp))
    _wait_ready(window, child, stamp, roles,
                lambda: reader.service_state(*reader_args), deadline,
                "Fresh memory bootstrap held")

    if time.monotonic() >= deadline:
        raise BootstrapHold("Fresh memory bootstrap held")
    wchild, wstamp = writer.launch_service(*writer_args)
    handles.append((wchild, wstamp))
    _wait_ready(window, wchild, wstamp, roles,
                lambda: writer.service_state(*writer_args), deadline,
                "Fresh memory bootstrap held")

    window.assert_held()
    if time.monotonic() >= deadline:
        raise BootstrapHold("Fresh memory bootstrap held")
    reread = _observe(lambda: reader.service_state(*reader_args), deadline)
    if time.monotonic() >= deadline:
        raise BootstrapHold("Fresh memory bootstrap held")
    if (reread is _TRANSIENT or not isinstance(reread, dict)
            or reread.get("pid") != child.pid or reread.get("creationTicks") != stamp
            or reread.get("processLive") is not True
            or reread.get("ready") is not True):
        raise BootstrapHold("reader no longer ready after writer bootstrap")

    return {"state": "ready", "processChanges": 2}
