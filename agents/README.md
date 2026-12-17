# agents

Agent runtime for the Modeling Copilot (LangGraph/LangChain). Plan: `docs/baseline-plan.md`.

## Layout

- `config/models.yaml`: model registry (`fake`, `local`, `router`)
- `definitions/`: agent definitions (YAML)
- `src/modeling_agents/`: settings, models, definitions, tools, persistence, builder, middleware, runtime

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
  `{"type": "message", "data": {"text": "..."}}`, `{"type": "cancel"}`, `{"type": "ping"}`
- Envelope: `{"v": 1, "type", "seq", "ts", "data"}`; `seq` is `null` for transient events

Server events: `ready`*, `pong`*, `error`* (`invalid_message`, `run_in_progress`), `message_delta`* (*transient, not stored*),
`user_message`, `run_started`, `session_status`, `context_snapshot`, `message`, `tool_call`, `tool_result`,
`run_completed`, `run_cancelled`, `run_failed`.

## Orchestrator

`python -m modeling_agents.orchestrator` (in the cluster: Deployment `agent-orchestrator`). Requires `AGENTS_SERVICE_KEY`
(Bearer token for everything except `/healthz`). Optional: `IDLE_TIMEOUT_SECONDS` (900), `REAPER_INTERVAL_SECONDS` (30),
`POD_NAMESPACE` (`agent-runtime`). Errors: `{"error": {"code", "message"}}` (`unauthorized`, `not_found`, `invalid_state`,
`invalid_request`).

- `POST /sessions` `{owner_id, definition_id, model_id?}` (201), `GET /sessions?owner_id=&include_archived=`, `GET /sessions/{id}`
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

Builds `modeling-copilot/agents:v2` when `agents/` changed, imports it into the `desktop-control-plane` kind node,
applies `agents/infra/kubernetes.yaml` and `agents/infra/dev/kubernetes.yaml` (namespace `agent-runtime`), creates
the Secret `agent-secrets` from the compose environment, waits for the orchestrator and Ollama (`agent-models`) and
pulls the configured local model once. Nothing is deleted.

NodePorts on the node: `30089` orchestrator (`/healthz`), `30090` Ollama (`/v1/models`).

Tag rule: every code change bumps `modeling-copilot/agents:vN` in `docker-compose.yaml` and in the image and
`AGENTS_IMAGE` entries of `agents/infra/kubernetes.yaml`.
