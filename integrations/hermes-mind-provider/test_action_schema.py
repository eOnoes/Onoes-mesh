"""Portable wire contract for onoes_memory. Conditional rules live in the runtime.

Isolates OnoesMindProvider.get_tool_schemas by AST extraction and exec of that
single method only, so no provider package, SDK, Windows profile or live client
is imported. See test_provider.py for runtime and transport checks.
"""
import ast
import json
import os
import unittest

from jsonschema import Draft7Validator, Draft202012Validator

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
    with open(_SOURCE, encoding="utf-8") as source:
        tree = ast.parse(source.read(), filename=_SOURCE)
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
            {"action","query","match_mode","kind","text","event_id","record_id","expand_record_id",
             "expected_revision_id","limit","max_bytes"})
        self.assertEqual(PARAMS["properties"]["action"]["enum"],
            ["recall","remember","correct","forget","pending","reconcile"])

    def test_portable_after_json_round_trip(self):
        params = json.loads(json.dumps(PARAMS, allow_nan=False))
        for validator in (Draft7Validator, Draft202012Validator):
            validator.check_schema(params)
        self.assertEqual(set(params), {"type", "properties", "additionalProperties", "required"})
        for name, field in params["properties"].items():
            # Closed vocabulary also excludes nested schema combinators and type arrays.
            self.assertIn(field["type"], ("string", "integer"), name)
            self.assertLessEqual(set(field), {"type", "description", "enum", "minimum",
                                              "maximum", "minLength", "maxLength"}, name)
            self.assertTrue(all(isinstance(v, str) for v in field.get("enum", [])))
        for action in params["properties"]["action"]["enum"]:
            self.assertIn(action + ":", TOOL["description"])

    def test_invalid_envelope_and_unknown_fields(self):
        for bad in (None, [], {}, {"event_id":"e"}, {"action":None}, {"action":"purge"},
                    {"action":"remember "}, {"action":"recall","banana":1}):
            self.assertTrue(errors(bad))

    def test_action_rules_are_intentionally_runtime_only(self):
        # The wire grammar cannot express these conditional constraints portably.
        for args in ({"action":"remember"}, {"action":"recall","match_mode":"any"},
                     {"action":"pending","limit":1}):
            self.assertEqual(errors(args), [])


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
