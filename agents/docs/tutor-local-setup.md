# Tutor builder: local setup

Requires Python 3.12. Run commands from the repository root.

## 1. Create the Python environment

```powershell
py -3.12 -m venv agents/.venv
.\agents\.venv\Scripts\python.exe -m pip install -r agents/requirements.txt
```

## 2. Run the automated checks

```powershell
.\agents\Run-Tutor-Demo.ps1 -Mode Check
```

These checks use scripted responses and do not assess real-model tutoring quality.

## 3. Open the builder

```powershell
.\agents\Run-Tutor-Demo.ps1 -Mode Builder
```

Open http://127.0.0.1:8091 and click **Load governed tutor**.
Keep the terminal running.

Definitions can be edited, validated, saved and exported without a model server.
Expand Advanced settings to inspect subagents, approval rules and learner memory.

## 4. Optional: test with the local model

The tested local model is qwen3:4b-instruct-2507-q4_K_M.
The default local model endpoint is http://127.0.0.1:11434/v1.

One way to provide this endpoint is Docker with Ollama:

```powershell
docker run --detach --name thm-tutor-model --publish 127.0.0.1:11434:11434 --volume thm-tutor-models:/root/.ollama ollama/ollama:0.40.23
docker exec thm-tutor-model ollama pull qwen3:4b-instruct-2507-q4_K_M
```

Create the container only once. For later runs, use:
`docker start thm-tutor-model`.

If this container or port already exists, reuse the existing compatible server
rather than creating another container.

Start the builder, send a fictional student message and wait for educator review.
Approve, edit or reject the draft. Inspect the audit and approved learner notes.

## Current limitations

- Model responses and automatic quality reviews can be wrong; human review remains necessary.
- Local conversation checkpoints are temporary.
- Approved learner notes persist in local storage and retain their evidence source.
- The preview is a localhost development tool, not an authenticated public service.
- THM Dynamic Router, live MongoDB and Kubernetes deployment still need infrastructure integration and verification.
- Credentials stay in runtime configuration, outside exported definitions.