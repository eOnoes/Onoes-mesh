# Current roadmap · November 30, 2026

**Full objective.** Relay + Onoes-Mind usable on Eddie's phone and Echo's PC first, later laptop/cloud/AI box. Reliable Echo chat, history and reconnect on Relay. Nims JSON/Markdown handoff in Mind, with Echo picking up the current source, revision and next action. Canonical private agent homes plus deliberately shared project context; wider devices only after verification; Echo orchestration afterward. Workroom, Rook and Inference are parked; Tripp is deferred; the AI box is not ready.

**Accepted foundations.** Echo phone send/reply/separate history/reload, Cyony chat/reload and native Nims project chats already passed owner checks; do not repeat them. The current publisher/readback is the versioned Mind handoff itself plus the exact local checkpoint — no fixed publisher revision number is quoted here, and publication is not a new agent read. The latest actual model pickup milestones remain Echo revision 98 and Cyony revision 111, each with author/source/revision/next action verified and persisted; publisher readback is separate from these model reads. Echo and Deep private-home/shared-reader checks passed within their existing approvals. Deep cross-conversation acceptance remains unproven: Deep's exact selected existing SDK passed 71 existing synthetic cases including two sessions, correction, forget, isolation, revocation, outage and uncertain writes, with no live data or model calls. One new Deep chat with one model message, two memory reads, no writes and no retries is PREPARED, pending Eddie's specific decision in chat; not sent. The earlier Deep one-message test was consumed, and that message check requests no new memory access or service change. Mind shares deliberately saved context; it does not merge raw Relay/Telegram chats.

**R6 memory is installed and natively verified.** One approved live attempt completed with 14 verified stages, installed=true, restored=false and zero model calls. Cyony now has its own private read/write home and read-only shared Onoes-Mesh context. The native client qualified both paths while the gateway was held; after release, native Windows/gateway checks and independent live Mesh/writer/reader/Cyony checks passed. Both encrypted E: backups and archive/store/project-receipt rehearsals passed. The original recovery-task definition and enabled state were restored exactly. All previous Tailscale routes remain, with only the approved private Mind prefix added; the phone link still serves Mesh. Existing records/history/custody remain; no fresh private import. No PC/Docker/WSL/model/Echo-gateway/DSH restart, SDK/model copies or automatic workers. Normal work can resume.

**Cyony native operator route is LIVE and accepted.** On 2026-11-30 the Cyony native operator human-chat route was installed and authenticated: the existing private HTTPS path /relay-native/ on 443 proxies host-loopback 8642, the existing Keep root and A2A are preserved, with no public exposure or duplicate gateway/database. The existing pinned image, home and R6 Mind scopes are unchanged; the source auth repair is now actually installed and all preexisting chats/history are preserved. No PC/engine/model/WSL/Mesh/Mind/Echo restart occurred — only the approved Cyony+Relay reconnect; the conditional rollback was not used. The first ordinary native model lookup used zero tools and incorrectly said the reader was unavailable even though the advertised tool-search description listed it — preserved as failed behavioral evidence, not an access error. The separately owner-approved guided follow-up did tool_describe then the shared Mind reader call, and the actual tool result and final reply matched author nims, revision 111, the exact handoff source and next action; it was saved in SQLite with a fresh API readback, and Eddie confirmed on the phone that revision 111 survives reload. That pickup is COMPLETE/ACCEPTED — do not ask to repeat it or send another test; both exact Cyony message allowances are consumed. Unprompted automatic tool-discovery reliability remains unproven; no broader scope or R6 renewal is required. QFN source-only guidance for the configured deferred shared reader (source 142) passed 6 new plus 17 actual native Hermes provider checks; the original guidance had 3 assertion failures, and private instructions/guards are unchanged. It is now INSTALLED ONLY ON CYONY — same container and image, new healthy gateway, the existing HTTPS native Relay capability check passed, memory permissions, profile and configuration unchanged, with no new model message and no claim that model choice improved; this is not another R6 permission renewal. Echo's copy is QUEUED / NOT INSTALLED because its Tripp robot-dashboard build-manager job is active and unsafe to restart — no cancel, retire or restart of that job is requested, and no job IDs or private receipt paths appear in public source; that running Echo dashboard job is unrelated to Tripp's deferred Mesh integration. The optional new messenger phone layout/keyboard check remains optional-pending. Four synthetic browser widths, panned keyboard geometry, lost-offset mutation rejection and a separate larger-text smoke check passed; they are not physical-phone acceptance. Wider devices/homes and Echo orchestration remain unfinished. The old holds and r12/r13 UNKNOWN cases remain unchanged. R5 stays consumed; its exact old backup-failure cause remains unknown. Backup rehearsal is not runtime-credential/current-restore authority; current trusted history still applies.

**Next and working rules.** No owner action, renewal, downtime or verification is currently pending for the accepted native operator route. The owner HTML is complete. Two distinct model-check decisions are pending, not sent, and must not be collapsed: the prepared fresh-chat Deep one-message check awaits Eddie's specific decision, and a separate fresh Cyony discovery chat with one read-only model message — no private reads/writes/retries/restarts or access changes, and without telling the model tool names or expected answers — awaits Eddie's separate decision. Source-only discovery guidance is now installed only on Cyony, while Echo's copy is queued/not installed behind its active Tripp robot-dashboard build-manager job; unprompted model choice remains unproven. R6's installed memory grant needs no renewal or replay. Routine implementation returns to QFN on the existing ustrata-flash/qwen3.8-flash-next-iq3-s deployment and canonical reload guide, preserving tool, attempt and Smart Stop guards; no engine or model copies. Nims plans and independently reviews; logs distinguish worker and coordinator faults. Tested milestone pushes follow the no-Actions policy. Keep the ordinary current stable Relay/Mind Tailscale links; no temporary login links, credentials, live sessionIDs, exact private replies or receipt paths in public docs — author/revision numbers are okay, do not quote handoff contents. Private IDs, replies, keys and local evidence stay out of public source.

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

