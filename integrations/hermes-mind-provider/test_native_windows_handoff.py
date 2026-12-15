"""Hermes on Windows, two tools and one disposable ledger. No gateway or model."""
from dataclasses import asdict
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

if os.name != "nt" or not os.environ.get("MIND_TEST_PYTHON"):
    pytest.skip("Requires Windows Hermes and a separate MIND_TEST_PYTHON reader", allow_module_level=True)

from test_provider import ACL, MIND, call, canonical, fixture, loaded, scope
from onoes_mind.context_enrollment import enroll_context_reader
from onoes_mind.context_host import WindowsReaderCustody
from onoes_mind.project_tool_grant import ReviewedProjectToolGrant
from onoes_mind import agent_context
from onoes_mind.agent_handoff import revise_handoff
from onoes_mind.recall_binding import RecallBinding

SERVER = "onoes-mind-mesh"
TOOL = "mcp__onoes_mind_mesh__read_project_context"


def shared_reader(writer, profile, tmp_path):
    reader_dir, launcher_dir = tmp_path / "reader", tmp_path / "launcher"
    reader_dir.mkdir()
    launcher_dir.mkdir()
    script = tmp_path / "reader-acl.ps1"
    script.write_text(ACL, encoding="utf-8")
    paths = ",".join("'" + str(p).replace("'", "''") + "'" for p in (reader_dir, launcher_dir))
    subprocess.run([shutil.which("pwsh") or "powershell", "-NoProfile", "-NonInteractive", "-Command",
                    "& '" + str(script).replace("'", "''") + "' -Paths @(" + paths + ")"],
                   check=True, timeout=30, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    store = RecallBinding(**profile["body"]["store_binding"])
    binding = agent_context.AgentContextBinding(store, "context-echo", "fixture-one")
    custody = WindowsReaderCustody(reader_dir, binding)
    enroll_context_reader(writer, binding, operator_token="synthetic-operator", save_new_token=custody.save_new)
    reader = reader_dir / "reader.json"
    reader.write_bytes(canonical({"schema":"onoes-mind/project-host/v1", "binding":asdict(binding),
        "channel":"relay", "tool_review_ref":"fixture:echo-shared-only"}))
    grant = ReviewedProjectToolGrant(reader_dir / "active-tool-grant.json", binding, "fixture:echo-shared-only")
    grant.path.write_bytes(grant.document())
    entry = MIND / "scripts/context_reader_stdio.py"
    spec = importlib.util.spec_from_file_location("shared_reader_entry", entry)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pins = module.source_pins()
    child = Path(os.environ["MIND_TEST_PYTHON"]).resolve(strict=True)
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    pins.pop(str(Path(sys.executable).resolve()))
    pins[str(child)] = digest(child)
    launcher = launcher_dir / "launch.json"
    launcher.write_bytes(canonical({"schema":"onoes-mind-project-mcp/v1", "mind_source":str(MIND),
        "source_hashes":pins, "reader_profile":str(reader), "reader_profile_sha256":digest(reader),
        "review_ref":"fixture:reader-only"}))
    return grant, [str(child), "-I", "-B", str(entry), "--profile", str(launcher), "--sha256", digest(launcher)]


def test_hermes_discovery_and_independent_memory_routes(fixture, tmp_path, monkeypatch):
    writer, _, profiles = fixture
    profile = profiles["echo"]
    grant, command = shared_reader(writer, profile, tmp_path)
    home = profile["home"]
    monkeypatch.setenv("HERMES_HOME", str(home))
    profile["body"]["shared_project_tool"] = TOOL
    profile["path"].write_bytes(canonical(profile["body"]))
    config = profile["config"]
    config["memory"]["onoes_mind"]["profile_sha256"] = hashlib.sha256(profile["path"].read_bytes()).hexdigest()
    config["mcp_servers"] = {SERVER: {"command":command[0], "args":command[1:]}}
    (home / "config.yaml").write_bytes(canonical(config))
    doc = {"schema":"onoes-handoff/v1", "handoff_id":"nims/fixture-one/current-build",
           "project_id":"fixture-one", "author":"nims", "revision":1,
           "next_action":"Inspect sharedharbor", "completed":["Prior test. " * 175]}
    initial = writer.remember("synthetic-operator", {
        "event_id":"native-handoff", "kind":"project_fact", "project_id":doc["project_id"],
        "requested_visibility":"shared", "claim":json.dumps(doc), "source_class":"agent_handoff",
        "evidence_refs":[{"type":"agent_handoff","ref":"handoff:" + doc["handoff_id"] + "@1",
                          "content_hash":"a" * 64}]})
    with scope(home):
        from inspect import signature
        from mcp import ClientSession
        assert "input_responses" in signature(ClientSession.call_tool).parameters, (
            "Run this test with Hermes's own MCP client, not the Mind reader runtime")
        from tools.mcp_tool_discovery import discover_mcp_tools, shutdown_all_managers
        from tools.registry import registry
        provider, manager = loaded(profile)
        try:
            assert TOOL in provider.system_prompt_block()
            assert manager.prefetch_all("sharedharbor") == ""
            assert call(manager, "remember", event_id="private-only", text=(
                "fixture " + "spacer " * 600 + "fixture privateharbor 0.19 mm"))["ok"]
            assert TOOL in discover_mcp_tools(allowed_mcp_names=[SERVER])
            tool, = registry.get_definitions({TOOL})
            fields = tool["function"]["parameters"]["properties"]
            supports_brief = hasattr(agent_context, "BRIEF_SCHEMA")
            expected = {"query", "limit", "max_bytes"}
            if supports_brief:
                expected.add("handoff_brief")
            if hasattr(agent_context, "PREVIEW_SCHEMA"):
                expected.update({"keyword_preview", "expand_record_id"})
            assert set(fields) == expected

            def dispatch(**args):
                reply = json.loads(registry.dispatch(TOOL, args))
                if "error" in reply:
                    return reply
                return json.loads(reply["result"])

            query = doc["handoff_id"]
            assert dispatch(query="privateharbor")["records"] == []
            assert call(manager, "recall", query="sharedharbor")["result"]["records"] == []
            before, = dispatch(query=query)["records"]
            assert before["record_id"] == initial["record_id"] and json.loads(before["claim"]) == doc
            if "keyword_preview" in expected:
                short = dispatch(query="sharedharbor", keyword_preview=True, max_bytes=1024)
                assert len(canonical(short)) <= 1024 and short["schema"] == "onoes-mind/project-preview/v1"
                hit, = short["records"]
                assert "sharedharbor" in hit["excerpt"] and "claim" not in hit
                assert hit["provenance"] == before["provenance"]
                assert dispatch(query="sharedharbor", expand_record_id=hit["record_id"])["records"] == [before]
                assert dispatch(query="privateharbor", keyword_preview=True)["records"] == []
            if supports_brief:
                compact = dispatch(query=query, handoff_brief=True)
                assert compact["schema"] == "onoes-mind/handoff-brief/v1"
                short, = compact["records"]
                assert short["next_action"] == doc["next_action"] and short["author"] == doc["author"]
                assert short["provenance"] == before["provenance"] and "claim" not in short
                assert len(canonical(short)) < len(canonical(before))
            else:
                assert "error" in dispatch(query=query, handoff_brief=True)
            current = {**doc, "revision":2, "next_action":"Check newharbor"}
            revise_handoff(writer, operator_token="synthetic-operator", record_id=initial["record_id"],
                           expected_revision_id=before["revision_id"], event_id="native-revision",
                           document=current, review_ref="fixture:revision")
            options = {"handoff_brief":True} if supports_brief else {}
            updated, = dispatch(query=query, **options)["records"]
            assert updated["revision_id"] != before["revision_id"]
            if "keyword_preview" in expected:
                assert dispatch(query="sharedharbor", expand_record_id=before["record_id"])["records"] == []
                fresh, = dispatch(query="newharbor", keyword_preview=True)["records"]
                assert fresh["revision_id"] == updated["revision_id"]
            expanded, = dispatch(query=query)["records"]
            assert json.loads(expanded["claim"]) == current
            assert expanded["revision_id"] == updated["revision_id"]
            action = updated if supports_brief else json.loads(updated["claim"])
            assert action["next_action"] == current["next_action"] and action["revision"] == 2
            assert "handoff:" + query + "@2" in {r["ref"] for r in updated["provenance"]}
            grant.path.unlink()
            assert "error" in dispatch(query=query, **options)
            grant.path.write_bytes(grant.document())
            assert dispatch(query=query, **options)["records"] == [updated]
            private_row, = call(manager, "recall", query="fixture privateharbor")["result"]["records"]
            assert "fixture privateharbor 0.19 mm" in private_row["claim"]
            assert len(private_row["claim"]) <= 280
            assert manager.prefetch_all("privateharbor") == ""
        finally:
            shutdown_all_managers(timeout=15)
            manager.shutdown_all()
