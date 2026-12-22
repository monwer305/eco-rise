# One image definition for every Python service.
# Build context is services/ so the eco-common path dependency (../common) is available:
#   docker build -f services/Dockerfile --build-arg SERVICE=auth-service services

# --- build stage: compilers + Poetry, produces /opt/venv ------------------------------------
FROM python:3.13-slim AS build

ARG SERVICE
ENV PIP_NO_CACHE_DIR=1 \
    POETRY_VERSION=2.4.3 \
    POETRY_VIRTUALENVS_CREATE=false \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH

RUN test -n "$SERVICE" || (echo "--build-arg SERVICE=<name> is required" && exit 1)
# jsonata (activity-service) ships no Python 3.13 wheel and needs a C++ compiler.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
RUN pip install "poetry==${POETRY_VERSION}" && python -m venv /opt/venv

# pyproject.toml declares eco-common at ../common, i.e. /common when the app lives in /app.
COPY common /common
WORKDIR /app
COPY ${SERVICE}/pyproject.toml ${SERVICE}/poetry.lock ./
RUN poetry install --only main --no-root --no-interaction --no-ansi

# --- runtime stage --------------------------------------------------------------------------
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/opt/venv/bin:$PATH \
    CONFIG_FILE=/app/config.yml

ARG SERVICE
COPY --from=build /opt/venv /opt/venv
# eco-common is installed in develop mode, so the venv points at /common.
COPY common /common
WORKDIR /app
COPY ${SERVICE}/app ./app
COPY ${SERVICE}/config.yml ./config.yml

# Fixed numeric uid so Kubernetes can enforce runAsNonRoot.
RUN useradd --system --uid 10001 --no-create-home app
USER 10001

EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --retries=20 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:8000' + os.getenv('HEALTH_PATH', '/health'))"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
