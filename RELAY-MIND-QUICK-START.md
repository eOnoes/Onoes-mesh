# Relay + Mind Quick Start

Hi Eddie — here's the short way to use Onoes-Mesh Relay and Mind from your phone or PC.

## Getting In

- Phone (away from home): make sure Tailscale is connected first.
- At home: keep the home PC and the app running.
- Relay: https://emitchell.tail8c4a75.ts.net:8453/#relay
- Mind: https://emitchell.tail8c4a75.ts.net:8453/#mind
- Same links work on a PC.

Relay and Mind on the phone and Echo's PC are the current focus and keep moving forward. Workroom, Rook and Inference work is parked — skip Workroom's old trial checklist. Laptop/browser verification is a later rollout check; it does not block anything you use or test today.

## Echo Chat (works today)

1. Open Relay from the menu.
2. Tap the agent badge at the top right, then choose **Echo**; the picker closes.
3. The top-left menu contains current-chat/history controls; use **Use current** there if needed.
4. Type your message and deliberately press **Send** (the arrow).
5. Your messages and ECHO replies appear separately.
6. The top-left menu holds **Refresh** and **Load older messages**. Scroll up to read; the down-arrow jumps to the latest message. The composer stays at the bottom and follows keyboard viewport changes.

Opening or refreshing never submits a message. If you switch to another agent and come back, your unsent draft stays where you left it — confirmed on the phone. Basic Echo send, reply, history and reload are already owner-confirmed.

## Cyony Chat (phone verified)

1. In Relay, tap the top-right agent badge and choose **Cyony**.
2. If needed, use **Use current** in the top-left menu.
3. Type your message and deliberately press **Send** once.
4. Your message and Cyony's reply appear separately; reopen or reload to read saved history.

Eddie confirmed that Cyony replied and the reply stayed after closing and reloading. No repeat connection test is needed. Cyony is connected to its own private Mind home and can read the deliberately shared Mesh project context read-only.

## Deep

Deep is enrolled in Mind with its own private home and can read the shared project context. An approved read-only check had Deep report the shared Nims handoff's author, revision and next action correctly, and its reply saved. This section describes that existing capability only — no new Deep message, trial or access change is requested here, and this guide does not add any Deep feature.

## Native Nims project chats

Only if the connection is available:

1. Tap the top-right agent badge and choose **Nims**.
2. Open the top-left menu and use **Conversation** to pick a project chat; the menu closes after selection. **Refresh Nims** re-reads it.
3. Use **More conversations** / **Earlier messages** for paging if present.
4. When messaging is available, use the bottom composer and its send arrow to continue the selected chat.
5. **New chat** in the top-left menu opens **Chat title (optional)** and **Start with a message**; press **Create chat** deliberately to start it, or **Cancel** to back out.

The native Nims connection is installed in the live Relay app (port 8453). Browser checks at 390 and 1440 widths passed history, Refresh, Cancel-draft and Lock privacy; no new native message test was run. Eddie confirmed project chats work on his phone, and on his actual phone he confirmed switching agents keeps your typing: he typed in Echo without sending, switched to Nims and picked an existing conversation and typed there, then returned to Echo and his unsent text was still there. Typing, agent switching and Echo draft preservation are accepted — no further phone keyboard check is needed. Messages stay in the existing Codex project — it does not clone the project, switch to Echo, or auto-send on opening. Native permissions and approval prompts still belong to Codex desktop. If Nims isn't reachable, leave the draft as-is and use Echo or the current Codex directly — don't change destination silently.

## Local coder report

This view is live. Open the existing Relay link https://emitchell.tail8c4a75.ts.net:8453/#relay, choose **Echo** or **Nims**, open the top-left chat menu, and tap **Local coder**. It shows one selected saved local task — its recorded status and reported changed files — plus unverified worker activity. **Refresh report** re-reads that same selected task; it does not follow new jobs automatically. **Back to chat** closes the report; drafts remain, and clear/lock erases the view. It only reads: it cannot start, retry, assign or apply work, and a reported status is not independent test acceptance or proof anything is currently running. No new phone or laptop tests and no new messages are requested.

## Mind Memory

1. Open Mind; canonical memory search comes first. **Saved task context (optional)** stays collapsed unless needed.
2. Press **Check memory connection**.
3. Type a search, then press **Read matching memories**.

Private versus shared memory: each enrolled agent keeps its own private memory home — that content is separate and not visible to other agents by default. The shared project context is a deliberately saved layer that agents read within their own permissions. Relay and Telegram chats stay separate; nothing merges raw chat transcripts automatically. This guide doesn't grant broader access or claim every agent is enrolled.

## Handoff Between Agents

You can ask Echo to read Nims's current shared handoff from Mind and report its author, revision and next action. The handoff keeps being updated; publication of a newer revision is not proof an agent has already read it — ask the agent, or check the current approved record. The Nims→Mind→Echo read path already passed an actual bounded check.

## If Something Seems Stuck

- Refresh or reopen to read saved history. Drafts are memory-only and may be lost when access ends. Switching agents keeps your unsent draft — confirmed on the phone.
- An uncertain send is not a failed send. Don't blindly resend, create new IDs, or auto-retry. Check the message's existing delivery status; if it's still unclear, ask Nims or Echo for help with that exact message.
- **Back to Mesh** in the top-left menu returns to the other tabs, including when the workspace is locked. **Lock workspace** uses the existing privacy lock.
- Nims keeps its native project chats. For ordinary agents, the left menu's **Saved chats** lists the sessions that backend exposes; selecting one reads its history, the current label means the backend's current chat, and **Use current** returns to the chat that can accept a fresh reply. Older chats are read-only for fresh sends; nothing is auto-created, auto-activated or auto-sent. The menu does not promise chats the backend never exposed.
- No attachment support is currently promised.

## A Good First Step

Just read an existing Echo conversation or search shared Mind facts. No new task, model load, or acceptance test is required, and no deferred device check (laptop or otherwise) needs to happen first.
