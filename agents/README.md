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
