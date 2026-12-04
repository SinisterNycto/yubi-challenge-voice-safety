FROM python:3.12-slim

WORKDIR /app

COPY src /app/src
COPY policy /app/policy
COPY data /app/data

ENV PYTHONPATH=/app/src

CMD ["python", "-m", "yubi_safety", "run", "--input", "/app/data/sample_traces.jsonl", "--policy", "/app/policy/collection_v1.json", "--out", "/out/report.json"]
