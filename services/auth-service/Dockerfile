FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    POETRY_VERSION=2.2.1 \
    POETRY_VIRTUALENVS_CREATE=false \
    POETRY_NO_INTERACTION=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && pip install --no-cache-dir "poetry==${POETRY_VERSION}" \
    && rm -rf /var/lib/apt/lists/*

COPY services/auth-service/pyproject.toml /app/pyproject.toml
COPY services/auth-service/poetry.lock /app/poetry.lock
COPY services/auth-service/README.md /app/README.md
COPY services/common /app/common

RUN ln -s /app/common /common \
    && poetry install --only main --no-ansi --no-root

RUN apt-get purge -y --auto-remove build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY services/auth-service/app /app/app
COPY services/auth-service/alembic /app/alembic
COPY services/auth-service/alembic.ini /app/alembic.ini
COPY services/auth-service/config.yml /app/config.yml

# Provide placeholder keys; replace with mounted secrets in production.
COPY services/auth-service/keys /app/keys

ENV CONFIG_FILE=/app/config.yml \
    PYTHONPATH=/app
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
