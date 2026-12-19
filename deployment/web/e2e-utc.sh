#!/usr/bin/env bash
# End-to-end check of UTC on the test machine (modules/flyp-api/tests/e2e_utc.py), in a throw-away container of the
# deployed API image on the flyp network, next to demo2's own encrypting client (modules/utc-matrix-crypto/e2e,
# a throw-away container of the deployed encryption worker image). Run as root after deploy.sh with
# FLYP_UTC_TEST_PEOPLE=demo2.
#
#   sudo deployment/web/e2e-utc.sh [--env FILE]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ENV_FILE=/opt/flyp/test/base/flyp-test.env
[[ ${1:-} == --env ]] && ENV_FILE=$2
set -a; . "$ENV_FILE"; set +a
SECRETS=${FLYP_SECRETS:-/opt/flyp/secrets}
CA_DIR=${FLYP_BASE_ROOT:-/opt/flyp/test/base}/ca
rev=$(cat "${FLYP_WEB_ROOT:-/opt/flyp/test/web}/REVISION")
TEST=$SECRETS/web/utc-test
install -d -m 700 "$TEST/crypto"
docker rm -f flyp-utc-e2e-person >/dev/null 2>&1 || true
docker run -d --name flyp-utc-e2e-person --network flyp --user 0 --read-only --tmpfs /tmp --memory 192m \
  -v "$HERE/../../modules/utc-matrix-crypto/e2e:/app/e2e:ro" -v "$TEST:/run/flyp-test:ro" \
  -v "$TEST/crypto:/var/lib/flyp-e2e" \
  -e FLYP_E2E_TOKEN_FILE=/run/flyp-test/demo2-matrix-crypto-token -e FLYP_E2E_KEY_FILE=/run/flyp-test/demo2-crypto-key \
  -e FLYP_E2E_STORE=/var/lib/flyp-e2e/demo2.store \
  "flyp-utc-crypto:${rev:0:12}" node e2e/person.mjs >/dev/null
trap 'docker logs flyp-utc-e2e-person 2>&1 | grep -v "^{" | tail -5; docker stop -t 5 flyp-utc-e2e-person >/dev/null; docker rm flyp-utc-e2e-person >/dev/null' EXIT
docker run --rm --network flyp --user 0 --read-only --tmpfs /tmp \
  -v "$HERE/../../modules/flyp-api/tests:/t:ro" \
  -v "$SECRETS/web/run:/run/flyp:ro" -v "$SECRETS/web/utc-test:/run/flyp-test:ro" -v "$CA_DIR:/ca:ro" \
  -e PYTHONPATH=/app -e FLYP_TEST_DOMAIN="$FLYP_TEST_DOMAIN" \
  -e FLYP_DATABASE_URL='postgresql+asyncpg://flyp_api:{password}@flyp-postgres:5432/flyp_api' \
  -e FLYP_DATABASE_PASSWORD_FILE=/run/flyp/db-password \
  "flyp-api:${rev:0:12}" python /t/e2e_utc.py
