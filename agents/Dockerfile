FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ src/
COPY config/ config/
COPY definitions/ definitions/
ENV AGENTS_HOME=/app PYTHONPATH=/app/src PYTHONUNBUFFERED=1
RUN useradd --uid 10001 --no-create-home agent
USER 10001
EXPOSE 8080
# Session pods override the command with `python -m modeling_agents.runtime`.
CMD ["python", "-m", "modeling_agents.orchestrator"]
