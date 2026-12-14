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

FROM base AS application
COPY --from=lock-export /tmp/runtime-requirements.txt /tmp/runtime-requirements.txt
RUN python -m pip install --require-hashes -r /tmp/runtime-requirements.txt \
    && useradd --system --create-home --user-group app

COPY backend/ ./backend/
COPY db/ ./db/

FROM application AS test
COPY --from=lock-export /tmp/test-requirements.txt /tmp/test-requirements.txt
RUN python -m pip install --require-hashes -r /tmp/test-requirements.txt \
    && python -m pip check
USER app

FROM application AS runtime
USER app
