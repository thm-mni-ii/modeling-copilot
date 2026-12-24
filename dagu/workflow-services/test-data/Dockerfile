# Local builds can reuse a downloaded file: docker build --build-context model=<folder with model.gguf>
FROM scratch AS model
ADD --checksum=sha256:676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/4b4a2c1d584be7264f87aac328a1bc739ce81b6c/gemma-4-E4B_q4_0-it.gguf /model.gguf

# Build 13642; the prompts were tried with exactly this runtime.
FROM ghcr.io/ggml-org/llama.cpp@sha256:f023d5250214d4f28efa3edba6d095d8fe60cd8717d18f195135bf51827c4170
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=model /model.gguf /models/model.gguf
COPY workflow_io.py ./src/workflow_io.py
COPY test-data/src/ ./src/
COPY workflow_server.py ./workflow_server.py
ENTRYPOINT ["python3", "/app/src/main.py"]
