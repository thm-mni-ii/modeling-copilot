# Definition-driven tutor framework: current implementation

## Purpose
An educator-defined tutor must run in the shared Modeling Copilot framework. Its definition references server-owned models and tools, supports specialist agents, controls actions through approval rules, and reuses relevant learner observations across sessions.

## Implementation

| Part | Implemented behavior |
| --- | --- |
| Definition | Backward-compatible optional `subagents`, `policy`, `memory` and `skills` fields in the existing flat YAML/JSON contract. Unknown fields and unavailable model/tool/action names are rejected. |
| Builder | Local configuration, validation, immutable version saving, export/import and conversation preview. New fields round-trip with the exported definition. |
| Main tutor | Shared `create_agent` loop with current task/evidence, allowed actions, model limits and validated structured responses. |
| Advisor | A separate, stateless agent exposed as `consult_<name>`. The main tutor can choose to call it. Read-only allowlist, isolated query, consultation budget, bounded calls and timeout. No recursive delegation or learner-memory access. |
| Reviewer | A separate, tool-free agent reviews every governed draft against current context and disclosure policy. One bounded repair is attempted on concerns, then the reviewer checks again. Errors prevent publication. |
| Approval | Native LangGraph tool interrupts stop protected calls before execution. An after-agent interrupt holds final replies under supervised/explicit reply rules or when quality concerns remain. Resume uses the exact session/interrupt ID. |
| Longer-term learner memory | Application-owned local SQLite and shared-runtime MongoDB adapters storing approved concept observations with provenance, session, expiry, learner/subject isolation and deletion. Notes are loaded into each governed turn's context. |
| Student output | Raw chunks, drafts and specialist text are not delivered as tutor messages. Final reviewed/approved text is validated and published once; edited text is retained in history for the next turn. Governed public tool events redact internal arguments/results. |
| Compatibility | Existing definitions remain valid with unchanged canonical hashes when new fields are absent. The baseline non-tutor streaming path remains unchanged. |

## Example and configuration

`agents/definitions/governed-modeling-tutor.yaml` contains the complete example. Use **Load governed tutor** in the builder. Keep the existing `adaptive-modeling-tutor` for comparison. The new example does not overwrite previously saved local versions.

The `subagents` entries specify name, role (`advisor` or `reviewer`), model registry key, instructions, read-only tools and per-agent call limit. The current reviewer intentionally supports no tools. The advisor tool allowlist currently classifies only the existing `get_current_time` utility as read-only; new tools require classification before use by specialists.

`policy.autonomy` is `guided` or `supervised`. `approval_required` lists main-agent tool/action names such as `get_current_time`, `consult_teaching_advisor`, `remember_learning` and `tutor_reply`. Supervised mode gates all main-agent tool capabilities and replies; internal tool-free review remains automatic. Memory writes cannot be configured to bypass educator approval. Tool decisions are approve/reject; final reply decisions are approve/edit/reject.

`memory` enables approved notes and configures a subject namespace, retention days and the number recalled. It does not configure a secret, database connection or arbitrary model-supplied storage location. No automatic mastery score, learner-level classification or full transcript summary is implemented.

## Runtime integration points

- `build_agent(definition, checkpointer=..., learner_id=..., learner_memory=...)` binds a trusted owner and storage adapter. Memory-enabled definitions require a trusted learner identity. The identity is never accepted as a tool argument or extracted from the student prompt.
- `SessionRuntime` passes authenticated `owner_id` into the builder with a THM scope. The local workbench uses a separate `local:` scope for fictional identities. An anonymous production session cannot enable persistent learner memory. The shared runtime uses its existing MongoDB URI/database for learner notes and audit; the local builder injects SQLite instead.
- `SessionRuntime.resume_approval(interrupt_id, decision)` is a **trusted backend method**, not an authenticated public endpoint. The existing THM API must verify session ownership and educator authority before calling it. Students must not get raw pending draft/approval payloads. Normal public events include only approval IDs and kind.
- The local workbench exposes review operations because it is an educator/developer tool bound to `127.0.0.1`. It has same-origin and trusted-host checks but no multi-user authentication. Do not deploy this local tool as a public approval service.
- The existing shared student WebSocket still supplies text only. Structured context, trusted identity, educator review and role-aware UI transport still need authenticated API/Vue integration. The current change does not invent an unverified student-to-educator evidence path.

## Memory and persistence boundaries

The local builder uses temporary LangGraph checkpoints for conversation and pending approval state. Keep the process running while using a local conversation. Reconstructing an agent with the same checkpointer can resume an interrupt; restarting this local process does not restore its in-memory checkpoint. The shared runtime's MongoDB checkpointer remains available but has not been tested end-to-end here.

Longer-term approved notes are independent of checkpoints. The local adapter stores them in `.local/tmp/tutor-builder/learner-memory.sqlite3`, outside Git. It survives local process restarts. Notes include source labels; approval permits storage and does not establish the truth of a report. Deletion affects future recall; already supplied notes may remain in an existing session checkpoint/history until that session is removed.

The shared `SessionRuntime` uses `MongoLearnerMemory` with the existing `MONGODB_URI` and `AGENTS_DATABASE`. It stores approved observations in `learner_notes` and audit metadata in `learner_memory_audit`. Compound indexes isolate owner/subject and make approved writes idempotent. TTL indexes expire notes and audit; read filters also exclude expired notes before asynchronous TTL cleanup. This matches the shared architecture without adding a separate database service.

The local builder injects SQLite so the demonstration needs no THM database access. Direct callers of `build_agent` can inject either adapter; its local default uses SQLite or the `LEARNER_MEMORY_PATH` override. SQLite files on independent Pod filesystems do not provide cross-Pod learner memory. Production should use the shared runtime's MongoDB adapter, with its configured credentials/permissions and a live end-to-end test. MongoDB query/index shapes are covered by mocked contract checks; connectivity, TTL execution and distributed behavior have not been tested against a live server here. The adapter methods are `list`, `add`, `delete`, `audit` and `audit_list`.

Model-proposed notes pass through `remember_learning` and native approval before the application performs an idempotent write. They are labeled `tutor_observation`; the model cannot choose an educator or diagnostic provenance label. The local educator form can explicitly approve a sourced observation. Source authenticity in production remains the authenticated adapter's responsibility.

## Quality controls and practical limits

The tutor prompt focuses on one prerequisite, a short unrelated example, one question and no unsupported business rules. Governed replies have a configurable word limit (90 in the example). The reviewer checks factual support, useful intervention and solution proximity. A repair is limited to one attempt. Mechanical checks enforce the word limit, question count, non-echo and no obvious internal labels. Remaining reviewer concerns force educator review even if auto release was otherwise allowed.

These are controls, not a proof of teaching quality or a semantic non-disclosure guarantee. A reviewer can be wrong, especially when using the same small model as the tutor. Educator review is enabled in the demonstration example. It can correct or reject a draft before student publication.

The local builder allows one active generation and retains up to 20 preview sessions. Main, advisor and review calls are separately bounded. Cold CPU inference plus review/repair can take several minutes; the governed local turn timeout is 15 minutes. This is not a student capacity benchmark or a latency service-level objective.

Cancellation does not undo an approved action that already completed. Failure/rejection does not publish an unfinished tutor response. Start a fresh local preview after cancellation or failure. This prototype does not contain a durable cross-process approval inbox, distributed transaction manager or production reviewer authorization layer.

## Verification

The update includes deterministic framework, runtime, approval, isolation, memory, definition and API checks. These execute real LangGraph graphs using scripted models. Browser interaction checks cover export/import, hidden draft, educator edit/release, approved notes, fresh conversations and audit. Learner-note persistence is tested with a separate Python process. None of these tests establish real-model teaching effectiveness, THM routing, MongoDB restart durability, Kubernetes behavior or production capacity.

Local verification completed with 56 deterministic checks passing. Live preview testing exercised specialist consultation, automated review, educator-edited publication, reply rejection and approved learner-note persistence. The tested local model was qwen3:4b-instruct-2507-q4_K_M. Some drafts contained teaching errors that the automatic reviewer missed; educator intervention was necessary. These observations do not establish teaching effectiveness or production readiness.

Implementation follows LangChain's documented subagents-as-tools pattern and LangGraph interrupts:
- https://docs.langchain.com/oss/python/langchain/multi-agent/subagents
- https://docs.langchain.com/oss/python/langgraph/interrupts

For local installation and startup, see `tutor-local-setup.md`.
