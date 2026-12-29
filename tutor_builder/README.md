# Agent Definition Builder

Developer-facing architecture for Modeling Copilot. The builder composes native Deep Agents definitions, previews them with the existing THM model/tool registries, and supports independently reusable specialist definitions and native Agent Skills.

**Scope:** architecture and local validation, not a production student UI or a replacement for the existing THM session service. The example specialists are illustrative; their pedagogical behavior is not a finished curriculum.

## Architecture

1. A developer defines the main agent and attaches reusable **subagents** (specialist agents). Each subagent may use independently authored native **skills** (instruction documents).
2. The first student message enters the model-selection layer. Automatic selection chooses from the approved, configured model pool; manual selection bypasses routing.
3. The selected model is retained for that conversation. A new conversation selects independently.
4. The main agent delegates to the relevant specialist through Deep Agents' native `task` tool. The tutoring factory requires a native task call on the first model call when declared specialists are attached. The model—not a Python subject lookup—selects the specialist using the system prompt and each description. The single-specialist developer preview relays one successful native task result directly to the student, skipping a redundant coordinator generation. The reusable factory defaults to normal native multi-agent coordination.
5. For a subagent, an explicit model override takes priority; omission inherits the main model; automatic selection evaluates the actual delegated task through LangChain's native model-call middleware.
6. Execution details report native tool results and observed model selections separately.

The teaching prompts are configuration, not orchestration code. The required first task call is implemented through LangChain's native ModelRequest.tool_choice, exposing only the native task tool for that first call. A provider must support named tool choice; if it ignores it or returns a non-declared specialist, the preview reports an error instead of presenting a direct answer as successful delegation. The preview also verifies that a declared specialist actually returned a successful native task result before presenting the final answer. With `relay_single_task=True`, a native LangChain before_model hook matches the actual successful task response, persists its text unchanged as the final conversation message, and ends the graph rather than asking the coordinator to generate a second response. This reduces redundant inference and prevents an otherwise successful tutor answer from being replaced by a coordinator acknowledgement. It neither fabricates a tool result nor hardcodes the subagent name. The reusable graph factory defaults to `relay_single_task=False` for integrations requiring multi-step delegation or synthesis; the preview sets it to true for its single-specialist workflow. A batch of multiple task calls follows normal native execution. Semantic selection still depends on the model. The learning preview is intended for student requests covered by declared specialists; if an application needs direct answers or uncovered-topic clarification, the factory supports require_initial_task=False for that integration.

## Files

| File | Responsibility |
|---|---|
| `factory.py` | Validates and resolves the native-shaped definition; constructs the graph using `create_deep_agent`. |
| `routing.py` / `routing.yaml` | Configurable complexity assessment and estimated token-cost selection over THM registry IDs. |
| `subagents/*.yaml` | Independent, reusable native subagent templates. |
| `skills/<name>/SKILL.md` | Native Agent Skills instruction documents. |
| `skill_library.py` | Loads and validates skill documents; maps selected sources to native StateBackend files. |
| `modeling-tutor.yaml` | Complete main-agent example with attached subagent snapshots and skill source references. |
| `server.py` / `index.html` | Loopback developer preview, configuration transport and conversation-scoped checkpoints. |
| `preview_models.py` | Compatibility profile for the laptop model only; the reusable factory uses THM's model registry directly. |
| `diagnostics.py` / `verify.py` | Execution evidence and scripted architecture tests. |

### Definition contract

Main agent fields: `name`, `model`, `system_prompt`, `tools`, `subagents`, `permissions`.

Subagent fields: `name`, `description`, `model` (optional), `system_prompt`, `tools`, `permissions`, `skills` (optional).

Subagents are independently delegated agents; skills are native Agent Skills documents, not agents or permission lists. The exported definition uses Deep Agents' native `subagents` and per-subagent `skills` source paths. An export includes each subagent's full definition but references skills by source path; keep the referenced `SKILL.md` files with the project when moving an export. No provider secrets are exported.

Model IDs (including the builder's reserved `auto` value) are serialized as strings and resolved to native chat-model objects before invoking `create_deep_agent`. `auto` is a builder model-resolution alias, **not** a built-in Deep Agents model identifier. A concrete ID must exist in the THM model registry. An omitted subagent `model` inherits the selected main model. Omitted subagent permissions inherit the main rules; an explicit empty list removes them. Omitted subagent tools inherit the main additional tools; an explicit empty list adds none. Built-in native tools are not disabled by an empty additional-tools list. Deep Agents can also supply its own general-purpose subagent; the required initial task middleware rejects a first call to an undeclared specialist. Prompt-guided choice still depends on the model and subsequent native execution follows the system prompt.

The permission list controls native filesystem tools, not arbitrary tools or all infrastructure access. The example main permission denies writes under `/reference/**` and `/skills/**`; it is not a confirmed THM production policy.

## Extend subagents and skills

**Subagents:** choose New subagent to enter a name, description, system prompt, model and settings. Export the individual YAML into `subagents/` to make it reusable; use the Subagent library to attach an existing definition. Full agent YAML import/export retains every attached subagent. For example:

```yaml
name: normalization_tutor
description: Guide students on functional dependencies and normalization.
model: auto
system_prompt: Guide the learner using small examples.
tools: []
skills:
- /skills/explain-concept/
```

**Skills:** choose New skill to enter a name, description and instructions. Save skill writes a new native `skills/<name>/SKILL.md` document without overwriting existing files. Developers can also author or edit these files directly, then reload the builder. Attach a skill using the Skills checkboxes inside Subagent settings. The example `explain-concept` is assigned to the coding subagent for illustration; it is not an extra agent.

A native skill document:

```markdown
---
name: explain-concept
description: Explain an unfamiliar concept using a short example.
---
Define the concept and give one short example.
```

Skill names use lowercase letters, numbers and hyphens. The native SDK reads frontmatter to discover skills and exposes their descriptions to the assigned subagent; the model can load the full instructions using native `read_file` when needed. This is native progressive disclosure, not a second model call or a separate task agent. Actual skill use depends on the model. The same document can be attached to multiple subagents. These are instructions, not access control; filesystem permissions remain separate.

The physical file `skills/<name>/SKILL.md` is copied into the session's virtual StateBackend at `/skills/<name>/<name>/SKILL.md`, so each selectable source can be independently attached. Preview execution passes `skill_library.files(definition)` as the native `files` input; a consumer of `factory.build()` using StateBackend must do the same, or supply an equivalent native backend layout. The session identity includes the selected skill document contents so changed instructions start a separate checkpoint. The source documents are not modified by graph execution. The reference library stores individual standalone SKILL.md documents; additional skill resource files are not included by this preview.

The default main definition embeds three illustrative subagent snapshots. Changing a catalog entry does not silently change those snapshots; update the example YAML when changing its default configuration. No Python topic lookup needs to change when another subagent is added. The preview's new-skill save is a local developer action, not an agent write. The clean handover package includes the shipped source only; review/commit additional developer-created skills separately.

## Model selection and cost policy

Model resolution uses the existing `agents/config/models.yaml` and `modeling_agents.models.create_chat_model()`, not a duplicate provider registry. The original model IDs are `fake` (test-only), `local` and `router`. The actual capability and billing behavior of THM's external router have not been verified.

- Main model: Automatic or a concrete registry ID.
- Subagent model: Automatic, Inherit main model, or a concrete registry ID.
- Automatic selection uses only explicitly enabled candidates in `routing.yaml`.
- With a single candidate it is used directly, without a classifier call or price comparison.
- With multiple candidates, the configured classifier LLM assesses complexity (simple, moderate or complex); the resolver selects the lowest estimated token charge among candidates meeting that capability. The classifier returns a complexity label, never an arbitrary model ID. Estimates use both input and output rates with a rough input-token estimate and a fixed 512-token answer budget; actual usage, latency and quality are not guaranteed. Classification also consumes tokens; compare measured total usage (including classification and delegation) before claiming savings.
- The main route is pinned in the preview's MongoDB session record. Start a new conversation to reassess the main model. Automatic subagents are routed from their actual delegated task and reuse that choice for subsequent model calls within that delegated task.
- Registry entries other than test-only providers are available as manual choices. Existing definitions containing fake can still be imported for testing; fake is not offered in normal model dropdowns. A missing model credential, invalid classification or missing suitable candidate produces an explicit error rather than silently switching providers.

The shipped policy enables **local only** and contains no invented provider prices. THM maintainers can enable multiple approved entries, by editing `routing.yaml` or setting `TUTOR_ROUTING_CONFIG` to an external policy file:

1. Configure each approved model ID and its endpoint in THM's existing model registry (credentials via environment variables).
2. Add each ID as a candidate with `capability` (`simple`, `moderate`, or `complex`), `input_per_million` and `output_per_million`. Use real comparable price rates in the same currency per million tokens, supplied by the team. Rates can remain null only for a single candidate; no price comparison is made in that case.
3. Set `classifier` to an economical, approved candidate ID capable of returning the required complexity label.
4. Restart and test actual model capability and billing. The default local-only demo cannot prove paid-model cost savings.

No student input is sent to another provider by the default shipped policy. For a shared deployment, review the entire candidate pool for data handling and approved endpoints. A manual selection of an external registry ID intentionally uses its configured provider.

## Local development

From the repository root with Docker Desktop and the previously configured local model running:

```powershell
.\tutor_builder\Run.ps1 -Mode Check
.\tutor_builder\Run.ps1 -Mode Builder
```

The check uses deterministic model fixtures, native graph execution, an isolated temporary test database, native skill discovery/read checks, direct-answer relay and follow-up checks, and a scripted API test. For a database-free check, run `python -m tutor_builder.verify --offline` with the preview dependencies, `AGENTS_HOME`, and the repository and `agents/src` on PYTHONPATH. It does not access hosted models. The launcher checks MongoDB against the repository configuration. The builder runs at http://127.0.0.1:8092. Use fictional learner IDs only; the unauthenticated preview is intentionally loopback-only.

For quick verification, select Automatic for the main agent and automatic for an attached subagent, submit a simple SQL question, and inspect **Execution details**. With the default one-model pool, the main/subagent selection is local and the native task result should show the appropriate SQL specialist. Manual selection and inheritance can be tested using `local`; a real comparison between cheap and capable models requires a configured multi-model pool.

## Handover and integration boundary

The THM shared runtime, model registry and tool registry are unmodified. Keep the Git contribution limited to the architecture source and documentation; do not commit virtual environments, credentials, database data or local model files. `factory.build()` is the graph construction boundary; `routing.choose_model()` and `SubagentModelMiddleware` resolve model choices before native model calls. The preview's conversation route cache and checkpointer are integration examples, not changes to THM's session lifecycle. The laptop-specific profile is separate from the factory; the team should verify model/tool compatibility and configure applicable limits when integrating with its session service. The factory exposes `main_call_limit` and `subagent_call_limit` (preview defaults 12 and 4) using native LangChain model-call limits, without adding custom attributes to an exported YAML definition. The legacy shared runtime's `create_agent`/definition schema does not yet directly consume this Deep Agents definition. THM maintainers must agree where the new graph construction and session selection are integrated. If the external THM router already offers the required cost-aware routing, its real capabilities should be evaluated before deploying a second routing policy.

The previous preview-only memory, approval, saved-definition and scripted demo endpoints have been removed from the builder. The underlying MongoDB collections are not deleted. Local preview and configured-model selection are implemented; production integration, live multi-model billing/capability, and teaching quality remain outside this verification.
