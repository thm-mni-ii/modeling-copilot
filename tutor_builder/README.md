# Agent Definition Builder

A reusable Deep Agents architecture for defining and configuring agents, subagents and skills within Modeling Copilot.

## Local development

Requirements: Python 3.11+, Docker and a configured model endpoint.

From the repository root:

```powershell
.\tutor_builder\Run.ps1 -Mode Check
.\tutor_builder\Run.ps1 -Mode Builder
```

Open http://127.0.0.1:8092.

### Local model setup

For a fresh local environment, start Docker Desktop and install the preview model once:

```powershell
docker run -d --name thm-tutor-model -p 127.0.0.1:11434:11434 -v tutor-model-data:/root/.ollama ollama/ollama:0.40.23
docker exec thm-tutor-model ollama pull qwen3:4b-instruct-2507-q4_K_M
.\tutor_builder\Setup-Model.ps1
```

For subsequent sessions, use `docker start thm-tutor-model`.

The default endpoint is `http://127.0.0.1:11434/v1` with model `tutor-preview:4b-16k`. To use an existing compatible endpoint, configure `LOCAL_MODEL_BASE_URL` and `LOCAL_MODEL` instead.

The launcher manages the Python environment and local MongoDB service.

## Configuration

| File | Purpose |
| --- | --- |
| `modeling-tutor.yaml` | Main agent definition |
| `subagents/` | Reusable subagent definitions |
| `skills/` | Agent skill definitions |
| `factory.py` | Deep Agents graph construction |
| `routing.py` | Model selection |
| `routing.yaml` | Model selection policy |
| `verify.py` | Architecture tests |

Agent definitions support YAML and JSON import/export.

## Subagents and skills

Subagents are defined independently in `subagents/` using YAML. Each definition contains its description, system prompt, model configuration and applicable tools and permissions.

Skills are defined in `skills/<name>/SKILL.md` and can be assigned to multiple subagents.

New subagents and skills can be created through the builder without modifying the orchestration code. The main agent delegates tasks through the native Deep Agents task tool.

## Model selection

Models are resolved through the existing THM model registry.

Automatic selection evaluates task complexity and estimated input/output token costs against the candidates configured in `routing.yaml`.

The main model is retained for the conversation. Subagents can inherit it, select a model automatically or use an explicitly configured model.

The default configuration contains one local model, requiring no classifier or cost comparison.

For multi-model selection:

1. Register approved models in `agents/config/models.yaml`.
2. Configure their capability (`simple`, `moderate`, or `complex`) and comparable `input_per_million` and `output_per_million` rates in `routing.yaml`.
3. Set `classifier` to a model ID from the candidate pool.

Automatic selection chooses the lowest estimated cost among models meeting the assessed capability. Actual billing depends on token consumption, including classification and delegation. Models used for delegation must support native tool calling and required tool selection.

## Integration

`factory.build()` provides the graph construction interface. Native skill files are supplied through `skill_library.files(definition)` when using StateBackend.

The existing THM shared runtime and registries remain unchanged. The builder provides a local development preview; integration with the existing session lifecycle remains separate.
