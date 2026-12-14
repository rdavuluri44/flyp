#!/usr/bin/env bash
# End-to-end check of UTC on the test machine (modules/flyp-api/tests/e2e_utc.py), in a throw-away container of the
# deployed API image on the flyp network. Run as root after deploy.sh with FLYP_UTC_TEST_PEOPLE=demo2.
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
exec docker run --rm --network flyp --user 0 --read-only --tmpfs /tmp \
  -v "$HERE/../../modules/flyp-api/tests:/t:ro" \
  -v "$SECRETS/web/run:/run/flyp:ro" -v "$SECRETS/web/utc-test:/run/flyp-test:ro" -v "$CA_DIR:/ca:ro" \
  -e PYTHONPATH=/app -e FLYP_TEST_DOMAIN="$FLYP_TEST_DOMAIN" \
  -e FLYP_DATABASE_URL='postgresql+asyncpg://flyp_api:{password}@flyp-postgres:5432/flyp_api' \
  -e FLYP_DATABASE_PASSWORD_FILE=/run/flyp/db-password \
  "flyp-api:${rev:0:12}" python /t/e2e_utc.py
