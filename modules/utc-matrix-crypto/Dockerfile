# Flyp UTC encryption worker (matrix-js-sdk with the Rust crypto). Build context: the repository root.
#   docker build -f modules/utc-matrix-crypto/Dockerfile .
# Base image pinned by version and digest (the same Node.js image the web client is built with).

FROM node:26.13.1-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5
ENV NODE_ENV=production NPM_CONFIG_UPDATE_NOTIFIER=false
WORKDIR /app
COPY modules/utc-matrix-crypto/package.json modules/utc-matrix-crypto/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
COPY modules/utc-matrix-crypto/src ./src
COPY LICENSE ./LICENSE
USER 10001:10001
EXPOSE 8010
# Small heap: one device per space, a few rooms each.
CMD ["node", "--max-old-space-size=160", "src/main.mjs"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:8010/health').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"]
