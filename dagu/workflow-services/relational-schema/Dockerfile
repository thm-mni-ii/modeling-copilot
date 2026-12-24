FROM python:3.12-alpine
WORKDIR /app
COPY relational-schema/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY workflow_io.py ./src/workflow_io.py
COPY relational-schema/src/ ./src/
COPY workflow_server.py ./workflow_server.py
ENTRYPOINT ["python", "/app/src/main.py"]
