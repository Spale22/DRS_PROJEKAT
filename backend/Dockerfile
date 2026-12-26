FROM python:3.13.18-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

FROM base AS lock-export
ENV PIPENV_PIPFILE=/app/backend/Pipfile
COPY backend/Pipfile backend/Pipfile.lock ./backend/
RUN python -m pip install pipenv==2025.0.4 \
    && pipenv verify \
    && pipenv requirements --hash > /tmp/runtime-requirements.txt \
    && pipenv requirements --dev --hash > /tmp/test-requirements.txt

FROM base AS dependencies
COPY --from=lock-export /tmp/runtime-requirements.txt /tmp/runtime-requirements.txt
RUN python -m pip install --require-hashes -r /tmp/runtime-requirements.txt \
    && python -m pip check \
    && useradd --system --create-home --user-group app

FROM dependencies AS test-dependencies
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=lock-export /tmp/test-requirements.txt /tmp/test-requirements.txt
RUN python -m pip install --require-hashes -r /tmp/test-requirements.txt \
    && python -m pip check

FROM test-dependencies AS test
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx \
    && rm -rf /var/lib/apt/lists/*
COPY backend/ ./backend/
COPY db/ ./db/
USER app

FROM test-dependencies AS database-test
COPY backend/ ./backend/
COPY db/ ./db/
USER app

FROM dependencies AS runtime
COPY backend/ ./backend/
COPY db/ ./db/
USER app
