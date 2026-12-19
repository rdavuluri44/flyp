#!/usr/bin/env bash
# Flyp test system: deploy the Flyp API and web client from this checkout. Run as root on the test machine, after
# the base stacks (proxy, postgres) are up.
#
#   sudo deployment/web/deploy.sh [--env FILE]
#
# FILE defaults to /opt/flyp/test/base/flyp-test.env (see deployment/test/flyp-test.env.example); only
# FLYP_TEST_DOMAIN and FLYP_SECRETS are read from it. Secrets are generated on the machine when missing and never
# printed. Steps: deployment/web/README.md.
set -euo pipefail
umask 077

HERE=$(cd "$(dirname "$0")" && pwd)
ENV_FILE=/opt/flyp/test/base/flyp-test.env
while (($#)); do
  case "$1" in
    --env) ENV_FILE=$2; shift 2;;
    *) echo "unknown argument: $1" >&2; exit 2;;
  esac
done
[[ $(id -u) == 0 ]] || { echo "deploy.sh: run as root" >&2; exit 2; }
[[ -r $ENV_FILE ]] || { echo "deploy.sh: $ENV_FILE missing" >&2; exit 2; }
set -a; . "$ENV_FILE"; set +a
: "${FLYP_TEST_DOMAIN:?FLYP_TEST_DOMAIN is not set in $ENV_FILE}"
export FLYP_SECRETS=${FLYP_SECRETS:-/opt/flyp/secrets}
export FLYP_WEB_ROOT=${FLYP_WEB_ROOT:-/opt/flyp/test/web}
BASE_BIN=${FLYP_BASE_ROOT:-/opt/flyp/test/base}/bin
API_UID=10001  # the user inside the image (modules/flyp-api/Dockerfile)

rev=$(cat "$HERE/../../REVISION" 2>/dev/null || git -C "$HERE" rev-parse HEAD 2>/dev/null || echo unknown)
export FLYP_WEB_REVISION=${rev:0:12}

[[ -x $BASE_BIN/new-database ]] || { echo "deploy.sh: $BASE_BIN/new-database missing (deploy the base first)" >&2; exit 1; }
docker network inspect flyp >/dev/null 2>&1 || { echo "deploy.sh: docker network flyp missing" >&2; exit 1; }

echo "== database"
"$BASE_BIN/new-database" flyp_api

echo "== secrets"
install -d -m 700 "$FLYP_SECRETS/web"
install -d -m 700 "$FLYP_SECRETS/web/run" && chown "$API_UID:$API_UID" "$FLYP_SECRETS/web/run"
for name in server-secret utc-internal; do
  [[ -s $FLYP_SECRETS/web/$name ]] || {
    openssl rand -hex 32 | tr -d '\n' > "$FLYP_SECRETS/web/$name.tmp"
    mv "$FLYP_SECRETS/web/$name.tmp" "$FLYP_SECRETS/web/$name"
  }
done
# The encryption worker's crypto store (one file per space), written by the container user only.
install -d -m 700 "$FLYP_SECRETS/web/utc-crypto" && chown "$API_UID:$API_UID" "$FLYP_SECRETS/web/utc-crypto"
# The container runs as an unprivileged user: it gets its own read-only copies, readable only by that user.
for pair in "db-password=$FLYP_SECRETS/db/flyp_api" "server-secret=$FLYP_SECRETS/web/server-secret" \
            "utc-internal=$FLYP_SECRETS/web/utc-internal"; do
  target=$FLYP_SECRETS/web/run/${pair%%=*}
  install -m 400 "${pair#*=}" "$target" && chown "$API_UID:$API_UID" "$target"
done

echo "== UTC access to each space's mail and chat"
FLYP_TEST_DOMAIN=$FLYP_TEST_DOMAIN FLYP_SECRETS=$FLYP_SECRETS python3 "$HERE/utc_access.py" ${FLYP_UTC_TEST_PEOPLE:+--test-people $FLYP_UTC_TEST_PEOPLE}

echo "== logs of the running containers, kept before they are recreated"
install -d -m 700 /var/log/flyp/web
for c in flyp-api flyp-utc flyp-utc-crypto; do
  if docker inspect "$c" >/dev/null 2>&1; then
    docker logs "$c" 2>&1 | gzip > "/var/log/flyp/web/$c-$(date -u +%Y%m%dT%H%M%SZ).log.gz" || true
  fi
done
find /var/log/flyp/web -name '*.log.gz' -mtime +30 -delete

echo "== build and start ($FLYP_WEB_REVISION)"
docker compose --project-directory "$HERE" -f "$HERE/compose.yml" build
docker compose --project-directory "$HERE" -f "$HERE/compose.yml" up -d --remove-orphans

for ((i = 0; i < 120; i += 5)); do
  s=$(docker inspect -f '{{.State.Health.Status}}' flyp-api 2>/dev/null || true)
  [[ $s == healthy ]] && break
  sleep 5
done
[[ $s == healthy ]] || { echo "deploy.sh: flyp-api not healthy (state: ${s:-missing})" >&2; exit 1; }
sleep 5
for c in flyp-utc flyp-utc-crypto; do
  [[ $(docker inspect -f '{{.State.Running}}' $c 2>/dev/null) == true ]] || { echo "deploy.sh: $c not running" >&2; exit 1; }
done
install -d -m 755 "$FLYP_WEB_ROOT"
echo "$rev" > "$FLYP_WEB_ROOT/REVISION"
echo "flyp-api healthy at https://app.$FLYP_TEST_DOMAIN (revision $rev)"
