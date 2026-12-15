"""Offline unittest for concise shared-reader query guidance in the actual system_prompt_block.

The provider FunctionDef is extracted by AST (as in test_shared_reader_discovery.py), never by
importing the live plugin. No profiles, custody, credentials, servers, models, installs or
network. A small in-memory sqlite FTS5 fixture demonstrates (NOT production authorization
verification) the implicit AND, ALL-term match semantics: a whole conversational sentence can
miss while short distinctive terms or the exact synthetic handoff identifier find the intended
shared row; private/other-project rows stay excluded. No algorithm change.
"""
import ast
import os
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace


def _provider_source_path():
    override = os.environ.get("HERMES_MIND_PROVIDER_SOURCE")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent / "onoes_mind_provider" / "__init__.py"


def _compile_system_prompt_block():
    source_path = _provider_source_path()
    tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
    function = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "OnoesMindProvider":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "system_prompt_block":
                    function = item
                    break
        if function is not None:
            break
    if function is None:
        raise AssertionError("system_prompt_block not found in class OnoesMindProvider of " + str(source_path))
    module = ast.Module(body=[function], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {}
    exec(compile(module, str(source_path), "exec"), namespace)
    return namespace["system_prompt_block"]


def _invoke(enabled, shared_project_tool):
    block = _compile_system_prompt_block()
    self_value = SimpleNamespace(_enabled=enabled,
        _profile=SimpleNamespace(body={"shared_project_tool": shared_project_tool}))
    return block(self_value)


class SharedReaderQueryGuidance(unittest.TestCase):
    def test_configured_reader_gets_all_terms_and_short_query_guidance(self):
        text = _invoke(True, "read_project_context")
        self.assertIn("requires ALL supplied terms", text)
        self.assertIn("short distinctive keyword", text)
        self.assertIn("exact", text)
        self.assertIn("never submit the whole conversational request", text)

    def test_shared_previews_follow_the_advertised_schema_and_keep_selection_explicit(self):
        text = _invoke(True, "shared_docs_reader")
        self.assertIn("Use only advertised options", text)
        self.assertIn("omit keyword_preview", text)
        self.assertIn("handoff_brief=true for an exact handoff ID", text)
        self.assertIn("keyword_preview=true for keywords", text)
        self.assertIn("full handoff, query that ID alone", text)
        self.assertIn("Only for a keyword hit", text)
        self.assertIn("same query and limit with expand_record_id", text)
        self.assertIn("Truncated results can omit matches", text)
        self.assertIn("Only a complete empty result", text)
        for option in ("handoff_brief", "keyword_preview", "expand_record_id"):
            self.assertNotIn(option, _invoke(True, None))

    def test_configured_reader_gets_empty_result_meaning_guidance(self):
        text = _invoke(True, "read_project_context")
        self.assertIn("matched no records", text)
        self.assertIn("does not mean the shared scope is empty", text)
        self.assertIn("access is denied", text)
        self.assertIn("memory is unavailable", text)
        self.assertIn("broader or private search is allowed", text)

    def test_guidance_names_no_specific_route_identifier_or_answer(self):
        text = _invoke(True, "read_project_context")
        lowered = text.casefold()
        for hardcoded in ("nims", "row-a", "row-b", "row-c", "row-o", "row-p", "records[]",
                "match_mode", "v3", "superseded", "retry", "fallback reader"):
            self.assertNotIn(hardcoded, lowered)

    def test_second_configured_name_is_preserved_with_guidance(self):
        text = _invoke(True, "shared_docs_reader")
        self.assertIn("separately authorized shared_docs_reader tool", text)
        self.assertIn("requires ALL supplied terms", text)
        self.assertNotIn("read_project_context", text)

    def test_no_shared_reader_output_contains_none_of_new_guidance(self):
        text = _invoke(True, "")
        self.assertIn("Shared project access requires its own authorized reader.", text)
        self.assertIn("Your canonical private durable memory is Onoes-Mind.", text)
        for fragment in ("ALL supplied terms", "distinctive", "matched no records",
                "tool_describe", "tool_call", "deferred"):
            self.assertNotIn(fragment, text)

    def test_disabled_output_is_empty(self):
        self_value = SimpleNamespace(_enabled=False, _profile=None)
        self.assertEqual(_compile_system_prompt_block()(self_value), "")

    def test_existing_private_and_discovery_constraints_remain(self):
        text = _invoke(True, "read_project_context")
        self.assertIn("Do not claim a save without a durable receipt", text)
        self.assertIn("Read current entries before correction or forget", text)
        self.assertIn("Do not fall back to native memory", text)
        self.assertIn("never search for or call an unconfigured reader", text)
        self.assertIn("Discovery grants no new permission", text)
        self.assertIn("tool_describe", text)
        self.assertIn("tool_call", text)
        self.assertIn("deferred-tool catalog", text)
        self.assertIn("Not appearing in the initial tool list alone does not establish", text)


HANDOFF_ID = "handoff-7f3a"


def _fts_available():
    probe = None
    try:
        probe = sqlite3.connect(":memory:")
        probe.execute("CREATE VIRTUAL TABLE probe USING fts5(x)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        if probe is not None:
            probe.close()


def _match_shared(db, match_query):
    """Real FTS5 MATCH SQL with explicit project AND shared-scope filters: the only rows the
    shared reader surface could ever see are project = 'proj-a' AND scope = 'shared'."""
    return [row_id for (row_id,) in db.execute(
        "SELECT row_id FROM shared_docs WHERE project = 'proj-a' AND scope = 'shared' "
        "AND shared_docs MATCH ?", (match_query,))]


@unittest.skipUnless(_fts_available(), "sqlite3 build lacks the FTS5 module")
class Fts5AllTermSearchDemonstration(unittest.TestCase):
    """DEMONSTRATION ONLY - not production authorization verification.

    A small in-memory FTS5 table with four synthetic rows shows the keyword behavior the
    guidance teaches: FTS5 implicit AND means ALL supplied terms must appear, so a whole
    conversational sentence misses while short distinctive terms or the exact handoff
    identifier match. Corrections, supersession and latest revisions are covered by
    production regressions, not by this fixture.
    """

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        # Column order matches the INSERT below: row_id, scope, project, then the INDEXED text.
        self.db.execute("CREATE VIRTUAL TABLE shared_docs USING fts5(row_id UNINDEXED, "
            "scope UNINDEXED, project UNINDEXED, text)")
        self.db.executemany("INSERT INTO shared_docs VALUES (?,?,?,?)", [
            ("row-a", "shared", "proj-a", "handoff memo quarterly budget draft %s review" % HANDOFF_ID),
            ("row-c", "shared", "proj-a", "unrelated vendor onboarding checklist"),
            ("row-p", "private", "proj-a", "handoff memo quarterly budget draft %s private notes" % HANDOFF_ID),
            ("row-o", "shared", "proj-b", "handoff memo quarterly budget draft %s other project" % HANDOFF_ID),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_whole_conversational_sentence_misses(self):
        sentence = ("can you please remember and remind me of the latest quarterly budget "
                    "draft handoff memo")
        self.assertEqual(_match_shared(self.db, '"%s"' % '" AND "'.join(sentence.split())), [])

    def test_concise_distinctive_terms_match(self):
        self.assertEqual(_match_shared(self.db, '"handoff" AND "memo" AND "budget"'), ["row-a"])

    def test_exact_quoted_handoff_identifier_matches(self):
        self.assertEqual(_match_shared(self.db, '"%s"' % HANDOFF_ID), ["row-a"])

    def test_all_terms_required_one_absent_word_misses(self):
        self.assertEqual(_match_shared(self.db, '"handoff" AND "memo" AND "nonexistentterm"'), [])

    def test_private_and_other_project_rows_excluded(self):
        broad = '"handoff" AND "memo" AND "quarterly" AND "budget" AND "draft"'
        self.assertEqual(_match_shared(self.db, broad), ["row-a"])
        all_scopes = [r for (r,) in self.db.execute(
            "SELECT row_id FROM shared_docs WHERE shared_docs MATCH ?", (broad,))]
        self.assertEqual(sorted(all_scopes), ["row-a", "row-o", "row-p"])


if __name__ == "__main__":
    unittest.main()
