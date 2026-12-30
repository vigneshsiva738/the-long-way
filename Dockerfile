# Image = API + static client served from one origin.
# Build context: repository root (docker build -t thelongway/api:1.0.0 .)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY server/requirements.txt ./server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt

COPY server ./server
COPY client ./client

# Non-root runtime user
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/server/data \
    && chown -R appuser:appuser /app
USER appuser

ENV DATA_DIR=/app/server/data \
    CLIENT_DIR=/app/client \
    SERVE_FRONTEND=true \
    ENVIRONMENT=production

WORKDIR /app/server
EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://localhost:8001/api/v1/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "2", "--proxy-headers"]
