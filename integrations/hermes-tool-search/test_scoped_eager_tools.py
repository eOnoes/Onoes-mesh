"""Offline unittests for the default-off tools.tool_search.eager option.

Loads the ACTUAL candidate module from HERMES_TOOL_SEARCH_SOURCE; existing native
dependencies (tools.*, toolsets, hermes_cli.*) resolve from HERMES_SOURCE on sys.path.
No network, model, credentials, servers or profile reads."""

import importlib.util
import os
import sys
import unittest
from unittest import mock

HERMES_SOURCE = os.environ.get("HERMES_SOURCE")
CANDIDATE = os.environ.get("HERMES_TOOL_SEARCH_SOURCE")
if not HERMES_SOURCE or not CANDIDATE:
    raise SystemExit("set HERMES_SOURCE and HERMES_TOOL_SEARCH_SOURCE (no installs, no profiles)")
if HERMES_SOURCE not in sys.path:
    sys.path.insert(0, HERMES_SOURCE)

spec = importlib.util.spec_from_file_location("tools.tool_search", CANDIDATE)
candidate = importlib.util.module_from_spec(spec)
sys.modules["tools.tool_search"] = candidate  # dataclass needs the module registered
spec.loader.exec_module(candidate)


def tool_def(name):
    return {"type": "function", "function": {"name": name, "description": "synthetic test tool",
                                             "parameters": {"type": "object", "properties": {}}}}


def eager_of(cfg):
    return getattr(cfg, "eager_tools", frozenset())  # safe default: baseline must not AttributeError


class ScopedEagerToolsTest(unittest.TestCase):
    def setUp(self):
        # Synthetic names classify as MCP/plugin without a real registry/server.
        patcher = mock.patch.object(candidate, "_registry_toolset",
                                    side_effect=lambda n: "mcp-synth" if n != "core_x" else None)
        patcher.start()
        self.addCleanup(patcher.stop)
        on = dict(enabled="on", listing="off")
        self.cfg_default = candidate.ToolSearchConfig.from_raw(dict(on))
        self.cfg_eager = candidate.ToolSearchConfig.from_raw({**on, "eager": ["mcp_reader"]})

    def names(self, result):
        return [c["function"]["name"] for c in result.tool_defs if "function" in c]

    def test_default_config_has_empty_eager(self):
        self.assertEqual(eager_of(self.cfg_default), frozenset())

    def test_default_behavior_unchanged(self):
        defs = [tool_def("core_x"), tool_def("mcp_reader"), tool_def("mcp_other")]
        baseline = candidate.assemble_tool_defs(defs, config=self.cfg_default)
        empty_eager = candidate.ToolSearchConfig.from_raw({"enabled": "on", "listing": "off", "eager": []})
        eager_run = candidate.assemble_tool_defs(defs, config=empty_eager)
        self.assertEqual(baseline.tool_defs, eager_run.tool_defs)  # empty eager == old behavior
        self.assertTrue(baseline.activated)
        self.assertNotIn("mcp_reader", self.names(baseline))

    def test_in_session_mcp_reader_promoted_schema_preserved(self):
        reader = tool_def("mcp_reader")
        defs = [tool_def("core_x"), reader, tool_def("mcp_other")]
        snap = [dict(d) for d in defs]
        res = candidate.assemble_tool_defs(defs, config=self.cfg_eager)
        self.assertIn("mcp_reader", self.names(res))
        self.assertIn(reader, res.tool_defs)          # schema verbatim
        self.assertNotIn("mcp_other", self.names(res))  # unrelated tool stays deferred
        self.assertEqual(defs, snap)                  # input list not mutated

    def test_out_of_session_and_wildcard_names_have_no_effect(self):
        wildcard_cfg = candidate.ToolSearchConfig.from_raw(
            {"enabled": "on", "listing": "off", "eager": ["mcp_read*"]})
        self.assertNotIn("mcp_read*", eager_of(wildcard_cfg))  # wildcard entry dropped, not stored
        res = candidate.assemble_tool_defs([tool_def("core_x"), tool_def("mcp_reader")],
                                           config=candidate.ToolSearchConfig.from_raw(
                                               {"enabled": "on", "listing": "off",
                                                "eager": ["mcp_read*", "ghost_tool"]}))
        self.assertNotIn("mcp_reader", self.names(res))  # prefix never expands
        self.assertNotIn("ghost_tool", self.names(res))  # never invented

    def test_malformed_eager_fails_closed(self):
        for bad in ("mcp_reader", 5, {"name": "mcp_reader"}, True):
            cfg = candidate.ToolSearchConfig.from_raw({"enabled": "on", "eager": bad})
            self.assertEqual(eager_of(cfg), frozenset())

    def test_invalid_list_entries_yield_empty_eager_set(self):
        # Non-string items are ignored, never coerced with str(); an all-invalid list is empty.
        bad_list = [None, 123, {}, True, ""]
        cfg = candidate.ToolSearchConfig.from_raw({"enabled": "on", "listing": "off",
                                                   "eager": bad_list})
        self.assertEqual(eager_of(cfg), frozenset())
        res = candidate.assemble_tool_defs([tool_def("core_x"), tool_def("mcp_reader")], config=cfg)
        self.assertNotIn("mcp_reader", self.names(res))  # nothing promoted from junk entries

    def test_valid_exact_strings_trimmed_whitespace(self):
        cfg = candidate.ToolSearchConfig.from_raw({"enabled": "on", "listing": "off",
                                                   "eager": ["  mcp_reader  ", "\tmcp_other\n"]})
        self.assertEqual(eager_of(cfg), frozenset({"mcp_reader", "mcp_other"}))
        res = candidate.assemble_tool_defs([tool_def("mcp_reader"), tool_def("mcp_other")], config=cfg)
        self.assertIn("mcp_reader", self.names(res))
        self.assertIn("mcp_other", self.names(res))

    def test_mixed_valid_invalid_list_keeps_only_valid_names(self):
        cfg = candidate.ToolSearchConfig.from_raw({"enabled": "on", "listing": "off",
                                                   "eager": [None, 123, "  mcp_reader ", {}, True, ""]})
        self.assertEqual(eager_of(cfg), frozenset({"mcp_reader"}))
        res = candidate.assemble_tool_defs([tool_def("mcp_reader"), tool_def("mcp_other")], config=cfg)
        self.assertIn("mcp_reader", self.names(res))
        self.assertNotIn("mcp_other", self.names(res))

    def test_bridge_names_not_resurrected_or_duplicated(self):
        bridge = candidate.BRIDGE_TOOL_NAMES
        defs = [tool_def(n) for n in bridge] + [tool_def("mcp_reader"), tool_def("mcp_other")]
        cfg = candidate.ToolSearchConfig.from_raw({"enabled": "on", "listing": "off",
                                                   "eager": list(bridge) + ["mcp_reader"]})
        res = candidate.assemble_tool_defs(defs, config=cfg)
        seen = self.names(res)
        for n in bridge:
            self.assertEqual(seen.count(n), 1)  # exactly one, from existing assembly
        self.assertEqual(len(seen), len(bridge) + 1)  # eager invented no extra entry

    def test_eager_overrides_defer_only_for_itself(self):
        cfg = candidate.ToolSearchConfig.from_raw({"enabled": "on", "listing": "off",
                                                   "defer": ["mcp_reader", "mcp_other"],
                                                   "eager": ["mcp_reader"]})
        res = candidate.assemble_tool_defs([tool_def("mcp_reader"), tool_def("mcp_other")], config=cfg)
        self.assertIn("mcp_reader", self.names(res))
        self.assertNotIn("mcp_other", self.names(res))

    def test_deferred_catalog_helper_respects_eager(self):
        defs = [tool_def("mcp_reader"), tool_def("mcp_other")]
        with mock.patch.object(candidate, "load_config_readonly", return_value=self.cfg_eager):
            helper = candidate._deferrable_in
            deferred_names = [c["function"]["name"] for c in helper(defs)]
        self.assertNotIn("mcp_reader", deferred_names)
        self.assertIn("mcp_other", deferred_names)


if __name__ == "__main__":
    unittest.main()
