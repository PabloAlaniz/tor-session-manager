# Runs the examples against the `tor` service of docker-compose.yml.
FROM python:3.13-slim

WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

COPY examples/docker/compose_demo.py /app/compose_demo.py
CMD ["python", "/app/compose_demo.py"]
