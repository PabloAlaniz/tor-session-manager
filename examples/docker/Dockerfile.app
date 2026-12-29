# Runs the examples against the `tor` service of docker-compose.yml.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /usr/local/bin/uv

# Dependencies come from the lockfile, with the hashes recorded there.
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
ENV PATH="/src/.venv/bin:$PATH"

COPY examples/docker/compose_demo.py /app/compose_demo.py
CMD ["python", "/app/compose_demo.py"]
