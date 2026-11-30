"""Saved-history regression for the A2A -> Hermes backend switch (Cyony).

Isolated by construction:

- No network, no models, no live database, no relay_server import.
- The *actual* ``bootstrap_conversations`` FunctionDef is extracted from
  relay_server.py via ``ast`` and compiled against a minimal namespace, so the
  production control flow is exercised without starting the app.
- The store is the *actual* ``relay_sessions.SessionStore`` backed by a
  temporary SQLite file; never mocked.
- Source is read ONLY from the explicitly supplied RELAY_HISTORY_SOURCE
  environment directory. There is no default, no fallback and no skip: the
  variable is required.

Run: ``RELAY_HISTORY_SOURCE=/path/to/relay python -m unittest test_relay_backend_history``
"""
from __future__ import annotations

import ast
import importlib.util
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

REQUIRED_MODULE_NAMES = ("relay_server", "relay_sessions", "relay_db")


def _require_source_dir() -> str:
    """Return the RELAY_HISTORY_SOURCE directory, or fail loudly.

    Explicit-only by design: silently falling back to a cwd, an installed
    package, or a skip would let the regression test a copy nobody ships.
    """
    raw = os.environ.get("RELAY_HISTORY_SOURCE", "").strip()
    if not raw:
        raise RuntimeError(
            "RELAY_HISTORY_SOURCE must name the directory holding the actual "
            "relay_server.py / relay_sessions.py / relay_db.py; refusing to run "
            "against a default, an installed copy, or nothing."
        )
    directory = os.path.abspath(raw)
    if not os.path.isdir(directory):
        raise RuntimeError(f"RELAY_HISTORY_SOURCE is not a directory: {directory}")
    for name in REQUIRED_MODULE_NAMES:
        path = os.path.join(directory, f"{name}.py")
        if not os.path.isfile(path):
            raise RuntimeError(f"RELAY_HISTORY_SOURCE is missing {name}.py: {path}")
    return directory


SOURCE_DIR = _require_source_dir()


def _load_from_source(name: str, register_as: str | None = None):
    """Import one Relay module strictly from SOURCE_DIR, never an installed copy.

    ``register_as`` is the name the module gets in ``sys.modules``. relay_sessions
    does a plain ``import relay_db``, so the actual relay_db must be registered
    under the plain name BEFORE relay_sessions is loaded -- otherwise the import
    resolves to an installed or cwd copy and two different relay_db objects end up
    in play (one bound in sys.modules, one used by the store).
    """
    path = os.path.normcase(os.path.abspath(os.path.join(SOURCE_DIR, f"{name}.py")))
    module_name = register_as if register_as is not None else f"relay_history_{name}"
    existing = sys.modules.get(module_name)
    if existing is not None and _module_source_path(existing) != path:
        raise RuntimeError(
            f"{module_name} is already loaded from a different file "
            f"({_module_source_path(existing)!r}); refusing to shadow it with {path!r}."
        )
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module {name!r} from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if existing is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = existing
        raise
    return module


def _module_source_path(module) -> str | None:
    """Absolute path a loaded module came from, for provenance checks."""
    raw = getattr(module, "__file__", None)
    if not raw:
        return None
    try:
        return os.path.normcase(os.path.abspath(str(raw)))
    except (TypeError, ValueError):
        return None


# Order matters: relay_db first, registered under the plain name relay_sessions
# imports it by.
relay_db = _load_from_source("relay_db", register_as="relay_db")
relay_sessions = _load_from_source("relay_sessions")

if _module_source_path(relay_db) != os.path.normcase(
        os.path.abspath(os.path.join(SOURCE_DIR, "relay_db.py"))):
    raise RuntimeError("the loaded relay_db does not come from RELAY_HISTORY_SOURCE.")
if relay_sessions.relay_db is not relay_db:
    raise RuntimeError(
        "relay_sessions bound a different relay_db object "
        f"({_module_source_path(relay_sessions.relay_db)!r} vs "
        f"{_module_source_path(relay_db)!r}); the actual relay_db must be "
        "registered under the plain 'relay_db' name before relay_sessions loads."
    )
if _module_source_path(relay_sessions) != os.path.normcase(
        os.path.abspath(os.path.join(SOURCE_DIR, "relay_sessions.py"))):
    raise RuntimeError(
        "the loaded relay_sessions does not come from RELAY_HISTORY_SOURCE."
    )
SessionStore = relay_sessions.SessionStore


def _bootstrap_conversations():
    """Compile the actual bootstrap_conversations FunctionDef from source.

    ast-extracted so the real production body runs; nothing here mirrors or
    reimplements it. The namespace below is the only fixture it sees.
    """
    with open(os.path.join(SOURCE_DIR, "relay_server.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    func = next(
        (node for node in tree.body
         if isinstance(node, ast.FunctionDef) and node.name == "bootstrap_conversations"),
        None,
    )
    if func is None:
        raise RuntimeError(
            "bootstrap_conversations FunctionDef not found in the actual relay_server.py"
        )
    module = ast.Module(body=[func], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace: dict = {}
    exec(compile(module, os.path.join(SOURCE_DIR, "relay_server.py"), "exec"), namespace)
    return namespace["bootstrap_conversations"]


BOOTSTRAP = _bootstrap_conversations()


def _fake_a2a_reconcile():
    """Stub for the reconcile helper: history loading must not depend on it."""
    return SimpleNamespace(waiting_source=lambda sessions, aid, sid: False)


def _make_agent(agent_id: str, name: str, backend: str, is_a2a: bool):
    return SimpleNamespace(
        id=agent_id,
        name=name,
        backend=backend,
        is_a2a=is_a2a,
        cfg={},
        msgs=[],
        conversation_id=None,
        status="idle",
    )


def _run_bootstrap(sessions: SessionStore, agents: dict) -> None:
    BOOTSTRAP.__globals__["AGENTS"] = agents
    BOOTSTRAP.__globals__["SESSIONS"] = sessions
    BOOTSTRAP.__globals__["relay_a2a_reconcile"] = _fake_a2a_reconcile()
    BOOTSTRAP()


def _synthetic_messages():
    """Current-dated synthetic transcript: role in k, content in t.

    Contents embed a current UTC timestamp so ordering is pinned to this run;
    Cyony speaks first, so the A2A-era history is unambiguously oldest.
    """
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return [
        ("you", f"A2A question from before the backend switch [{stamp}]"),
        ("ag", f"A2A answer saved while Cyony was still A2A [{stamp}]"),
        ("you", f"A2A follow-up that must survive the restart [{stamp}]"),
    ], stamp


class SavedHistoryTestCase(unittest.TestCase):
    """Real SessionStore on a temporary SQLite file, one fresh file per test."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="relay-history-")
        self.db_path = os.path.join(self._tmp.name, "relay_history.sqlite3")
        self.sessions = SessionStore(self.db_path)

    def tearDown(self) -> None:
        self.sessions.db.close()
        self._tmp.cleanup()

    # ------------------------------------------------------------------ util --
    def _seed_cyony_a2a_history(self, agents: dict) -> tuple[str, list]:
        """First boot as A2A, then append the transcript into the active session."""
        _run_bootstrap(self.sessions, agents)
        sid = agents["cyony"].conversation_id
        expected, _stamp = _synthetic_messages()
        for role, content in expected:
            self.sessions.add_message("cyony", sid, role, content)
        return sid, expected

    # ----------------------------------------------------------------- tests --
    def test_a2a_then_hermes_retains_transcript(self) -> None:
        """History loaded on boot survives switching the SAME agent to Hermes."""
        agents = {
            "cyony": _make_agent("cyony", "Cyony", "a2a", True),
            "echo": _make_agent("echo", "Echo", "hermes", False),
        }
        sid, expected = self._seed_cyony_a2a_history(agents)
        self.assertTrue(sid, "A2A boot must attach Cyony to an active conversation")
        self.assertEqual(agents["cyony"].conversation_id, sid)
        self.assertNotEqual(agents["cyony"].conversation_id, agents["echo"].conversation_id)

        # A2A boot loaded (empty) history through the non-openclaw branch.
        self.assertEqual(agents["cyony"].msgs, [])

        # Simulate another A2A bootstrap BEFORE switching backends: the saved A2A
        # messages must come back in order. This pins the non-openclaw branch; a
        # mutation to ``if agent.backend == "hermes":`` would leave msgs empty here.
        agents["cyony"].msgs = []  # a fresh process would have nothing in memory
        _run_bootstrap(self.sessions, agents)
        self.assertEqual(agents["cyony"].conversation_id, sid)
        self.assertEqual(
            [(m["k"], m["t"]) for m in agents["cyony"].msgs],
            expected,
            "an A2A bootstrap must reload the saved A2A transcript in order",
        )

        # Same agent, backend switched to the existing Hermes adapter.
        agents["cyony"].backend = "hermes"
        agents["cyony"].is_a2a = False
        agents["cyony"].msgs = []  # a fresh process would have nothing in memory
        _run_bootstrap(self.sessions, agents)

        # The saved transcript is back: same conversation, order, roles, content.
        self.assertEqual(agents["cyony"].conversation_id, sid)
        self.assertEqual(
            [(m["k"], m["t"]) for m in agents["cyony"].msgs],
            expected,
            "switching Cyony A2A -> Hermes must not drop the saved transcript",
        )
        for message in agents["cyony"].msgs:
            self.assertEqual(message["attachments"], [])
            self.assertTrue(message["created_at"])

        # Echo continuity: other agent keeps its own active conversation.
        self.assertEqual(self.sessions.active("echo")["id"], agents["echo"].conversation_id)
        self.assertEqual(agents["echo"].msgs, [])

    def test_restart_preserves_selected_conversation_and_other_agent(self) -> None:
        """Reopen the same SQLite file: active ID and both agents' history persist."""
        agents = {
            "cyony": _make_agent("cyony", "Cyony", "a2a", True),
            "echo": _make_agent("echo", "Echo", "hermes", False),
        }
        sid, expected = self._seed_cyony_a2a_history(agents)
        echo_sid = agents["echo"].conversation_id
        self.sessions.add_message("echo", echo_sid, "you", "Echo keeps its own history")

        # Explicitly select an OLDER Cyony conversation after creating another:
        # create a newer conversation (it becomes active), then activate the older
        # saved one again, so the restart must re-attach to the OLD id.
        newer = self.sessions.create("cyony", title="Newer conversation")
        self.sessions.add_message("cyony", newer["id"], "you", "newer session message")
        self.sessions.activate("cyony", sid)
        self.assertEqual(self.sessions.active("cyony")["id"], sid)

        # Simulated restart: new store instance over the same file, empty memory.
        self.sessions.db.close()
        self.sessions = SessionStore(self.db_path)
        agents = {
            "cyony": _make_agent("cyony", "Cyony", "hermes", False),
            "echo": _make_agent("echo", "Echo", "hermes", False),
        }
        _run_bootstrap(self.sessions, agents)

        self.assertEqual(agents["cyony"].conversation_id, sid)
        self.assertNotEqual(agents["cyony"].conversation_id, newer["id"])
        self.assertEqual(
            [(m["k"], m["t"]) for m in agents["cyony"].msgs],
            expected,
            "restart must preserve the previously selected old Cyony conversation",
        )
        self.assertEqual(
            [(m["k"], m["t"]) for m in agents["echo"].msgs],
            [("you", "Echo keeps its own history")],
            "the other agent's conversation must remain intact across restart",
        )
        self.assertEqual(self.sessions.active("echo")["id"], echo_sid)

    def test_new_session_keeps_prior_history(self) -> None:
        """Starting a new conversation must not erase the old saved messages."""
        agents = {"cyony": _make_agent("cyony", "Cyony", "a2a", True)}
        old_sid, expected = self._seed_cyony_a2a_history(agents)

        new = self.sessions.create("cyony", title="New conversation")
        self.sessions.add_message("cyony", new["id"], "you", "brand new session message")

        stored = self.sessions.messages("cyony", old_sid)
        self.assertEqual(
            [(m["k"], m["t"]) for m in stored],
            expected,
            "old conversation messages must survive creation of a new session",
        )
        self.assertEqual(
            [(m["k"], m["t"]) for m in self.sessions.messages("cyony", new["id"])],
            [("you", "brand new session message")],
        )
        self.assertEqual(self.sessions.active("cyony")["id"], new["id"])

        # Boot re-attaches to the active (new) session; the old one is still there.
        _run_bootstrap(self.sessions, agents)
        self.assertEqual(agents["cyony"].conversation_id, new["id"])
        self.assertEqual(
            [(m["k"], m["t"]) for m in agents["cyony"].msgs],
            [("you", "brand new session message")],
        )
        self.assertIn(old_sid, [row["id"] for row in self.sessions.list("cyony")])

    def test_owner_boundary_on_saved_conversation(self) -> None:
        """A saved Cyony conversation is not readable through Echo."""
        agents = {
            "cyony": _make_agent("cyony", "Cyony", "a2a", True),
            "echo": _make_agent("echo", "Echo", "hermes", False),
        }
        sid, expected = self._seed_cyony_a2a_history(agents)
        first_content = expected[0][1]

        with self.assertRaises(KeyError):
            self.sessions.get("echo", sid)
        with self.assertRaises(KeyError):
            self.sessions.messages("echo", sid)
        with self.assertRaises(KeyError):
            self.sessions.activate("echo", sid)

        # Owner-side access still works after the boundary attempts.
        self.assertEqual(
            [m["t"] for m in self.sessions.messages("cyony", sid)][:1],
            [first_content],
        )


if __name__ == "__main__":
    unittest.main()
