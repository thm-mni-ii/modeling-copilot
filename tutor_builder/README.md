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

For the local model preview, configure `LOCAL_MODEL_BASE_URL` and `LOCAL_MODEL`.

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

The default development configuration contains one local model. Multi-model selection requires additional approved models, capabilities and token prices.

## Integration

`factory.build()` provides the graph construction interface. Native skill files are supplied through `skill_library.files(definition)` when using StateBackend.

The existing THM shared runtime and registries remain unchanged. The builder provides a local development preview; integration with the existing session lifecycle remains separate.
