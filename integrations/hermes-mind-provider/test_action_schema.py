"""Conformance tests for the per-action oneOf contract of the onoes_memory tool schema.

Isolates OnoesMindProvider.get_tool_schemas by AST extraction and exec of that
single method only, so no provider package, SDK, Windows profile or live client
is imported. Validation uses the installed jsonschema Draft202012Validator.
"""
import ast
import json
import os
import unittest

from jsonschema import Draft202012Validator

_DEFAULT_SOURCE = os.environ.get("HERMES_MIND_PROVIDER_SOURCE")
if not _DEFAULT_SOURCE:
    _here = os.path.dirname(os.path.abspath(__file__))
    _pkg = os.path.join(_here, "onoes_mind_provider", "__init__.py")
    # Normal repo runs target the integration package; the flat staged layout
    # (source directly beside this test) is used when that package is absent.
    _DEFAULT_SOURCE = _pkg if os.path.isfile(_pkg) else os.path.join(_here, "__init__.py")
_SOURCE = os.environ.get("HERMES_MIND_PROVIDER_SOURCE") or _DEFAULT_SOURCE


def _load_tool_schema():
    """Compile only the get_tool_schemas method body and call it with no self use."""
    tree = ast.parse(open(_SOURCE, encoding="utf-8").read(), filename=_SOURCE)
    method = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "OnoesMindProvider":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "get_tool_schemas":
                    method = item
    if method is None:
        raise AssertionError("get_tool_schemas not found on OnoesMindProvider in " + _SOURCE)
    method.args.args = []  # drop self; the method body never uses it
    namespace = {}
    exec(compile(ast.Module(body=[method], type_ignores=[]), _SOURCE, "exec"), namespace)
    schemas = namespace["get_tool_schemas"]()
    assert isinstance(schemas, list) and len(schemas) == 1
    return schemas[0]


TOOL = _load_tool_schema()
PARAMS = TOOL["parameters"]
VALIDATOR = Draft202012Validator(PARAMS)


def errors(instance):
    return sorted(VALIDATOR.iter_errors(instance), key=lambda e: list(e.path))


class TestSchemaShape(unittest.TestCase):
    def test_single_tool_name_and_preserved_root(self):
        self.assertEqual(TOOL["name"], "onoes_memory")
        self.assertIn("Onoes-Mind", TOOL["description"])
        self.assertEqual(PARAMS["type"], "object")
        self.assertIs(PARAMS["additionalProperties"], False)
        self.assertEqual(PARAMS["required"], ["action"])
        self.assertEqual(set(PARAMS["properties"]),
            {"action","query","match_mode","kind","text","event_id","record_id",
             "expected_revision_id","limit","max_bytes"})
        self.assertEqual(PARAMS["properties"]["action"]["enum"],
            ["recall","remember","correct","forget","pending","reconcile"])

    def test_six_discriminated_branches(self):
        branches = PARAMS["oneOf"]
        self.assertEqual(len(branches), 6)
        discriminators = []
        for branch in branches:
            self.assertEqual(branch["type"], "object")
            self.assertIs(branch["additionalProperties"], False)
            discriminators.append(branch["properties"]["action"]["const"])
        self.assertEqual(sorted(discriminators),
            ["correct","forget","pending","recall","reconcile","remember"])
        for branch in branches:
            self.assertIn("action", branch["required"])

    def test_branch_property_reuse_and_kind_narrowing(self):
        by_const = {b["properties"]["action"]["const"]: b for b in PARAMS["oneOf"]}
        allowed = {"recall": ("query","kind","limit","max_bytes","match_mode"),
                   "remember": ("event_id","text","kind"),
                   "correct": ("event_id","record_id","expected_revision_id","text"),
                   "forget": ("event_id","record_id","expected_revision_id"),
                   "pending": (),
                   "reconcile": ("event_id",)}
        for name, fields in allowed.items():
            self.assertEqual(set(by_const[name]["properties"]), {"action", *fields})
        for name in ("query","kind","limit","max_bytes","match_mode"):
            self.assertEqual(by_const["recall"]["properties"][name], PARAMS["properties"][name])
        self.assertEqual(by_const["recall"]["properties"]["kind"]["enum"], ["memory","profile","all"])
        for name in ("event_id","text"):
            self.assertEqual(by_const["remember"]["properties"][name], PARAMS["properties"][name])
        self.assertEqual(by_const["remember"]["properties"]["kind"]["enum"], ["memory","profile"])
        for name in ("correct","forget"):
            for field in allowed[name]:
                self.assertEqual(by_const[name]["properties"][field], PARAMS["properties"][field])
        self.assertEqual(by_const["reconcile"]["properties"]["event_id"],
                         PARAMS["properties"]["event_id"])


class TestValidPayloads(unittest.TestCase):
    def assertValid(self, instance):
        self.assertEqual(errors(instance), [], json.dumps(instance))

    def assertInvalid(self, instance):
        self.assertTrue(errors(instance), json.dumps(instance))

    def test_recall_minimal_and_full(self):
        self.assertValid({"action": "recall"})
        self.assertValid({"action": "recall", "query": "coffee", "kind": "all", "limit": 5,
                          "max_bytes": 4096, "match_mode": "any"})

    def test_remember_minimal_and_full(self):
        self.assertValid({"action": "remember", "event_id": "evt-1", "text": "prefers black coffee"})
        self.assertValid({"action": "remember", "event_id": "evt-1", "text": "prefers black coffee",
                          "kind": "profile"})
        self.assertValid({"action": "remember", "event_id": "evt-1", "text": "note", "kind": "memory"})

    def test_correct_minimal_and_full(self):
        required = {"action": "correct", "event_id": "evt-2", "record_id": "rec-9",
                    "expected_revision_id": 3, "text": "replacement text"}
        self.assertValid(required)

    def test_forget_minimal_and_full(self):
        self.assertValid({"action": "forget", "event_id": "evt-3", "record_id": "rec-9",
                          "expected_revision_id": 3})

    def test_pending_and_reconcile(self):
        self.assertValid({"action": "pending"})
        self.assertValid({"action": "reconcile", "event_id": "evt-4"})

    def test_existing_bounds_still_enforced(self):
        self.assertValid({"action": "recall", "limit": 20, "max_bytes": 16384})
        for bad in ({"action": "recall", "limit": 21},
                    {"action": "recall", "limit": 0},
                    {"action": "recall", "max_bytes": 1023},
                    {"action": "recall", "max_bytes": 512},
                    {"action": "recall", "query": ""},
                    {"action": "remember", "event_id": "e", "text": "x" * 8193},
                    {"action": "forget", "event_id": "e", "record_id": "r", "expected_revision_id": 0},
                    {"action": "recall", "kind": "everything"}):
            self.assertTrue(errors(bad), json.dumps(bad))
        self.assertInvalid({"action": "recall", "limit": "5"})
        self.assertInvalid({"action": "recall", "match_mode": "sometimes"})
        self.assertValid({"action": "remember", "event_id": "e", "text": "x" * 8192})
        self.assertValid({"action": "recall", "query": "q" * 512})
        self.assertValid({"action": "forget", "event_id": "e", "record_id": "r",
                          "expected_revision_id": 9007199254740991})


class TestRejectedPayloads(unittest.TestCase):
    def assertInvalid(self, instance):
        self.assertTrue(errors(instance), json.dumps(instance))

    def assertValid(self, instance):
        self.assertEqual(errors(instance), [], json.dumps(instance))

    def test_required_field_removal_per_action(self):
        self.assertInvalid({"action": "remember", "event_id": "evt-1"})
        self.assertInvalid({"action": "remember", "text": "note"})
        self.assertInvalid({"action": "correct", "event_id": "evt-2", "record_id": "rec-9",
                            "expected_revision_id": 3})
        self.assertInvalid({"action": "correct", "event_id": "evt-2", "record_id": "rec-9", "text": "t"})
        self.assertInvalid({"action": "correct", "event_id": "evt-2", "text": "t"})
        self.assertInvalid({"action": "forget", "event_id": "evt-3", "record_id": "rec-9"})
        self.assertInvalid({"action": "forget", "event_id": "evt-3", "expected_revision_id": 3})
        self.assertInvalid({"action": "forget", "event_id": "evt-3"})
        self.assertInvalid({"action": "reconcile"})

    def test_missing_action(self):
        self.assertInvalid({"event_id": "evt-1", "text": "note"})

    def test_observed_defect_remember_with_limit_alone(self):
        # Real invalid call: remember plus limit (description-only fix did not stop this).
        self.assertInvalid({"action": "remember", "event_id": "evt-1", "text": "note", "limit": 5})

    def test_observed_defect_remember_with_four_unrelated_fields(self):
        # Real regression shape (prior4-extra): remember plus record_id,
        # expected_revision_id, limit and max_bytes.
        self.assertInvalid({"action": "remember", "event_id": "evt-1", "text": "note",
                            "record_id": "rec-9", "expected_revision_id": 3, "limit": 5,
                            "max_bytes": 4096})

    def test_pending_rejects_extra_field(self):
        self.assertInvalid({"action": "pending", "query": "x"})
        self.assertInvalid({"action": "pending", "event_id": "evt-1"})

    def test_cross_action_extras_rejected(self):
        self.assertInvalid({"action": "recall", "text": "note"})
        self.assertInvalid({"action": "recall", "event_id": "evt-1"})
        self.assertInvalid({"action": "recall", "record_id": "rec-9"})
        self.assertInvalid({"action": "remember", "event_id": "evt-1", "text": "note",
                            "record_id": "rec-9"})
        self.assertInvalid({"action": "remember", "event_id": "evt-1", "text": "note",
                            "expected_revision_id": 3})
        self.assertInvalid({"action": "correct", "event_id": "evt-2", "record_id": "rec-9",
                            "expected_revision_id": 3, "text": "t", "match_mode": "any"})
        self.assertInvalid({"action": "reconcile", "event_id": "evt-4", "text": "t"})

    def test_unknown_action_and_unknown_field(self):
        self.assertInvalid({"action": "purge"})
        self.assertInvalid({"action": "remember ", "event_id": "evt-1", "text": "note"})
        self.assertInvalid({"action": "recall", "banana": "yellow"})
        self.assertInvalid({"action": "remember", "event_id": "evt-1", "text": "note", "banana": 1})
        self.assertInvalid({})

    def test_kind_all_allowed_for_recall_but_not_remember(self):
        self.assertValid({"action": "recall", "kind": "all"})
        self.assertInvalid({"action": "remember", "event_id": "evt-1", "text": "note", "kind": "all"})
        self.assertInvalid({"action": "remember", "event_id": "evt-1", "text": "note", "kind": "everything"})


class TestRecallQueryDependency(unittest.TestCase):
    def test_any_needs_query_but_all_can_omit_query(self):
        self.assertTrue(errors({"action":"recall","match_mode":"any"}))
        self.assertEqual(errors({"action":"recall","match_mode":"any","query":"marker"}), [])
        self.assertEqual(errors({"action":"recall","match_mode":"all"}), [])
        self.assertEqual(errors({"action":"recall"}), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
