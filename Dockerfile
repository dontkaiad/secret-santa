# syntax=docker/dockerfile:1

# ---- stage 1: build the frontend ------------------------------------------------
FROM node:20.18.0-alpine3.20 AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- stage 2: the app ------------------------------------------------------------
FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# An unprivileged user: the app never needs root, and writes nothing to disk.
RUN groupadd --system --gid 10001 santa \
 && useradd --system --uid 10001 --gid santa --home-dir /app --shell /usr/sbin/nologin santa

WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY scripts ./scripts
COPY --from=frontend /build/dist ./frontend/dist
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 0555 /usr/local/bin/docker-entrypoint.sh

USER santa
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]

ENTRYPOINT ["docker-entrypoint.sh"]
# ONE worker, on purpose. Reminders run as a background task inside the process and
# the notification claims assume a single sender loop; with several workers every
# reminder tick would run once per worker. Scale the box, not the worker count.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
