# agents

Agent runtime for the Modeling Copilot (LangChain, LangGraph, Deep Agents). Plans: `docs/baseline-plan.md`,
`docs/definition-platform.md`.

## Layout

- `config/models.yaml`: model registry (`fake`, `local`, `router`)
- `definitions/`: shipped agent definitions (YAML); created in the database when missing, edited in the web editor
- `src/modeling_agents/`: settings, models, definitions, registry, tools, mcp_servers, persistence, builder, flow, middleware, runtime, orchestrator

To add a tool, register it in `src/modeling_agents/tools.py`; middleware goes to `src/modeling_agents/middleware/catalog.py`. The
editor builds the form from the configuration schema and offers the new block after the next delivery. Tools of other
services come from MCP servers, which an admin connects in the web application (`/agents/tools`).

## Local run (PowerShell, from repo root)

```powershell
agents/.venv/Scripts/python.exe -m pip install -r agents/requirements.txt
$env:PYTHONPATH = "agents/src"
$env:MONGODB_URI = "mongodb://admin:admin@127.0.0.1:27222/?authSource=admin"
"Hallo" | agents/.venv/Scripts/python.exe -m modeling_agents.runtime.cli --session demo
```

Options: `--definition <id>` (default `baseline-assistant`), `--model <id>` (dev override).

## Environment variables

- `AGENTS_HOME` (default: the `agents/` directory), `MONGODB_URI` (default `mongodb://localhost:27017`), `AGENTS_DATABASE` (default `agents`)
- Model `local`: `LOCAL_MODEL_BASE_URL`, `LOCAL_MODEL`
- Model `router`: `ROUTER_BASE_URL`, `ROUTER_API_KEY`, `ROUTER_MODEL`

## Run the session server

One process serves one session (later: one pod). Environment: `SESSION_ID` (required), `DEFINITION_ID`
(default `baseline-assistant`), `MODEL_ID` (optional dev override), `PORT` (default 8080), plus `MONGODB_URI` and
`AGENTS_DATABASE` as above.

```powershell
$env:SESSION_ID = "demo"
agents/.venv/Scripts/python.exe -m modeling_agents.runtime
```

- `GET /healthz`: status, run state, definition and hash
- `WS /ws?after_seq=<n>`: replays stored events with `seq > n`, then streams live events. Client messages:
  `{"type": "message", "data": {"text": "...", "context": {"task": "...", "diagram": {}}}}` (`context` is optional),
  `{"type": "resume", "data": {"answers": [{"text": "..."}, {"decision": "edit", "args": {}}], "context": {}}}` (`decision`: `approve`,
  `edit` with `args`, `reject` or `respond` with `text`), `{"type": "cancel"}`,
  `{"type": "ping"}`
- Envelope: `{"v": 1, "type", "seq", "ts", "data"}`; `seq` is `null` for transient events

Server events: `ready`*, `pong`*, `error`* (`invalid_message`, `run_in_progress`, `waiting_input`, `nothing_to_answer`),
`message_delta`*, `step_started`* (*transient, not stored*),
`user_message`, `run_started`, `session_status`, `context_snapshot`, `message`, `tool_call`, `tool_result`,
`step`, `input_requested`, `input_received`, `structured_output`, `evaluation` (test only), `run_completed`, `run_cancelled`, `run_failed`.

## Orchestrator

`python -m modeling_agents.orchestrator` (in the cluster: Deployment `agent-orchestrator`). Requires `AGENTS_SERVICE_KEY`
(Bearer token for everything except `/healthz`). Optional: `IDLE_TIMEOUT_SECONDS` (900), `REAPER_INTERVAL_SECONDS` (30),
`POD_NAMESPACE` (`agent-runtime`). Errors: `{"error": {"code", "message"}}` (`unauthorized`, `not_found`, `invalid_state`,
`invalid_request`, `conflict`, `already_exists`, `invalid_definition`).

- `GET|POST /definitions`, `GET /definitions/catalog|published`, `POST /definitions/check`, `GET /definitions/{id}`
- `PUT /definitions/{id}/draft`, `POST /definitions/{id}/publish|archived`, `GET /definitions/{id}/versions/{n}`,
  `POST /definitions/{id}/versions/{n}/activate`; every change needs the current `revision`
- `GET|POST /mcp-servers`, `PUT /mcp-servers/{id}` (needs the current `revision`, loads the tool list again)
- `POST /sessions` `{owner_id, definition_id, test?}` (201; `test` runs the saved draft), `GET /sessions?owner_id=&include_archived=`, `GET /sessions/{id}`
- `POST /sessions/{id}/start|stop|archive|unarchive`, `POST /sessions/drain` (`{"stopped": n}`)
- `GET /sessions/{id}/events?after_seq=`
- `WS /sessions/{id}/ws?after_seq=`: bearer header, proxied to the session pod; close codes 4401 (auth), 4404 (unknown), 4409 (not active)

| Action | From | To |
|---|---|---|
| create / start | -, stopped, failed | starting, then active (pod ready) or failed |
| stop (also idle, drain) | starting, active | stopping, then stopped (after the pod is gone) |
| archive / unarchive | stopped, failed / archived | archived / stopped |
| pod crashed | active | failed |

A maintenance pass (at startup, then every `REAPER_INTERVAL_SECONDS`) deletes orphan pods, resets sessions without pod
to `stopped`, finishes interrupted stops, marks crashed pods `failed` and stops idle sessions.

## Local cluster delivery

```powershell
docker compose up agents-sync
```

Builds `modeling-copilot/agents:v7` when `agents/` changed, imports it into the `desktop-control-plane` kind node,
applies `agents/infra/kubernetes.yaml`, `agents/infra/models.yaml` and `agents/infra/dev/kubernetes.yaml` (namespace `agent-runtime`), creates
the Secret `agent-secrets` from the compose environment, waits for the orchestrator and Ollama (`agent-models`) and
pulls the configured local model once. Nothing is deleted.

NodePorts on the node: `30089` orchestrator (`/healthz`), `30090` Ollama (`/v1/models`).

Tag rule: every code change bumps `modeling-copilot/agents:vN` in `docker-compose.yaml` and in the image and
`AGENTS_IMAGE` entries of `agents/infra/kubernetes.yaml`.

### Secrets for MCP servers

Header values of an MCP server refer to variables with the prefix `MCP_`, for example `Bearer ${MCP_TOKEN}`. They come from
the optional Secret `agent-mcp-secrets`, which the delivery never creates or changes. Put `NAME=value` lines into a file
outside of version control:

```powershell
kubectl -n agent-runtime create secret generic agent-mcp-secrets --from-env-file=.secrets/agent-mcp.env
kubectl -n agent-runtime rollout restart deployment/agent-orchestrator
```

The orchestrator and new session pods read the Secret when they start. Every session pod receives all of its values.

### Local model on an NVIDIA GPU (optional)

The CPU server in the cluster is slow. With an NVIDIA GPU, run Ollama in Docker instead (image about 9 GB):

```powershell
docker compose --profile gpu up -d agents-gpu
docker compose exec agents-gpu ollama pull qwen3:4b-instruct-2507-q4_K_M
$env:LOCAL_MODEL_BASE_URL = "http://host.docker.internal:11434/v1"
$env:LOCAL_MODEL = "qwen3:4b-instruct-2507-q4_K_M"
docker compose up agents-sync
```

`agents-sync` then skips `agents/infra/models.yaml`. Without the two variables it returns to the CPU server.

## Tracing (optional)

Set `PHOENIX_COLLECTOR_ENDPOINT` (e.g. `http://host.docker.internal:6006`) and the session runtime exports LangChain and
LangGraph spans (sessions by `thread_id`, user by owner id) to that Phoenix collector over OTLP HTTP. Unset: tracing is
off and nothing changes. `agents-sync` adds the variable to `agent-secrets` only when it is set in its environment.

```powershell
docker compose --profile observability up -d phoenix   # UI on http://127.0.0.1:6006, data in volume phoenix-data
$env:PHOENIX_COLLECTOR_ENDPOINT = "http://host.docker.internal:6006"
docker compose up agents-sync
```

Langfuse instead (evaluation B2): set `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`; each run then
gets the Langfuse LangChain callback with the session id and owner id. The dev values match the headless init in
`docker-compose.yaml`.

```powershell
docker compose --profile observability up -d langfuse-web   # UI on http://127.0.0.1:3000
$env:LANGFUSE_BASE_URL = "http://host.docker.internal:3000"
$env:LANGFUSE_PUBLIC_KEY = "pk-lf-dev-modeling-agents"
$env:LANGFUSE_SECRET_KEY = "sk-lf-dev-modeling-agents"
docker compose up agents-sync
```

New sessions pick the variables up when they start; running session pods keep their old environment.
