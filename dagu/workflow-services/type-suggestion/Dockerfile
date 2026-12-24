# Local builds can reuse a downloaded file: docker build --build-context model=<folder with model.gguf>
FROM scratch AS model
ADD --checksum=sha256:8e30dff3ac4c8434c49a7036fa15564bdbb6044e42bf04550bf1a096ad7e6a52 https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF/resolve/2a8538c2e2d4687953a86c422c7c623cfd022880/gemma-4-E2B-it-Q4_0.gguf /model.gguf

# Build 13642; the prompt and the confidence threshold were measured with exactly this runtime and model.
FROM ghcr.io/ggml-org/llama.cpp@sha256:f023d5250214d4f28efa3edba6d095d8fe60cd8717d18f195135bf51827c4170
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=model /model.gguf /models/model.gguf
COPY workflow_io.py ./src/workflow_io.py
COPY type-suggestion/src/ ./src/
COPY workflow_server.py ./workflow_server.py
ENTRYPOINT ["python3", "/app/src/main.py"]
