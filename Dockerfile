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

CMD ["python", "orchestrator.py"]
