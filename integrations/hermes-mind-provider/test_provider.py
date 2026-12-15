"""Native disposable acceptance through the installed Hermes plugin/manager seams.

Run with MIND_SOURCE and HERMES_SOURCE pointing to reviewed source checkouts.
No real profile, model, native memory, or live ledger is opened.
"""
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys

import pytest

MIND = Path(os.environ["MIND_SOURCE"]).resolve()
HERMES = Path(os.environ["HERMES_SOURCE"]).resolve()
sys.path[:0] = [str(MIND),str(HERMES)]
from onoes_mind import Ledger
from onoes_mind.agent_home import AgentHome, AgentHomeBinding, WindowsAgentHomeCustody, enroll_agent_home
from onoes_mind.agent_home_http import AgentHomeServer
from onoes_mind.recall_binding import RecallBinding, prepare_store_identity, prepare_mesh_principal
from hermes_constants import set_hermes_home_override, reset_hermes_home_override
from plugins.memory import load_memory_provider
from agent.memory_manager import MemoryManager

PLUGIN = Path(__file__).parent/"onoes_mind_provider"
ACL = r'''param([string[]]$Paths)
$ErrorActionPreference='Stop'
foreach($Path in $Paths){
$acl=[Security.AccessControl.DirectorySecurity]::new()
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
$acl.SetOwner($sid);$acl.SetAccessRuleProtection($true,$false)
foreach($identity in @($sid,[Security.Principal.SecurityIdentifier]::new('S-1-5-18'),[Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))){
$rule=[Security.AccessControl.FileSystemAccessRule]::new($identity,[Security.AccessControl.FileSystemRights]::FullControl,([Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit),[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow)
$acl.AddAccessRule($rule)}
Set-Acl -LiteralPath $Path -AclObject $acl}
'''


def canonical(value):return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()


@contextmanager
def scope(home):
    token = set_hermes_home_override(home)
    try:yield
    finally:reset_hermes_home_override(token)


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    with temporary_homes(tmp_path_factory) as homes:
        yield homes


@contextmanager
def temporary_homes(tmp_path_factory):
    root = tmp_path_factory.mktemp("native-provider").resolve()
    (root/"store").mkdir()
    database = root/"store/synthetic.sqlite"
    writer = Ledger(database,environment_id="synthetic-provider",
                    audit_key=secrets.token_bytes(32),deletion_key=secrets.token_bytes(32))
    writer.create_principal("operator");writer.issue_credential("operator","synthetic-operator")
    store_id = prepare_store_identity(writer,environment="synthetic-provider",authority_ref="fixture:owner")
    prepare_mesh_principal(writer,scope_id="project/onoes-mind/shared")
    info = database.stat()
    store = RecallBinding(str(database),store_id,"synthetic-provider","fixture:owner",
        "project/onoes-mind/shared",info.st_dev,info.st_ino,"fixture:custody","fixture:revoke","fixture:review")
    profiles = {}
    private = []
    for actor in ("nims","deep","echo"):
        home = root/actor;home.mkdir()
        for name in ("custody","intents","review"):
            path = home/name;path.mkdir();private.append(path)
        shutil.copytree(PLUGIN,home/"plugins/onoes_mind")
        profiles[actor] = {"home":home}
    # Private ACLs apply only to disposable test directories.
    script = root/"fixture-acl.ps1"
    script.write_text(ACL,encoding="utf-8")
    command = "& '"+str(script).replace("'","''")+"' -Paths @("+",".join("'"+str(p).replace("'","''")+"'" for p in private)+")"
    subprocess.run([shutil.which("pwsh") or shutil.which("powershell"),"-NoProfile","-NonInteractive","-Command",command],
                   check=True,timeout=30,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    homes = []
    pins = {p.relative_to(MIND).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for pattern in ("*.py","*.ps1","*.mjs","migrations/*.sql") for p in (MIND/"onoes_mind").glob(pattern)}
    for actor,profile in profiles.items():
        home = profile["home"];binding = AgentHomeBinding(store,actor)
        custody = WindowsAgentHomeCustody(home/"custody",binding)
        enroll_agent_home(writer,binding,operator_token="synthetic-operator",save_new_token=custody.save_new)
        profile.update(binding=binding,custody=custody)
        homes.append(AgentHome(writer,binding))
    server = AgentHomeServer(homes);server.start()
    for actor,profile in profiles.items():
        home = profile["home"]
        body = {"schema":"onoes-mind-hermes-provider/v1","hermes_home":str(home),"agent_id":actor,
            "mind_source":str(MIND),"source_hashes":pins,"store_binding":asdict(store),
            "credential_directory":str(home/"custody"),"journal_directory":str(home/"intents"),
            "home_endpoint":server.base_url,"review_ref":"fixture:review","max_context_bytes":8192,
            "shared_project_tool":None}
        path = home/"review/provider.json";path.write_bytes(canonical(body))
        config = {"memory":{"provider":"onoes_mind","memory_enabled":False,"user_profile_enabled":False,
            "onoes_mind":{"profile_path":str(path),"profile_sha256":hashlib.sha256(path.read_bytes()).hexdigest()}}}
        (home/"config.yaml").write_bytes(canonical(config))
        profile.update(body=body,config=config,path=path)
    try:yield writer,server,profiles
    finally:server.close();writer.close()


def loaded(profile, *, context="primary"):
    provider = load_memory_provider("onoes_mind",register_skills=False)
    if provider is not None and not provider.is_available():
        sys.modules[provider.__module__].load_profile()
    assert provider is not None and provider.is_available()
    manager = MemoryManager()
    manager.add_provider(provider)
    manager.initialize_all(session_id="fixture",hermes_home=str(profile["home"]),agent_context=context)
    return provider,manager


def call(manager,action,**kwargs):
    return json.loads(manager.handle_tool_call("onoes_memory",{"action":action,**kwargs}))


def test_memory_schema_survives_hermes_transports(fixture):
    from agent.memory_manager import normalize_tool_schema
    from agent.transports.anthropic import AnthropicTransport
    from agent.transports.bedrock import BedrockTransport
    from agent.transports.chat_completions import ChatCompletionsTransport
    from agent.transports.codex import ResponsesApiTransport

    profile = fixture[2]["nims"]
    with scope(profile["home"]):
        provider, manager = loaded(profile)
        try:
            tool, = manager.get_all_tool_schemas()
            assert tool == provider.get_tool_schemas()[0]
            wrapped = {"type": "function", "function": tool}
            assert normalize_tool_schema(wrapped) == tool
            params = tool["parameters"]
            assert set(params) == {"type", "properties", "additionalProperties", "required"}
            for transport, path in (
                (ChatCompletionsTransport, ("function", "parameters")),
                (ResponsesApiTransport, ("parameters",)),
                (AnthropicTransport, ("input_schema",)),
                (BedrockTransport, ("toolSpec", "inputSchema", "json")),
            ):
                # Exercise both the conversion seam and the actual request builder.
                # No client, model selection or network request is needed.
                adapter = transport()
                converted, = adapter.convert_tools(json.loads(json.dumps([wrapped])))
                request = adapter.build_kwargs(
                    "offline-fixture", [{"role":"user", "content":"schema check"}],
                    json.loads(json.dumps([wrapped])))
                outgoing, = request.get("toolConfig", request)["tools"]
                for definition in (converted, outgoing):
                    wire = json.loads(json.dumps(definition, allow_nan=False))
                    for key in path:
                        wire = wire[key]
                    assert wire == params, transport.__name__
        finally:
            manager.shutdown_all()


def test_runtime_action_contract_before_any_io(fixture, monkeypatch):
    # PortableOnoesMindProvider delegates to AgentHomeSession, which uses this validator.
    from onoes_mind.agent_home_tool import validate
    writer, _, profiles = fixture
    profile = profiles["nims"]
    with scope(profile["home"]):
        provider, manager = loaded(profile)
        try:
            before = writer.db.total_changes

            def unexpected(*args, **kwargs):
                pytest.fail("invalid arguments reached the journal or transport")

            monkeypatch.setattr(provider._journal, "hold", unexpected)
            monkeypatch.setattr(provider._client, "call", unexpected)

            def reject(args):
                with pytest.raises(ValueError):
                    validate(args)
                with pytest.raises(ValueError):
                    provider._validated(args)
                result = json.loads(provider.handle_tool_call("onoes_memory", args))
                assert result == {"ok": False, "code": "invalid_or_unavailable_profile_request"}

            fields = dict(query="coffee", kind="profile", match_mode="any", limit=5,
                          max_bytes=4096, text="note", event_id="evt-1", record_id="rec-9",
                          expected_revision_id=3)
            edit = {"event_id", "record_id", "expected_revision_id"}
            rules = {
                "recall": (set(), {"query", "kind", "match_mode", "limit", "max_bytes"}),
                "remember": ({"event_id", "text"}, {"kind"}),
                "correct": (edit | {"text"}, set()),
                "forget": (edit, set()),
                "pending": (set(), set()),
                "reconcile": ({"event_id"}, set()),
            }
            for action, (required, optional) in rules.items():
                minimal = {"action":action, **{k:fields[k] for k in required}}
                full = {**minimal, **{k:fields[k] for k in optional}}
                for valid in (minimal, full):
                    assert validate(valid) == provider._validated(valid)
                for key in minimal:
                    reject({k:v for k,v in minimal.items() if k != key})
                for key in fields.keys() - required - optional:
                    reject({**full, key:fields[key]})
                reject({**full, "unknown":True})

            write = dict(action="remember", event_id="evt-1", text="note")
            reject({**write, **{k:fields[k] for k in ("record_id","expected_revision_id","limit","max_bytes")}})
            for kind in ("all", "unknown"):
                reject({**write, "kind":kind})
            for key, value in (("limit", True), ("limit", 21), ("max_bytes", 1023),
                               ("max_bytes", 16385), ("query", " "), ("query", "x"*513),
                               ("match_mode", "sometimes")):
                reject({"action":"recall", key:value})
            reject({**write, "text":"sk-" + "x"*48})  # synthetic secret shape
            reject({"action":"recall","match_mode":"any"})
            reject({**write, "expand_record_id":"abc"})
            for invalid in (None,False,""," spaced ","a"*129):
                assert not call(manager,"recall",expand_record_id=invalid)["ok"]
            for valid in ({"action":"recall","match_mode":"all"}, {"action":"recall","kind":"all"}):
                assert validate(valid) == provider._validated(valid)
            for action in ("purge", "remember ", None, [], 0):
                reject({"action":action})
            for value in ("", " ", "x"*129, True):
                reject({**write, "event_id":value})
                reject({"action":"forget", "event_id":"evt-2", "record_id":value,
                        "expected_revision_id":1})
            for value in (0, -1, True, 1.5, "1", 9007199254740992):
                reject({"action":"correct", "event_id":"evt-3", "record_id":"rec-1",
                        "expected_revision_id":value, "text":"new"})
            assert writer.db.total_changes == before
        finally:
            manager.shutdown_all()


def test_real_loader_manager_selected_fact_correction_forget_and_no_transcript_ingestion(fixture):
    writer,server,profiles = fixture
    with scope(profiles["nims"]["home"]):
        provider,manager = loaded(profiles["nims"])
        assert manager.has_tool("onoes_memory")
        assert [s["name"] for s in manager.get_all_tool_schemas()] == ["onoes_memory"]
        saved = call(manager,"remember",event_id="initial",text="Lighthouse oldmarker",kind="profile")
        assert saved["ok"] and saved["receipt"]["durable"]
        context = manager.prefetch_all("lighthouse")
        assert context == "" and provider.recall_status() is None
        row, = call(manager,"recall",query="lighthouse")["result"]["records"]
        assert call(manager,"correct",event_id="updated",record_id=row["record_id"],
            expected_revision_id=row["revision_id"],text="Lighthouse newmarker")["ok"]
        context = json.dumps(call(manager,"recall",query="lighthouse")["result"]["records"])
        assert "newmarker" in context and "oldmarker" not in context
        row, = call(manager,"recall",query="lighthouse")["result"]["records"]
        assert call(manager,"forget",event_id="forgotten",record_id=row["record_id"],
            expected_revision_id=row["revision_id"])["ok"]
        assert call(manager,"recall",query="lighthouse")["result"]["records"] == []
        before = writer.db.total_changes
        provider.sync_turn("raw transcript unselected", "agent answer unselected",session_id="fixture")
        assert writer.db.total_changes == before
        # Acknowledged intents retain receipts and hashes, never plaintext payloads.
        for path in (profiles["nims"]["home"]/"intents").glob("*.ack.dpapi"):
            value = provider._journal._read(path)
            assert "payload" not in value and "marker" not in path.read_bytes().decode(errors="ignore")
        manager.shutdown_all()


def test_distinct_profiles_do_not_share_provider_or_private_context(fixture):
    _,_,profiles = fixture
    with scope(profiles["deep"]["home"]):
        deep,dm = loaded(profiles["deep"])
        assert call(dm,"remember",event_id="deep-only",text="Deepprivate telescope")["ok"]
    with scope(profiles["nims"]["home"]):
        nims,nm = loaded(profiles["nims"])
        assert nims is not deep
        assert call(nm,"recall",query="deepprivate")["result"]["records"] == []
        assert not json.loads(deep.handle_tool_call("onoes_memory",{"action":"recall"}))["ok"]
    with scope(profiles["deep"]["home"]):dm.shutdown_all()
    with scope(profiles["nims"]["home"]):nm.shutdown_all()


def test_uncertain_commit_survives_new_instance_and_reconciles_once(fixture,monkeypatch):
    writer,server,profiles = fixture
    profile = profiles["nims"]
    handler = server._server.RequestHandlerClass;original = handler.reply
    sends = []
    def lose(self,status,value):
        if status == 200 and self.path == "/v1/home/remember":
            sends.append(True);self.close_connection=True
            self.connection.shutdown(socket.SHUT_RDWR);self.connection.close()
        else:original(self,status,value)
    with scope(profile["home"]):
        provider,manager = loaded(profile)
        monkeypatch.setattr(handler,"reply",lose)
        text = "Longprivate " + "x"*7600
        result = call(manager,"remember",event_id="lost-reply",text=text)
        assert result["code"] == "outcome_unconfirmed" and len(sends) == 1
        assert not call(manager,"remember",event_id="new-event",text="do not resend")["ok"]
        assert len(sends) == 1
        pending, = call(manager,"pending")["pending"]
        assert pending["event_id"] == "lost-reply" and "payload" not in pending
        assert all(b"Longprivate" not in p.read_bytes() for p in (profile["home"]/"intents").glob("*.dpapi"))
        manager.shutdown_all()
        monkeypatch.setattr(handler,"reply",original)
        recovered,recovered_manager = loaded(profile)
        assert recovered is not provider
        assert len(call(recovered_manager,"pending")["pending"]) == 1
        before = writer.db.total_changes
        result = call(recovered_manager,"reconcile",event_id="lost-reply")
        assert result["ok"] and writer.db.total_changes == before
        assert call(recovered_manager,"pending")["pending"] == []
        assert len(call(recovered_manager,"recall",query="Longprivate",max_bytes=16384)["result"]["records"]) == 1
        assert "payload" not in recovered._journal.read("lost-reply")
        recovered_manager.shutdown_all()


@pytest.mark.parametrize("context",["subagent","cron","flush"])
def test_background_context_cannot_write(fixture,context):
    writer,_,profiles = fixture
    with scope(profiles["nims"]["home"]):
        provider,manager = loaded(profiles["nims"],context=context)
        before = writer.db.total_changes
        assert not call(manager,"remember",event_id="background-"+context,text="not authorized")["ok"]
        assert provider.prefetch("anything") == "" and writer.db.total_changes == before
        manager.shutdown_all()


def test_credentials_are_rejected_before_journaling(fixture):
    writer,_,profiles = fixture
    with scope(profiles["nims"]["home"]):
        provider,manager = loaded(profiles["nims"])
        before = writer.db.total_changes
        # Direct provider path: Hermes itself may redact credential-like input.
        result = json.loads(provider.handle_tool_call("onoes_memory",{"action":"remember",
            "event_id":"secret-refused","text":profiles["nims"]["custody"].read()}))
        assert not result["ok"] and provider._journal.read("secret-refused") is None
        assert writer.db.total_changes == before
        manager.shutdown_all()


def test_profile_edit_revokes_existing_instance_and_native_flags_prevent_fallback(fixture):
    writer,_,profiles = fixture
    profile = profiles["nims"];config_path = profile["home"]/"config.yaml"
    original = config_path.read_bytes()
    with scope(profile["home"]):
        provider,manager = loaded(profile)
        try:
            changed = json.loads(original);changed["memory"]["memory_enabled"] = True
            config_path.write_bytes(canonical(changed))
            before = writer.db.total_changes
            assert not provider.is_available()
            assert not call(manager,"remember",event_id="native-flag",text="not written")["ok"]
            assert provider.prefetch("longprivate") == "" and not call(manager,"recall",query="longprivate")["ok"] and writer.db.total_changes == before
        finally:config_path.write_bytes(original);manager.shutdown_all()


def test_kernel_lock_and_encrypted_segment_tampering_are_refused(fixture):
    _,_,profiles = fixture
    with scope(profiles["nims"]["home"]):
        provider,manager = loaded(profiles["nims"])
        second,other = loaded(profiles["nims"])
        with provider._journal.hold():
            assert not call(other,"remember",event_id="locked",text="not sent")["ok"]
        assert second._journal.read("locked") is None
        raw = canonical({"message":"z"*4000})
        sealed = provider._journal._sealed(raw)
        assert provider._journal._opened(sealed) == raw
        envelope = json.loads(sealed);envelope["chunks"].reverse()
        with pytest.raises(Exception):provider._journal._opened(canonical(envelope))
        manager.shutdown_all();other.shutdown_all()


def test_replay_divergent_event_and_definite_refusal_do_not_create_extra_writes(fixture):
    writer,_,profiles = fixture
    with scope(profiles["deep"]["home"]):
        provider,manager = loaded(profiles["deep"])
        first = call(manager,"remember",event_id="stable-event",text="Stable selected fact")
        assert first["ok"]
        before = writer.db.total_changes
        assert call(manager,"remember",event_id="stable-event",text="Stable selected fact") == first
        assert not call(manager,"remember",event_id="stable-event",text="Divergent replacement")["ok"]
        assert writer.db.total_changes == before
        row, = call(manager,"recall",query="Stable selected")["result"]["records"]
        refused = call(manager,"correct",event_id="stale-edit",record_id=row["record_id"],
            expected_revision_id=row["revision_id"]+1,text="Must be refused")
        assert not refused["ok"] and refused["outcome_uncertain"] is False
        assert call(manager,"pending")["pending"] == []
        assert call(manager,"remember",event_id="after-refusal",text="Separate selected fact")["ok"]
        assert provider._sdk["ledger"].Ledger is not Ledger
        manager.shutdown_all()


def test_changed_profile_pin_or_source_pins_refuse_before_writing(fixture):
    writer,_,profiles = fixture
    profile = profiles["deep"];path = profile["path"];config_path=profile["home"]/"config.yaml"
    original,config_original = path.read_bytes(),config_path.read_bytes()
    with scope(profile["home"]):
        provider,manager = loaded(profile)
        try:
            body = json.loads(original);body["review_ref"]="unreviewed-change"
            path.write_bytes(canonical(body))
            before=writer.db.total_changes
            assert not provider.is_available()
            assert not call(manager,"remember",event_id="pin-changed",text="Must not be sent")["ok"]
            body=json.loads(original)
            key=next(iter(body["source_hashes"]));body["source_hashes"][key]="0"*64
            path.write_bytes(canonical(body))
            config=json.loads(config_original)
            config["memory"]["onoes_mind"]["profile_sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
            config_path.write_bytes(canonical(config))
            assert not provider.is_available()
            assert not call(manager,"remember",event_id="source-changed",text="Must not be sent")["ok"]
            assert writer.db.total_changes == before
        finally:
            path.write_bytes(original);config_path.write_bytes(config_original);manager.shutdown_all()


@pytest.mark.parametrize("field",["agent_id","scope_id","database_path"])
def test_callers_cannot_select_another_home_or_store(fixture,field):
    writer,_,profiles=fixture
    with scope(profiles["nims"]["home"]):
        _,manager=loaded(profiles["nims"])
        before=writer.db.total_changes
        assert not call(manager,"remember",event_id="foreign-"+field,text="Must not be sent",**{field:"other"})["ok"]
        assert writer.db.total_changes == before
        manager.shutdown_all()


def test_ordinary_turns_do_not_read_private_data_or_require_the_service(fixture, monkeypatch):
    _,_,profiles=fixture
    with scope(profiles["nims"]["home"]):
        provider,manager=loaded(profiles["nims"])
        try:
            attempts = []
            def blocked(*args, **kwargs):
                attempts.append(args)
                raise OSError("offline")
            monkeypatch.setattr(provider._client, "call", blocked)
            for query in ("Build the next step", "Build the next step", "Remember the GPU covers?"):
                assert manager.prefetch_all(query) == ""
                assert manager.describe_recall() == ""
            assert attempts == []
            prompt = manager.build_system_prompt()
            assert "only when" in prompt and "before reporting progress or state the blocker" in prompt
            assert "oldmarker" not in prompt and "onoes-mind-context/v1" not in prompt
            assert manager.has_tool("onoes_memory")
            assert not call(manager,"recall",query="covers")["ok"]
            assert len(attempts) == 1
            assert manager.prefetch_all("Continue") == ""
            assert len(attempts) == 1
        finally:manager.shutdown_all()


def test_explicit_keyword_recall_and_current_edits(fixture):
    _,_,profiles=fixture
    with scope(profiles["nims"]["home"]):
        provider,manager=loaded(profiles["nims"])
        try:
            saved=call(manager,"remember",event_id="natural-cover",text="GPU covers use removable armor around a black frame. Fit oldmarker.")
            assert saved["ok"]
            question="Hey Echo, what did Eddie want for the GPU covers?"
            assert manager.prefetch_all(question) == ""
            row,=call(manager,"recall",query="gpu covers")["result"]["records"]
            assert row["excerpt"] and "oldmarker" not in row["claim"]
            full,=call(manager,"recall",query="gpu covers",expand_record_id=row["record_id"])["result"]["records"]
            assert "oldmarker" in full["claim"] and full["revision_id"]==row["revision_id"]
            assert call(manager,"correct",event_id="natural-cover-corrected",record_id=row["record_id"],
                expected_revision_id=row["revision_id"],text="GPU covers use removable armor around a black frame. Fit newmarker.")["ok"]
            context=json.dumps(call(manager,"recall",query="gpu covers",expand_record_id=row["record_id"])["result"]["records"])
            assert "newmarker" in context and "oldmarker" not in context
            assert call(manager,"recall",query="covers absentword")["result"]["records"] == []
            row,=call(manager,"recall",query="covers absentword",match_mode="any")["result"]["records"]
            assert call(manager,"forget",event_id="natural-cover-forgotten",record_id=row["record_id"],
                expected_revision_id=row["revision_id"])["ok"]
            assert call(manager,"recall",query="gpu covers")["result"]["records"] == []
        finally:manager.shutdown_all()


def expanded_profile(manager):
    preview = call(manager, "recall", kind="profile")["result"]["records"]
    assert preview
    rows = []
    for summary in preview:
        row, = call(manager, "recall", kind="profile",
                    expand_record_id=summary["record_id"])["result"]["records"]
        assert row["record_id"] == summary["record_id"] and not row.get("excerpt")
        rows.append(row)
    return json.dumps(rows)


def test_imported_curated_context_comes_from_mind_after_native_files_retire(fixture):
    from onoes_mind.curated_home_import import prepare_curated_import,import_curated_home
    writer,server,profiles=fixture
    profile=profiles["nims"];native=profile["home"]/"memories";native.mkdir(exist_ok=True)
    files={"MEMORY.md":"Saved fact: removable armor stays on a black frame.",
           "USER.md":"Saved preference: concise handoff summaries."}
    for name,text in files.items():(native/name).write_text(text,encoding="utf-8")
    hashes={name:hashlib.sha256((native/name).read_bytes()).hexdigest() for name in files}
    prepared=prepare_curated_import(profile["binding"],hermes_home=profile["home"],expected_sha256=hashes)
    with server._lock:
        receipt=import_curated_home(writer,profile["binding"],operator_token="synthetic-operator",
            home_token=profile["custody"].read(),prepared=prepared)
    assert receipt["durable"]
    # Only these disposable test files move. The provider must read canonical
    # context, without any native-file fallback or second import path.
    for name in files:(native/name).rename(native/(name+".retired"))
    with scope(profile["home"]):
        for iteration in range(2):
            _,manager=loaded(profile)
            try:
                context=expanded_profile(manager)
                assert all(text in context for text in files.values())
                assert "hermes-curated-bootstrap:nims:v1" in context
                assert not call(manager,"import")["ok"]
            finally:manager.shutdown_all()
        _,manager=loaded(profile)
        try:
            row,=call(manager,"recall",query="concise handoff")["result"]["records"]
            assert call(manager,"correct",event_id="curated-current-edit",record_id=row["record_id"],
                expected_revision_id=row["revision_id"],text="Current preference: clear short summaries.")["ok"]
            context=expanded_profile(manager)
            assert "Current preference: clear short summaries." in context
            assert "removable armor stays on a black frame" not in context
        finally:manager.shutdown_all()


def test_tight_budget_keeps_rank_and_never_discards_source_details(fixture,monkeypatch):
    _,_,profiles = fixture
    with scope(profiles["echo"]["home"]):
        provider,manager = loaded(profiles["echo"])
        try:
            # Build a valid received snapshot, then exercise the formatting
            # boundary with long escaped references and no additional reads.
            assert call(manager,"remember",event_id="fit-marker",text="fitmarker 0.33 mm")["ok"]
            snapshot = provider._client.call("recall",{"query":"fitmarker","brief":True})
            first, = snapshot["records"]
            second = {**first, "record_id":"rec_second", "provenance":[{"ref":"<link>" * 55}]}
            snapshot["records"].append(second)
            before = canonical(snapshot)
            calls = []
            def capture(*args):
                calls.append(args)
                return snapshot
            monkeypatch.setattr(provider._client,"call",capture)
            result = call(manager,"recall",query="fitmarker",max_bytes=1536)["result"]
            assert result["truncated"] and len(calls) == 1
            row, = result["records"]
            assert row["record_id"] == first["record_id"] and row["provenance"] == first["provenance"]
            assert canonical(snapshot) == before
            snapshot["records"] = [second]
            assert call(manager,"recall",query="fitmarker",max_bytes=1024) == {
                "ok":False,"code":"preview_exceeds_budget"}
            assert len(calls) == 2
        finally:
            manager.shutdown_all()


def test_final_tool_budget_counts_escaping_and_never_clips_an_expansion(fixture,monkeypatch):
    _,_,profiles = fixture
    with scope(profiles["echo"]["home"]):
        provider,manager = loaded(profiles["echo"])
        try:
            originals = {}
            for i in range(3):
                text = "<row>v</row> " * 12 + f"pinwidth fit 0.2{i} mm " + "<row>v</row> " * 12
                saved = call(manager,"remember",event_id=f"escaped-note-{i}",text=text)
                originals[saved["receipt"]["record_id"]] = text
            sent = []
            real = provider._client.call
            def trace(action,payload):
                sent.append(dict(payload))
                return real(action,payload)
            monkeypatch.setattr(provider._client,"call",trace)
            def read(**options):
                count = len(sent)
                raw = manager.handle_tool_call("onoes_memory",dict(action="recall",query="pinwidth",**options))
                assert len(sent) == count+1
                assert "<" not in raw and ">" not in raw
                if "max_bytes" in options:
                    assert len(raw.encode("utf-8")) <= options["max_bytes"]
                return json.loads(raw)
            original = read()["result"]["records"]
            assert len(original) == 3
            for budget in (1024,1536,2048,4096):
                result = read(max_bytes=budget)["result"]
                assert result["truncated"] and result["source_snapshot_id"]
                assert result["records"]
                for row,expected in zip(result["records"],original):
                    for name in ("record_id","revision_id","provenance"):
                        assert row[name] == expected[name]
                    assert row["excerpt"] and "pinwidth fit 0.2" in row["claim"]
                    assert row["claim"].strip("\u2026") in originals[row["record_id"]]
            selected = original[0]["record_id"]
            error = read(max_bytes=1024,expand_record_id=selected)
            assert error == {"ok":False,"code":"record_exceeds_budget"}
            assert sent[-1] == {"query":"pinwidth","max_bytes":1024,"expand_record_id":selected,"limit":3}
            full, = read(max_bytes=4096,expand_record_id=selected)["result"]["records"]
            assert full["claim"] == originals[selected] and "excerpt" not in full
        finally:
            manager.shutdown_all()


def test_bounded_query_uses_one_authorized_passage_and_expands_only_current_hits(fixture,monkeypatch):
    _,_,profiles = fixture
    with scope(profiles["echo"]["home"]):
        provider,manager = loaded(profiles["echo"])
        try:
            text = "irrelevant background " * 240 + "\nAspen hinge gap 0.21 mm.\nUnrelated footer."
            saved = call(manager,"remember",event_id="bounded-hinge",text=text)
            rid = saved["receipt"]["record_id"]
            calls = []
            real = provider._client.call
            def traced(action, payload):
                calls.append((action,dict(payload)))
                return real(action,payload)
            monkeypatch.setattr(provider._client,"call",traced)
            args = dict(query="aspen hinge",max_bytes=1024,limit=5,kind="memory")
            result = call(manager,"recall",**args)["result"]
            assert len(result["records"]) == 1
            hit, = result["records"]
            assert hit["claim"] == "Aspen hinge gap 0.21 mm."
            assert hit["record_id"] == rid and hit["excerpt"] is True and hit["provenance"]
            assert result["truncated"] and result["source_snapshot_id"]
            assert calls == [("recall",dict(args,brief=True,limit=3))]
            # Repeating a tight request must not silently widen it to retrieve the note.
            assert not call(manager,"recall",expand_record_id=rid,**args)["ok"]
            assert calls[-1] == ("recall",dict(args,expand_record_id=rid,limit=3))
            assert not call(manager,"recall",query="different",expand_record_id=rid)["ok"]
            row, = call(manager,"recall",query=args["query"],expand_record_id=rid)["result"]["records"]
            assert row["claim"] == text and row["revision_id"] == hit["revision_id"]
            assert row["provenance"] == hit["provenance"]
            assert call(manager,"correct",record_id=rid,event_id="bounded-revision",
                        expected_revision_id=row["revision_id"],text="Birch hinge gap 0.22 mm.")["ok"]
            assert not call(manager,"recall",**args)["result"]["records"]
            assert not call(manager,"recall",query=args["query"],expand_record_id=rid)["ok"]
            updated, = call(manager,"recall",query="birch",limit=1,max_bytes=1024)["result"]["records"]
            assert "0.22 mm" in updated["claim"] and updated["revision_id"] != row["revision_id"]
            assert calls[-1][1]["limit"] == 1
            assert call(manager,"forget",record_id=rid,event_id="bounded-forget",
                        expected_revision_id=updated["revision_id"])["ok"]
            assert not call(manager,"recall",query="birch",max_bytes=1024)["result"]["records"]
        finally:
            manager.shutdown_all()


def test_hermes_budget_does_not_expose_internal_sdk_selectors(fixture,monkeypatch):
    _,_,profiles = fixture
    with scope(profiles["echo"]["home"]):
        provider,manager = loaded(profiles["echo"])
        try:
            calls = []
            def offline(action,payload):
                calls.append((action,payload))
                raise OSError("fixture offline")
            monkeypatch.setattr(provider._client,"call",offline)
            for invalid in ({"record_id":"test-id"},{"brief":True},{"query":"a","brief":False},
                            {"query":"a","limit":21},{"query":"a","limit":True}):
                assert not call(manager,"recall",max_bytes=1024,**invalid)["ok"]
            assert calls == []
            assert not call(manager,"recall",query="hinge",max_bytes=1024)["ok"]
            assert calls == [("recall",dict(query="hinge",max_bytes=1024,brief=True))]
            assert not call(manager,"recall",max_bytes=1024)["ok"]
            assert calls[-1] == ("recall",{"max_bytes":1024,"limit":3})
        finally:
            manager.shutdown_all()


def test_session_preview_finds_clustered_terms_in_one_window(fixture):
    _,_,profiles = fixture
    with scope(profiles["nims"]["home"]):
        _,manager = loaded(profiles["nims"])
        try:
            text = ("Unrelated header.\n"
                    + "nozzle " * 700 + "offset " * 100 + "calibration"
                    + "\nNozzle calibration final gap 0.18 mm.\nUnrelated footer.")
            assert call(manager,"remember",event_id="window-note",text=text)["ok"]
            args = {"query":"nozzle calibration"}
            row, = call(manager,"recall",**args)["result"]["records"]
            assert row["claim"] == "Nozzle calibration final gap 0.18 mm."
            assert row["excerpt"] and row["provenance"]
            full, = call(manager,"recall",expand_record_id=row["record_id"],**args)["result"]["records"]
            assert full["claim"] == text and full["revision_id"] == row["revision_id"]

            # An earlier hit on the same line must not hide the actual answer.
            edited = "nozzle " + "offset " * 900 + "nozzle calibration final gap 0.21 mm"
            assert call(manager,"correct",event_id="window-edit",record_id=row["record_id"],
                        expected_revision_id=row["revision_id"],text=edited)["ok"]
            fresh, = call(manager,"recall",**args)["result"]["records"]
            assert "nozzle calibration final gap 0.21 mm" in fresh["claim"]
            assert len(fresh["claim"]) <= 280 and fresh["revision_id"] != row["revision_id"]
        finally:manager.shutdown_all()


def test_recall_excerpts_are_scoped_current_and_explicitly_expandable(fixture):
    _,_,profiles = fixture
    with scope(profiles["nims"]["home"]):
        provider,manager = loaded(profiles["nims"])
        try:
            text = "Above unrelated.\n" + "a"*900 + " gearcheck 14 teeth.\nBelow unrelated."
            for i in range(4):
                assert call(manager,"remember",event_id=f"gear-{i}",text=text+str(i))["ok"]
            args = {"query":"gearcheck"}
            assert not call(manager,"recall",expand_record_id=" invalid",**args)["ok"]
            view = call(manager,"recall",**args)["result"]
            assert len(view["records"]) == 3 and view["truncated"] and view["source_snapshot_id"]
            for row in view["records"]:
                assert row["excerpt"] and "gearcheck 14 teeth" in row["claim"]
                assert len(row["claim"]) <= 280 and "unrelated" not in row["claim"]
                assert row["revision_id"] and row["provenance"]
            row = view["records"][0]
            args["expand_record_id"] = row["record_id"]
            full, = call(manager,"recall",**args)["result"]["records"]
            assert full["claim"].startswith(text) and "excerpt" not in full
            with scope(profiles["deep"]["home"]):
                _,other = loaded(profiles["deep"])
                try:
                    assert not call(other,"recall",**args)["ok"]
                finally:other.shutdown_all()
            assert not call(manager,"recall",query="unmatchedxyz",expand_record_id=row["record_id"])["ok"]
            assert call(manager,"forget",event_id="gear-forget",record_id=row["record_id"],
                        expected_revision_id=row["revision_id"])["ok"]
            assert not call(manager,"recall",**args)["ok"]
        finally:manager.shutdown_all()


def test_default_query_returns_three_passages_even_when_full_notes_would_not_fit(fixture, monkeypatch):
    _, _, profiles = fixture
    with scope(profiles["nims"]["home"]):
        provider, manager = loaded(profiles["nims"])
        try:
            notes = {}
            for number in range(3):
                body = ("Other background. " * 390 +
                        f"\nMaple bracket trial {number} proposal 0.24 mm.\n" +
                        "More context. " * 25 + "\nFinal fit 0.32 mm.")
                saved = call(manager, "remember", event_id=f"maple-default-{number}", text=body)
                assert saved["ok"]
                notes[saved["receipt"]["record_id"]] = body
            reads = []
            original = provider._client.call
            def traced(action, payload):
                reads.append((action, dict(payload)))
                return original(action, payload)
            monkeypatch.setattr(provider._client, "call", traced)
            assert provider.prefetch("Maple bracket") == "" and not reads
            query = "Maple bracket"
            raw = manager.handle_tool_call("onoes_memory", {"action":"recall", "query":query})
            result = json.loads(raw)["result"]
            rows = result["records"]
            assert len(rows) == 3
            assert len(raw.encode("utf-8")) <= 4096
            assert {r["record_id"] for r in rows} == set(notes)
            assert result["truncated"] and all(r["excerpt"] and r["provenance"] for r in rows)
            assert all("Maple bracket" in r["claim"] and "Other background" not in r["claim"] for r in rows)
            assert reads == [("recall", {"query":query,"brief":True,"max_bytes":4096})]
            chosen = rows[-1]
            selection = {"query":query, "expand_record_id":chosen["record_id"]}
            full, = call(manager, "recall", **selection)["result"]["records"]
            assert reads[-1] == ("recall", dict(selection, limit=3)) and len(reads) == 2
            assert full["claim"] == notes[chosen["record_id"]] and not full.get("excerpt")
            assert full["revision_id"] == chosen["revision_id"] and full["provenance"] == chosen["provenance"]
        finally:
            manager.shutdown_all()

def test_unavailable_transport_never_serves_old_memory(tmp_path_factory):
    # This case shuts down the service. Keep it independent of module test order.
    with temporary_homes(tmp_path_factory) as (_,server,profiles), scope(profiles["deep"]["home"]):
        provider,manager = loaded(profiles["deep"])
        try:
            assert call(manager,"remember",event_id="offline-check",text="Deepprivate test note")["ok"]
            assert "Deepprivate" in json.dumps(call(manager,"recall",query="deepprivate")["result"])
            server.close()
            result = manager.prefetch_all("deepprivate")
            assert result == "" and manager.describe_recall() == ""
            assert provider.recall_status() is None
            assert not call(manager,"recall",query="deepprivate")["ok"]
        finally:
            manager.shutdown_all()


def test_no_query_expansion_follows_current_visible_profile_only(fixture):
    _, _, profiles = fixture
    with scope(profiles["nims"]["home"]):
        _, manager = loaded(profiles["nims"])
        try:
            def add(i):
                return call(manager, "remember", kind="profile", event_id=f"cedar-{i}",
                            text=f"Cedar latch version {i}")["receipt"]["record_id"]

            key = add(0)
            record = call(manager, "recall")["result"]["records"][0]
            assert record["record_id"] == key
            selection = dict(expand_record_id=key)
            assert call(manager, "correct", event_id="cedar-new", record_id=key,
                        expected_revision_id=record["revision_id"], text="Cedar latch updated")["ok"]
            current, = call(manager, "recall", **selection)["result"]["records"]
            assert current["record_id"] == key and current["claim"] == "Cedar latch updated"
            assert current["revision_id"] != record["revision_id"]
            assert current["provenance"] != record["provenance"]
            newer = [add(i) for i in (1, 2, 3)]
            for options in ({}, {"kind":"profile", "limit":20}, {"kind":"all"}):
                shown = call(manager, "recall", **options)["result"]["records"]
                assert [r["record_id"] for r in shown] == newer[::-1]
                assert call(manager, "recall", **options, **selection) == {
                    "ok":False, "code":"record_not_in_current_results"}
            row, = call(manager, "recall", query="Cedar updated", **selection)["result"]["records"]
            assert row == current
            assert call(manager, "forget", record_id=key, event_id="cedar-forget",
                        expected_revision_id=row["revision_id"])["ok"]
            assert not call(manager, "recall", query="Cedar updated", **selection)["ok"]
        finally:
            manager.shutdown_all()


def test_no_query_profile_preview_caps_escaped_output_in_one_read(fixture, monkeypatch):
    _, _, profiles = fixture
    with scope(profiles["nims"]["home"]):
        provider, manager = loaded(profiles["nims"])
        try:
            for i in range(4):
                assert call(manager, "remember", kind="profile", event_id=f"profile-{i}",
                            text=f"Profile {i} " + "<>" * 190)["ok"]
            calls = []
            real = provider._client.call

            def traced(action, payload):
                calls.append(dict(payload))
                return real(action, payload)

            monkeypatch.setattr(provider._client, "call", traced)
            for options in ({}, {"limit":20}, {"limit":1}):
                calls.clear()
                raw = manager.handle_tool_call("onoes_memory", dict(action="recall", **options))
                assert len(raw.encode("utf-8")) <= 4096
                result = json.loads(raw)["result"]
                assert result["truncated"] and len(result["records"]) == min(options.get("limit", 3), 3)
                assert all(r["excerpt"] and r["provenance"] for r in result["records"])
                assert calls == [{"limit":min(options.get("limit", 3), 3)}]
        finally:
            manager.shutdown_all()


def test_expansion_tracks_current_revision_and_visible_query_window(fixture):
    _, _, profiles = fixture
    with scope(profiles["echo"]["home"]):
        _, manager = loaded(profiles["echo"])
        try:
            query = "juniper spacer"
            saved = call(manager, "remember", event_id="spacer-start", text="Juniper spacer 0.11 mm")
            key = saved["receipt"]["record_id"]
            hit, = call(manager, "recall", query=query)["result"]["records"]
            assert hit["record_id"] == key
            assert call(manager, "correct", event_id="spacer-update", record_id=key,
                        expected_revision_id=hit["revision_id"], text="Juniper spacer 0.24 mm")["ok"]
            selection = dict(query=query, expand_record_id=key)
            updated, = call(manager, "recall", **selection)["result"]["records"]
            assert updated["record_id"] == key and updated["claim"] == "Juniper spacer 0.24 mm"
            assert updated["revision_id"] != hit["revision_id"]
            assert updated["provenance"] and updated["provenance"] != hit["provenance"]
            for index in range(3):
                assert call(manager, "remember", event_id=f"spacer-{index}",
                            text=f"Juniper spacer sample {index}")["ok"]
                if index == 0:
                    assert not call(manager, "recall", limit=1, **selection)["ok"]
                    assert call(manager, "recall", limit=2, **selection)["result"]["records"] == [updated]
            for options in ({}, {"limit":20}):
                visible = call(manager, "recall", query=query, **options)["result"]["records"]
                assert len(visible) == 3 and all(row["record_id"] != key for row in visible)
                assert call(manager, "recall", **selection, **options) == {
                    "ok":False, "code":"record_not_in_current_results"}
            # A more precise query should recover the same current note.
            result = call(manager, "recall", query="juniper spacer 24", expand_record_id=key)
            assert result["result"]["records"] == [updated]
        finally:
            manager.shutdown_all()


def test_private_preview_keeps_the_numbered_part_over_common_project_words(fixture):
    _, _, profiles = fixture
    with scope(profiles["nims"]["home"]):
        _, manager = loaded(profiles["nims"])
        try:
            for i, part in enumerate(("tray05", "105", "tray-05", "tray_05", "tray/05",
                                      "0.15", "v1.2", "Qwen3.8", "2.13.1", "0.3mm")):
                project = "Orion" + chr(65 + i)
                note = f"{project} latch {part}1 needs 1.0 mm.\n{part.upper()} needs 0.3 mm."
                assert call(manager, "remember", event_id=f"part-{i}", text=note)["ok"]
                for budget in (1024, 4096):
                    result = call(manager, "recall", query=project + " latch " + part, max_bytes=budget)
                    row, = result["result"]["records"]
                    assert row["excerpt"] and row["claim"] == f"{part.upper()} needs 0.3 mm."
                    assert row["provenance"] and row["revision_id"]
        finally:
            manager.shutdown_all()


def test_private_preview_keeps_an_adjacent_limit_without_more_reads(fixture, monkeypatch):
    _, _, profiles = fixture
    with scope(profiles["echo"]["home"]):
        provider, manager = loaded(profiles["echo"])
        try:
            real = provider._client.call
            reads = []
            def traced(action, payload):
                data = real(action, payload)
                if action == "recall":
                    reads.append(data)
                return data
            monkeypatch.setattr(provider._client, "call", traced)
            for i, (suffix, keep) in enumerate((
                (" Do not print.", True),
                ("\nonly after approval.", True),
                (" Unrelated footer.", False),
                ("\n\nDo not import this other paragraph.", False),
                (" Do not print. The next paragraph is unrelated.", False),
                (" Do not print " + "later " * 60, False),
            )):
                query = f"coupon{i}"
                first = f"{query} clearance 0.21 mm."
                note = first + suffix
                saved = call(manager, "remember", event_id=f"limit-{i}", text=note)
                reads.clear()
                args = dict(query=query, limit=1, max_bytes=1024)
                result = call(manager, "recall", **args)["result"]
                row, = result["records"]
                assert len(reads) == 1 and result["truncated"] and row["excerpt"]
                assert row["record_id"] == saved["receipt"]["record_id"]
                assert row["claim"] == (note if keep else first)
                assert len(row["claim"]) <= 280 and row["provenance"]
                if keep:
                    detail = call(manager, "recall", query=query, limit=1, expand_record_id=row["record_id"])
                    full, = detail["result"]["records"]
                    assert full["claim"] == note and "excerpt" not in full
                    assert full["revision_id"] == row["revision_id"]
        finally:
            manager.shutdown_all()
