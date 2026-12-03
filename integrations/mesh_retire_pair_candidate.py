"""Retire a pinned gateway process pair via existing native services only.

Caller preconditions (NOT enforced here as an authorization boundary):
exact owner receipt/startup grants/source pins validated, and the native
launcher window held exclusively. gateway is a normalized dict with keys
pid,creationTicks,port,writer,reader; writer/reader are dicts with
pid,creationTicks. Handles are caller-owned and appended immediately.
"""

import time


class RetirementHold(Exception):
    """Retirement cannot proceed; prior observations remain retained."""


def _strict_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _require_identity(pid, ticks):
    if not _strict_int(pid) or not _strict_int(ticks):
        raise RetirementHold("Exact retirement held")


def retire_pair(window, *, roles, recovery, writer, reader, gateway,
                writer_args, reader_args, node_executable, python_executable,
                gateway_entry, handles, timeout=90):
    window.assert_held()
    if not (isinstance(timeout, (int, float)) and not isinstance(timeout, bool)
            and 0 < timeout <= 90):
        raise RetirementHold("Exact retirement held")
    gw_pid, gw_ticks, gw_port = gateway["pid"], gateway["creationTicks"], gateway["port"]
    _require_identity(gw_pid, gw_ticks)
    if not (_strict_int(gw_port) and gw_port <= 65535):
        raise RetirementHold("Exact retirement held")
    w_pid, w_ticks = gateway["writer"]["pid"], gateway["writer"]["creationTicks"]
    r_pid, r_ticks = gateway["reader"]["pid"], gateway["reader"]["creationTicks"]
    _require_identity(w_pid, w_ticks)
    _require_identity(r_pid, r_ticks)
    if len({gw_pid, w_pid, r_pid}) != 3:
        raise RetirementHold("Exact retirement held")

    # Read both worker states before any stop; unknown/mismatch holds.
    w_state = writer.service_state(*writer_args)
    r_state = reader.service_state(*reader_args)
    for state, pid, ticks in ((w_state, w_pid, w_ticks), (r_state, r_pid, r_ticks)):
        if (state.get("ready") is not True or state.get("processLive") is not True
                or state.get("pid") != pid or state.get("creationTicks") != ticks):
            raise RetirementHold("Exact retirement held")

    window._owns_gateway(gw_pid, gw_port)

    # Construct all three observations BEFORE stopping anything; an open
    # handle is appended immediately even if a later construction fails.
    gw_obs = recovery.ProcessObservation(window, roles, gw_pid, gw_ticks,
                                         [node_executable, gateway_entry, "--native-mind"],
                                         allow_terminate=True)
    handles.append(gw_obs)
    w_obs = recovery.ProcessObservation(window, roles, w_pid, w_ticks, [python_executable])
    handles.append(w_obs)
    r_obs = recovery.ProcessObservation(window, roles, r_pid, r_ticks, [python_executable])
    handles.append(r_obs)

    # All three must be live before the first stop.
    for obs in (gw_obs, w_obs, r_obs):
        if obs.poll() is not None:
            raise RetirementHold("Exact retirement held")

    gw_obs.terminate()
    deadline = time.monotonic() + timeout
    while True:
        window.assert_held()
        if gw_obs.poll() is not None:
            break
        if time.monotonic() >= deadline:
            raise RetirementHold("Exact retirement held")
        time.sleep(0.05)

    writer.request_stop(*writer_args)
    while True:
        window.assert_held()
        if w_obs.poll() is not None:
            break
        if time.monotonic() >= deadline:
            raise RetirementHold("Exact retirement held")
        time.sleep(0.05)

    reader.request_stop(*reader_args)
    while True:
        window.assert_held()
        if r_obs.poll() is not None:
            break
        if time.monotonic() >= deadline:
            raise RetirementHold("Exact retirement held")
        time.sleep(0.05)

    # Reconfirm native state: same identity, process no longer live.
    w_state = writer.service_state(*writer_args)
    r_state = reader.service_state(*reader_args)
    for state, pid, ticks in ((w_state, w_pid, w_ticks), (r_state, r_pid, r_ticks)):
        if (state.get("processLive") is not False
                or state.get("pid") != pid or state.get("creationTicks") != ticks):
            raise RetirementHold("Exact retirement held")
    return {"state": "retired", "processChanges": 3}
