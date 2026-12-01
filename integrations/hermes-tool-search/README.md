# Scoped eager tool visibility — inactive source candidate

This optional patch lets an operator keep an exact tool name visible when its schema is already present in the session. It does not add tools or permissions. Defaults and unrelated deferral remain unchanged.

The source change is not installed in Mesh, Echo or Cyony, and does not prove better model tool use. Eddie's current priority remains working Relay/Mind; additional memory features remain deferred.

Baseline `tools/tool_search.py` SHA-256: `87e06c029304dae1ff1f592fa97f238165a04f1406cbdab68a2e3a0c3fd489a5`. This exact baseline was observed on the existing Windows and cloud frameworks. Review compatibility again before any future application.

The optional raw configuration key is `tools.tool_search.eager`, containing exact names only. Empty or absent configuration preserves current behavior; malformed values do not promote tools. There is no wildcard expansion, new reader, credential change or global discovery disable. Configuration CLI/UI support is outside this candidate.

The supplied unittest reads `HERMES_SOURCE` for existing framework dependencies and `HERMES_TOOL_SEARCH_SOURCE` for the candidate module. No live profile, model or memory service is required. Independent verification passed 11 new tests and 47 existing native regressions; the original source failed six new assertions. Default configuration/assembly equivalence and out-of-session exclusion were also checked.

QFN authored the code and tests. Its final owner-assented continuation corrected exactly one fixture line; Nims performed independent review and verification. All failed attempts remain in local evidence. No live deployment, image build or model trial is included.
