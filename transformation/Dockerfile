FROM python:3.13-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /bin/uv

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV UV_PYTHON_DOWNLOADS=0

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev --no-install-project


FROM python:3.13-slim

RUN useradd --create-home --uid 1000 app

WORKDIR /app

COPY --from=build --chown=app:app /app /app

RUN chown app:app /app

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

USER app

CMD ["dbt", "build", "--project-dir", ".", "--profiles-dir", "."]
