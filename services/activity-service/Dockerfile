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

COPY services/activity-service/pyproject.toml /app/pyproject.toml
COPY services/activity-service/poetry.lock /app/poetry.lock
COPY services/activity-service/README.md /app/README.md
COPY services/common /app/common

RUN ln -s /app/common /common \
    && poetry install --only main --no-ansi --no-root

RUN apt-get purge -y --auto-remove build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY services/activity-service/app /app/app
COPY services/activity-service/config.yml /app/config.yml

ENV CONFIG_FILE=/app/config.yml
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
