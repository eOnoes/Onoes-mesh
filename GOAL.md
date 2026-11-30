# Current roadmap · November 30, 2026

**Full objective.** Relay + Onoes-Mind usable on Eddie's phone and Echo's PC first, later laptop/cloud/AI box. Reliable Echo chat, history and reconnect on Relay. Nims JSON/Markdown handoff in Mind, with Echo picking up the current source, revision and next action. Canonical private agent homes plus deliberately shared project context; wider devices only after verification; Echo orchestration afterward. Workroom, Rook and Inference are parked; Tripp is deferred; the AI box is not ready.

**Verified.** Echo phone send/reply/separate older history/reload and Cyony phone reply/reload are already owner-accepted — do not repeat them. Echo and Deep private homes and shared readers were qualified within their previously approved checks; Deep cross-conversation acceptance is not proven — no repeat test is requested. The fixed Nims handoff uses the canonical Mind: current publisher readback is verified, and the latest actual bounded Echo pickup, revision 98, persisted and verified author, source, revision and next action — this milestone is accepted; do not repeat it. Later handoff publications are not automatically new Echo reads. Older revision handoffs mentioned in historical material are historical, not the current pickup. Do not publish private record IDs, raw replies, task contents or local evidence. Native Nims project chats are installed and the owner said project chats work; the new messenger layout's physical-phone feel and keyboard check remain pending (the 390/1440 browser evidence is not that acceptance). Mind does not merge raw Telegram/Relay conversations.

**Remaining.** Cyony: the earlier scoped admission and native curated import completed; new Cyony access is now OFF. Canonical records, originals/imports, history and old custody are RETAINED. The r4 attempt ran once after fresh idle checks: both encrypted before/after backups plus recovery readbacks succeeded, and renewal, local startup, delivery and cloud configuration passed, but the final private/shared qualification failed. Full conditional rollback and independent original local/cloud service checks passed; the new pair was revoked. R4 is failed and consumed; do not replay it or any other consumed window. A confirmed rejecting search query — a slash-ID query returned 0 records, while ordinary words retrieved 1 correct current handoff with provenance and no truncation — is described as observed behavior only; it does not prove the sole original cause, and the exact private/shared substage remains unknown. Published source `77d09c3` adds fixed sanitized qualification-stage diagnostics: 304 tests plus 35 subtests passed, 10 POSIX-only checks skipped, and 1770 legacy parser comparisons matched — source evidence only, not live enrollment and not proof of legacy r12/r13 retirement. The r12/r13 UNKNOWN cases and the eight old Workroom holds remain unchanged; no cleanup-as-proof, blind resend, token reuse or model/SDK copy. A fresh inactive r5 is prepared and independently checked; the exact limited-access renewal/idle cutover/conditional rollback decision is pending — only after approval, with fresh idle/identity/source checks and actual deployed qualification. Wider-device and orchestration acceptance is unproven; do not shrink the full goal to the current milestone.

**Current rules.** QFN (existing canonical Docker deployment, ready and unchanged) runs routine work on the exact ustrata-flash/qwen3.8-flash-next-iq3-s local route; direct reply and the real DSH tool canary passed. Reuse Echo's canonical reload guide/launcher — no model copies, downloads, Engram duplication or the retired native supervisor route. Nims plans, reviews and takes bounded takeovers under existing authorization, then the next task returns to QFN. Fixed original attempt/tool guards remain. Do not claim all agents or the whole goal done; no new broad downtime, PC restart or user repeat is requested. Smart Stop applies. Standing tested milestone publication is subject to the existing no-Actions policy and unchanged private-access boundaries. Do NOT repeat owner/model tests already accepted.

**Where to read.** README, MIND-CONTRACT.md, RELAY-INTEGRATION.md, RELAY-MIND-QUICK-START.md and NEXT-OWNER-CHECKS.md. Exact private review artifacts stay in the existing local-only checkpoint. Active next step: await the already-requested concrete r5 exact decision; until then keep the original services running and new Cyony memory disconnected. Nothing here activates live access.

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

