FROM python:3.9.25-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIPENV_PIPFILE=/app/backend/Pipfile

WORKDIR /app

COPY backend/Pipfile backend/Pipfile.lock ./backend/
RUN pip install pipenv==2025.0.4 \
    && pipenv verify \
    && pipenv sync --system \
    && useradd --system --create-home --user-group app

COPY backend/ ./backend/
COPY db/ ./db/

FROM base AS test
RUN pipenv sync --system --dev
USER app

FROM base AS runtime
USER app
