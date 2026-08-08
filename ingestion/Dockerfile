FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.24 /uv /bin/uv

RUN useradd --create-home --uid 1000 app
WORKDIR /app

# Install locked runtime deps only (no dev group) into /app/.venv.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN chown -R app /app
ENV PATH="/app/.venv/bin:$PATH"
USER app

# DAGSTER_HOME must exist and be writable: dagster keeps run/event storage
# there. Default is SQLite on this path, which suits a single replica.
# DAGSTER_HOME is where dagster looks for dagster.yaml and writes compute
# logs; the repo ships dagster.yaml, so point it at the app directory itself
ENV DAGSTER_HOME=/app

# the daemon is what fires schedules; `dagster dev` would also serve the UI but
# is explicitly not for production
CMD ["dagster-daemon", "run"]
