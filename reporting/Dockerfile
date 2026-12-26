FROM python:3.13-slim AS bundle

COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /bin/uv
WORKDIR /reporting
COPY pyproject.toml uv.lock .python-version generate.py ./
COPY config config
COPY templates templates
RUN uv run --frozen --no-dev python generate.py

FROM apache/superset:6.1.0

USER root
RUN uv pip install psycopg2-binary==2.9.13 Authlib==1.9.0

WORKDIR /app/reporting
COPY --from=bundle /reporting/bundle.zip /reporting/access.json ./
COPY superset_config.py reconcile.py ./

ENV SUPERSET_CONFIG_PATH=/app/reporting/superset_config.py

USER superset
CMD superset db upgrade \
    && superset init \
    && python /app/reporting/reconcile.py \
    && exec gunicorn --bind 0.0.0.0:8088 --workers 2 --threads 4 --timeout 60 'superset.app:create_app()'
