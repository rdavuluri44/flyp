# Flyp API with the web client built in. Build context: the repository root.
#   docker build -f modules/flyp-api/Dockerfile .
# Base images pinned by version and digest (resolved 14 December 2026).

FROM node:26.13.1-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5 AS web
WORKDIR /src/modules/web
COPY branding /src/branding
COPY modules/web/package.json modules/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY modules/web ./
ARG FLYP_BRAND_DIR=
RUN npm run build

FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin flyp
WORKDIR /app
COPY modules/flyp-api/requirements.txt ./
RUN pip install --only-binary=:all: -r requirements.txt
COPY modules/flyp-api/alembic.ini ./
COPY modules/flyp-api/migrations ./migrations
COPY modules/flyp-api/flyp_api ./flyp_api
COPY --from=web /src/modules/web/build ./static
COPY LICENSE ./LICENSE
ENV FLYP_STATIC_DIR=/app/static
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=4 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]
# Migrations first, then one worker (the API is small; sessions and challenges live in the database).
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn flyp_api.main:app --host 0.0.0.0 --port 8000 --no-server-header --no-access-log"]
