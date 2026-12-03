# Current roadmap · December 2, 2026 (direction updated per Eddie's latest request)

**Current direction (Eddie's direct request).** Continue building and finishing Relay and Onoes-Mind, prioritizing usable phone and Echo-PC flows. Laptop/browser verification is parked for later as a nonblocking rollout check — it must not block development or current-phase acceptance. Preserve the longer-term laptop/cloud/AI-box rollout; AI-box and Tripp checks remain deferred until ready. Next work is a concrete user-facing Relay/Mind slice from the existing backlog, favoring handoff usability, search and organization through existing canonical storage after source audit; no new standalone agent, database or scheduler. This slice covers reliable agent/chat selection, messages, history, drafts and reconnect, plus canonical private agent homes with deliberate shared project context and durable Nims→Echo handoffs through existing storage.

**Later rollout.** Laptop, cloud and AI box remain longer-term targets; on-device acceptance and enrollment there are deferred and are not a gate for current phone/Echo-PC Relay/Mind work. Permissions stay scoped, and any later real enrollment gets separately qualified when ready. Tripp and the AI box are deferred; the full build is UNFINISHED.

**Accepted and current (December 3, 2026).**
- Local coder report is now LIVE in the Relay left menu for Echo/Nims: an explicit read of the fixed selected saved record only, with unverified worker activity and no automatic workers. Current-runtime, native and browser/rollback qualified, and the live 390-width UI was verified without new messages. This does not complete the Mesh; next return to handoff usability, search and organization through existing Mind storage, with laptop checks remaining nonblocking.
- Phone Echo send/reply, separate saved history and reconnect: accepted. Phone Cyony reply and reload: accepted. Native Nims project chats work on the phone. Eddie's actual-phone check is now accepted: he chose Echo and typed without sending, switched to Nims and selected an existing conversation and typed without sending, returned to Echo and the unsent text was still there — so input, agent switching and Echo draft preservation are accepted. The previously failed keyboard/chooser phase is resolved; do not keep saying the new messenger still needs a phone-keyboard check. He did not test another Nims return, an actual send, hardware/devices, memory writes or every future edge case. Do not repeat these accepted checks; no new sends are requested.
- Relay 157+159 live: one slow read no longer globally locks the healthy authenticated Mesh; the current API uses fresh same-context health and keeps reads stale rather than replaying. The existing 81d7c20 stale-sibling reconnect fix was restored into the exact live app; the real old-proof 401 now uses the normal server-controlled bootstrap 401→201→health 200, not an authorization bypass. 31 focused guards plus actual server reconnect and 48 touch actions across 390x844/844x390 passed. Only one existing static app.js file was updated; no services restarted; normal Cache-Control max-age 0 and the private Tailscale link are unchanged. No Workroom/Rook/Inference feature work resumed.
- Cyony IS connected to its canonical private read/write home plus read-only, deliberate shared Onoes-Mesh context. Earlier notes that described Cyony's private home as unconnected, the old source-142 guidance installation status and any "pending 151 trial" description are obsolete as current status.
- Echo 150: real private save/read, shared Nims handoff with provenance and next action, and a saved reply qualified 15 checks; latest actual document pickup 123. Cyony 150: private continuity, shared pickup 122 and a saved reply qualified 14 checks.
- Deep 151: INSTALLED — exactly four EXISTING files updated in the existing SDK; per-action private tool schema and both existing profiles verified; the original watchdog restored. One separately approved read-only model check returned the exact harmless private test note and the current shared Nims handoff author, revision 127 and next action; the saved reply was verified (12 checks) and the exact task completed. The internal tool trace is unavailable, so do not claim independently audited exact read/write counts or whole-writer quiescence. All Deep model-message grants are USED; do not request or replay previous one-message trials. Do not confuse this installed Deep 151 with the still source-only portable POSIX entry below. Echo's current native memory/profile is disabled and selects Mind; the actual ledger identity matches Echo+Deep, and server grants give Echo/Deep/Cyony their own private read/write and zero other-private grants.
- The fixed shared Nims handoff continues to be updated and verified; publication is NOT model pickup. Do not hard-code a publisher revision as permanently latest — query the current approved record. The last actual model pickups are historical milestones: Echo 123, Cyony 122, Deep 127.
- Portable Mind source: fbc867c added a generic POSIX private MCP entry, scripts/remote_agent_home_stdio.py (the existing Windows entry scripts/agent_home_stdio.py and the existing POSIX shared reader scripts/remote_project_stdio.py are unchanged). 65 native Linux checks = 25 new + 40 baseline, covering an actual isolated stdio catalog and preview in readonly and write profiles plus synthetic TLS operations. This is SOURCE ONLY: no new laptop/cloud/AI box runtime enrollment, keys or permissions have been activated. The existing POSIX custody/journal/clients and the Hermes portable provider are reused; no SDK or model copies.
- New verified milestone: one bounded on-demand Echo→QFN→saved-report flow worked, original preview plus a separately approved clarification. One local QFN attempt (27.01s, 8 tools), an exact one-line edit and the preserved suffix were verified independently; result IDs and the report persisted. This proves one bounded reviewed packet — not default model_map routing and not auto workers. Source-only recorded-status reader 902e05a and guide 517d053 published. No actual model-default, access or worker activation. Previous exact Echo model-message trial grants are used, not renewed by this doc change.

**Current work and deferred rollout.**
- Laptop browser readiness/acceptance is now a PARKED later rollout check (same Tailscale user as the Echo PC; existing Relay/Mind links, no new identity or setup). It is not a blocker or prerequisite for current Relay/Mind app development or current-phase acceptance, and it is not the next mandatory action. Broader real-device acceptance and enrollment remain unproved; automated PC browser checks are not production completion for all platforms. Source readiness is not runtime enrollment and this is not full Mesh completion.
- Next is a concrete user-facing Relay/Mind slice from the existing backlog on phone/Echo-PC, favoring handoff usability, search and organization through existing canonical storage after source audit. No new standalone agent, database or scheduler.
- Broader devices, agents and memory upgrades, library/shared-print improvements and Echo orchestration remain future work. Source-readiness (for example fbc867c) is not runtime enrollment or acceptance.
- Historical unknown r12/r13 worker completion/retirement and the old Workroom holds stay unchanged; they are not evidence that the current approved Cyony connection is off.
- Keep the ordinary current stable Relay/Mind Tailscale links. No private record/task IDs, reply contents or credentials in public docs; author/revision numbers are okay, do not quote handoff contents.

**Working rules.** No PC/Docker/WSL/model restart, new routes or enrollment, automatic workers, SDK/model copies or new model message arise from these documents. Keep automatic workers off; build on-demand coordination incrementally on the proven existing controller. QFN handles routine implementation and tests on the verified local route; Nims owns planning, bounded task packets, independent review, verification and authorized takeovers, returning subsequent work to QFN. Maintain accurate canonical logs/evidence/learning with honest usage, without calling token share measured savings. Completion and traffic share is not measured inference, Codex quota or cost savings, so volatile job totals stay out of product docs. Goal controls here can set status only and cannot rewrite the existing app objective text; the canonical source roadmap and shared handoff are updated and exact replacement wording goes to the user separately — do not claim the app goal text changed automatically.

README, MIND-CONTRACT.md, RELAY-INTEGRATION.md and RELAY-MIND-QUICK-START.md provide context. The existing local checkpoint holds exact live evidence. The full goal is not complete.

Historical Workroom rules and milestones (retained, not current instructions)

The retry, scheduler and default-start commands below are historical. They are not authorization to resume parked work or bypass current limits.

## 5. Rules (the whole set)

**Hard stops — ask Eddie and wait.** Money · credentials/keys/tokens · exposure beyond Tailscale/localhost · deleting a repo, DB, or non-disposable data · OS/driver/firmware/BIOS or hardware risk · changing the milestone list.

**Never stop for.** Ambiguity (pick the simplest reading, one line in `DECISIONS.md`) · a failing test (fix or quarantine with TODO) · diff size · missing review · a previous job's timeout (runner retried; read `RUN.json`, adjust the prompt or split the job, dispatch again) · wording · whether something "counts" (it counts if the check passes).

**Scheduler rule.** Job ends → merge if check passed → pick the next unchecked item in the current milestone → write its prompt → dispatch. Blocked → one line in `BLOCKED.md`, pick the next item. All items in a milestone blocked → send Eddie `BLOCKED.md`, nothing else. Never run a diagnostic twice. Never idle on a timer.

**Review.** When a milestone's checks all pass: one job `review-M<n>` on a fresh branch, prompt = "read `git diff master~N..master`, run the checks, list defects as a numbered list in `REVIEW-M<n>.md`, fix nothing." Defects become jobs. Then Eddie runs the owner check.

**Reporting.** ≤150 words, Done / Next / Needs Eddie. Send only when a milestone closes or `BLOCKED.md` fills.

**Process closure.** Follow `SUPERVISION.md`: scoped owned-process sweeps every 15 minutes, 10-minute post-job grace, milestone cleanup and a 15-minute final follow-up. Capture ownership, preserve active/pending/shared/manual workloads, recheck exact identity before stopping leftovers, and verify native exit plus protected app health. Routine cleanup stays quiet and does not delay functional work.

---

## 6. Milestones (each owner check is ≤ 2 minutes on the phone or PC)

Paths are in `D:\Dev\Onoes-Mesh`.

**M0 — Runner proven** (today)
- `m0-smoke`: add `lib/version.mjs` exporting the package version and a test for it. Check: `npm test` passes, commit exists on `job/m0-smoke`, `JOB.md` present.
- `m0-hang`: prompt is "do nothing and do not respond". Run with `--idle 60`. Check: exit 5, two attempts in `RUN.json`, worktree clean, no `codex.exe`/`node.exe` from the job left running.
- `m0-real`: port Lifecycle12's `candidate.json` (`ownedJobSource`/`testSource`) into `lib/owned-job.py` + `test/test_owned_job.py` and make the tests pass on Windows. Check: `python -m unittest test.test_owned_job` passes. (This retrieves the work the gate threw away; it is also the process-custody piece Phase B wanted.)
Owner check: Eddie reads three `RUN.json` files; each has a cause and a duration.

**M1 — Phone → task**
- `m1-serve`: `npm start` serves the PWA on `127.0.0.1:<port>`; `tailscale serve` maps it; document the URL in `README.md`. Check: `curl` over Tailscale from the laptop returns the shell.
- `m1-persist`: task created in the UI survives `npm start` restart (task-store already does this; prove it through the real UI, not the mock).
Owner check: open URL on phone, create task "hello", restart server from PC, refresh phone, task is there.

**M2 — Task → run**
- `m2-proposal`: a task can hold one proposal (`{command, cwd}`) from a whitelist in `config/commands.json` (start with `node --version`, `git status`).
- `m2-approve`: approve/deny buttons on the task; approve runs the command via `lib/owned-job` (from M0), stores exit code + stdout; deny stores a denial and runs nothing.
Owner check: on the phone, propose `node --version`, approve, see output; propose again, deny, see denial, confirm nothing ran (`RUN` log empty).

**M3 — Replay and recovery**
- `m3-idempotent`: approving twice runs once; the second approve returns the first result.
- `m3-crash`: kill `node server.mjs` while a 10-second whitelisted command runs; restart; task shows `unknown`/`failed`, never `done`; cancel on a running task kills the job object.
Owner check: Eddie does the kill/restart from PC and reads the task state on the phone.

**M4 — Relay**
- `m4-link`: a message in Relay (`service_roots/relay`, minimal adapter) creates or links a Mesh task; reconnect keeps the same task id. Workroom task-store is the only task store; Relay holds a reference.
Owner check: send a message in Relay, see the same task in Mesh after reconnect.

**M5 — Inference read-only**
- `m5-nodes`: `lib/inference-observation.mjs` probes the PC and the laptop over Tailscale; UI shows ready / offline / stale from real probes with timestamps. No model operations.
Owner check: turn the laptop's Wi-Fi off, node goes stale then offline on the phone.

**M6 — Standalone**
- `m6-standalone`: `MESH_STANDALONE=1 npm start` runs the Agent workspace with Relay/Mind/Inference absent; M2 and M3 checks pass.
Owner check: run it, do the M2 check.

Out of scope for Mesh: Mind linkage, model load/inference/unload, AI-PC commissioning, Control beyond read + stop, cosmetic overhaul.

---

