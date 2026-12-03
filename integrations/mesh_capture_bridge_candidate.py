"""Guarded cold-capture bridge for an already-approved same-grant source update.

This helper orchestrates EXISTING native launcher methods only. It is not a
launcher and not a service supervisor. The caller must already have:
  * pinned the injected startup/launch/roles modules,
  * installed the approved source update,
  * an exclusive held launcher window (paused existing recovery task),
  * the original owner receipt retained at its fixed path.

This helper never performs overlay/task/profile writes, never changes
permissions, never starts memory actors, and never claims connected success.
It never creates or mutates the receipt itself; receipt replacement happens
only inside startup.publish_capture, which preserves the beforeimage.

On a guard failure before launch this raises BridgeHold with a fixed message
carrying no private values. A native launch-unknown exception (which carries
the original handle) propagates unchanged: never retried, never wrapped,
never killed, never cleaned up here. Any failure from publish_capture after
the child exists is wrapped exactly once as startup.StartupUnknown([child])
with no implicit cause; never killed, never retried, never cleaned up here.
"""

import os
import re
from pathlib import Path

RECEIPT_NAME = "workroom-ab-preview-process.json"

_SHA_RE = re.compile("[0-9a-f]{64}")


class BridgeHold(Exception):
    """Fixed, value-free hold signal raised before any launch attempt."""


def _hold():
    raise BridgeHold("Capture source transition held")


def _strict_int(value):
    if isinstance(value, bool) or not isinstance(value, int):
        _hold()
    if value <= 0:
        _hold()
    return value


def _sha(value):
    if not isinstance(value, str):
        _hold()
    if _SHA_RE.fullmatch(value) is None:
        _hold()
    return value


def capture_once(window, *, startup, launch, roles, approval_path,
                 approval_sha, previous_receipt_path, previous_receipt_sha256,
                 previous_pid, previous_creation_ticks):
    window.assert_held()

    root = startup.ROOT
    if not isinstance(root, Path):
        _hold()
    if window.workspace != root:
        _hold()

    # Fixed previous-receipt location: exactly ROOT.parent / RECEIPT_NAME.
    # The receipt MUST exist as a regular canonical file: strict resolution,
    # no symlink at the leaf, and the resolved path must equal the fixed path.
    if not isinstance(previous_receipt_path, Path):
        _hold()
    expected_receipt = root.parent / RECEIPT_NAME
    if previous_receipt_path != expected_receipt:
        _hold()
    if not os.path.lexists(previous_receipt_path):
        _hold()
    if previous_receipt_path.is_symlink():
        _hold()
    try:
        resolved_receipt = previous_receipt_path.resolve(strict=True)
    except OSError:
        _hold()
    if resolved_receipt != previous_receipt_path:
        _hold()
    if not os.path.isfile(str(resolved_receipt)):
        _hold()

    # Strict identity fields: pid/ticks are positive ints (bool rejected);
    # digests are exactly 64 lowercase hex chars (no signs/whitespace).
    old_sha = _sha(previous_receipt_sha256)
    _sha(approval_sha)
    _strict_int(previous_pid)
    _strict_int(previous_creation_ticks)

    # Exact old record read with hash check (bounded canonical regular-file
    # JSON parser; duplicate keys rejected by startup.read itself). The
    # original record is FLAT: Id plus ticks derived by the native
    # startup.receipt_ticks helper, never an Owner sub-object here.
    old_record = startup.read(previous_receipt_path, old_sha)
    if not isinstance(old_record, dict):
        _hold()
    if old_record.get("Id") != previous_pid:
        _hold()
    if startup.receipt_ticks(old_record) != previous_creation_ticks:
        _hold()

    # Original owner must be observed dead; observation errors propagate and
    # hold the transition. Never treat an error as "dead".
    if roles.same_process_alive(previous_pid, previous_creation_ticks):
        _hold()

    # Validate the new approved startup and installed source with existing
    # native verification only. The capture selection lives in the handoff;
    # native checked_launch/launch_mesh receive the selection's three
    # arguments. checked_launch returns the profile installed on disk, which
    # must equal the approved capture profile body exactly.
    approved, handoff, memory, recovery = startup.checked_startup(
        approval_path, approval_sha)
    profiles = startup.profiles(handoff)
    if not isinstance(profiles, dict):
        _hold()
    selection = handoff.get("capture")
    expected_profile = profiles.get("capture")
    if not isinstance(selection, dict):
        _hold()
    profile, roles_object = launch.checked_launch(
        selection["profilePath"], selection["profileSha256"],
        selection["approvalPath"])
    if not isinstance(profile, dict):
        _hold()
    if profile != expected_profile:
        _hold()
    if roles_object is not roles:
        _hold()
    if profile.get("schema") != launch.CAPTURE_SCHEMA:
        _hold()
    if profile.get("workspace") != str(root):
        _hold()

    # Fixed capture-log paths from the approved profile only: the native
    # profile carries them as STRINGS; require absent (lexists so broken
    # links count as present) and mutually distinct.
    log_paths = []
    for key in ("attemptPath", "stdoutPath", "stderrPath"):
        value = profile.get(key)
        if not isinstance(value, str):
            _hold()
        candidate = Path(value)
        if os.path.lexists(str(candidate)):
            _hold()
        log_paths.append(str(candidate))
    if len(set(log_paths)) != 3:
        _hold()

    # Immediately before launch: recheck the fixed old-receipt digest and the
    # original death observation.
    if startup.digest(previous_receipt_path) != old_sha:
        _hold()
    if roles.same_process_alive(previous_pid, previous_creation_ticks):
        _hold()

    # Native exclusive attempt/log creation. A native launch-unknown
    # exception propagates unchanged with its original handle: no wrap,
    # no retry, no kill, no removal.
    child, ticks, record = launch.launch_mesh(
        selection["profilePath"], selection["profileSha256"],
        selection["approvalPath"])

    # Sole receipt transition path. publish_capture returns nothing on
    # success; any failure after the child exists is wrapped exactly once as
    # startup.StartupUnknown retaining the child, with no implicit cause.
    # Never kill, never retry, never clean up here.
    try:
        startup.publish_capture(window, launch, roles, profile, selection,
                                child, ticks, old_sha)
    except Exception as error:
        raise startup.StartupUnknown([child], error) from None
    return {"state": "published_capture", "processChanges": 1}, [child]
