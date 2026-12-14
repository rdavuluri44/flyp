#!/usr/bin/env bash
# Flyp test system: deploy the base stacks from this checkout. Run as root on the test machine.
#
#   sudo deployment/base/deploy.sh [--env FILE] [proxy] [postgres] [authentik] [monitoring]
#
# With no stack named, all four are deployed in that order. Every step is idempotent: secrets are generated only
# when missing and never printed. FILE defaults to FLYP_BASE_ROOT/flyp-test.env (see
# deployment/test/flyp-test.env.example). Layout and order: deployment/README.md.
set -euo pipefail
umask 077

HERE=$(cd "$(dirname "$0")" && pwd)
ENV_FILE=/opt/flyp/test/base/flyp-test.env
stacks=()
while (($#)); do
  case "$1" in
    --env) ENV_FILE=$2; shift 2;;
    proxy|postgres|authentik|monitoring) stacks+=("$1"); shift;;
    *) echo "unknown argument: $1" >&2; exit 2;;
  esac
done
((${#stacks[@]})) || stacks=(proxy postgres authentik monitoring)
[[ $(id -u) == 0 ]] || { echo "deploy.sh: run as root" >&2; exit 2; }
[[ -r $ENV_FILE ]] || { echo "deploy.sh: $ENV_FILE missing (copy deployment/test/flyp-test.env.example)" >&2; exit 2; }
set -a; . "$ENV_FILE"; set +a
: "${FLYP_TEST_DOMAIN:?FLYP_TEST_DOMAIN is not set in $ENV_FILE}"
export FLYP_BASE_ROOT=${FLYP_BASE_ROOT:-/opt/flyp/test/base}
export FLYP_SECRETS=${FLYP_SECRETS:-/opt/flyp/secrets}
export FLYP_ADMIN_EMAIL=${FLYP_ADMIN_EMAIL:-admin@${FLYP_TEST_DOMAIN}}
BIN=$FLYP_BASE_ROOT/bin

range() { # name default low high [unit]: a whole-number setting (with an optional unit suffix) within its range
  local v=${!1:-$2} n; n=${v%"${5:-}"}
  [[ $n =~ ^[0-9]+$ && $v == "$n${5:-}" ]] && ((n >= $3 && n <= $4)) \
    || { echo "deploy.sh: $1=$v is outside $3..$4${5:-} (see the module README)" >&2; exit 2; }
}
range FLYP_SESSION_HOURS 12 1 720
range FLYP_POSTGRES_MAX_CONNECTIONS 200 50 500
range FLYP_METRICS_RETENTION 15d 7 90 d
range FLYP_METRICS_RETENTION_SIZE 4GB 1 20 GB
range FLYP_LOG_RETENTION 336h 168 2160 h
range FLYP_ALERT_CHAT_OUTAGE_MINUTES 2 1 60
range FLYP_ALERT_STILL_FIRING_HOURS 12 1 168
[[ ${FLYP_ALERT_DIGEST_TIME:-08:00} =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] \
  || { echo "deploy.sh: FLYP_ALERT_DIGEST_TIME=$FLYP_ALERT_DIGEST_TIME is not HH:MM (see the module README)" >&2; exit 2; }
[[ -e /usr/share/zoneinfo/${FLYP_ALERT_TIMEZONE:-UTC} ]] \
  || { echo "deploy.sh: FLYP_ALERT_TIMEZONE=$FLYP_ALERT_TIMEZONE is not a time zone name (see the module README)" >&2; exit 2; }

secret() { # file: a random hex secret, created once
  [[ -s $1 ]] || { openssl rand -hex 32 | tr -d '\n' > "$1.tmp" && chmod 600 "$1.tmp" && mv "$1.tmp" "$1"; }
}
env_file() { # file KEY=secret-file ...: an env file built from secret files, mode 600
  local out=$1; shift
  { for pair in "$@"; do printf '%s=%s\n' "${pair%%=*}" "$(cat "${pair#*=}")"; done; } > "$out.tmp"
  chmod 600 "$out.tmp" && mv "$out.tmp" "$out"
}
wait_healthy() { # container [seconds]
  local c=$1 t=${2:-300} s
  for ((i = 0; i < t; i += 5)); do
    s=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$c" 2>/dev/null || true)
    [[ $s == healthy || $s == running ]] && { echo "  $c $s"; return 0; }
    sleep 5
  done
  echo "deploy.sh: $c not healthy after ${t}s (state: ${s:-missing})" >&2; return 1
}
proxy_aliases() { # write the compose override that gives Traefik every HTTPS name as an alias on the flyp network
  # Containers cannot reach the machine's own address on 443 (the host firewall drops it), so a container that calls
  # https://auth.<domain> (OpenID discovery, token calls) is answered by Traefik directly through these aliases.
  # Names: the ones Traefik labels of running containers ask for, plus FLYP_PROXY_NAMES (space-separated).
  local names out=$FLYP_BASE_ROOT/data/proxy-aliases.yml
  names=$( { docker ps -q | xargs -r docker inspect -f '{{range $k, $v := .Config.Labels}}{{$v}}{{"\n"}}{{end}}' \
             | grep -oE "Host\(\`[a-z0-9.-]+\.${FLYP_TEST_DOMAIN//./\\.}\`\)" | sed -E 's/^Host\(`|`\)$//g'
           for n in auth grafana app ${FLYP_PROXY_NAMES:-}; do echo "$n.$FLYP_TEST_DOMAIN"; done; } | sort -u)
  { echo 'services:'; echo '  traefik:'; echo '    networks:'; echo '      flyp:'; echo '        aliases:'
    for n in $names; do echo "          - $n"; done; } > "$out.tmp"
  chmod 644 "$out.tmp" && mv "$out.tmp" "$out"
  echo "  proxy aliases: $(echo $names | wc -w) names"
}
up() { # stack: start it; a changed file (other than a README) in the stack's folder changes FLYP_CONFIG_HASH and recreates its containers
  FLYP_CONFIG_HASH=$(cd "$HERE/$1" && find . -type f ! -name '*.md' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16) \
  docker compose --project-directory "$HERE/$1" -f "$HERE/$1/compose.yml" \
    $([[ $1 == proxy ]] && echo "-f $FLYP_BASE_ROOT/data/proxy-aliases.yml") up -d --remove-orphans; }

install -d -m 755 /opt/flyp /opt/flyp/test "$FLYP_BASE_ROOT" "$BIN" "$FLYP_BASE_ROOT/data"
install -d -m 700 "$FLYP_SECRETS" "$FLYP_SECRETS/base" "$FLYP_SECRETS/db" "$FLYP_SECRETS/authentik"
install -m 755 "$HERE"/bin/* "$BIN/"
docker network inspect flyp >/dev/null 2>&1 || docker network create flyp >/dev/null
rev=$(cat "$HERE/../../REVISION" 2>/dev/null || git -C "$HERE" rev-parse HEAD 2>/dev/null || echo unknown)
echo "$rev" > "$FLYP_BASE_ROOT/REVISION"

for stack in "${stacks[@]}"; do
  echo "== $stack"
  case $stack in
    proxy)
      "$BIN/make-ca"
      proxy_aliases
      up proxy
      wait_healthy flyp-traefik 120;;
    postgres)
      secret "$FLYP_SECRETS/db/postgres"
      env_file "$FLYP_SECRETS/db/postgres.env" POSTGRES_PASSWORD="$FLYP_SECRETS/db/postgres"
      up postgres
      wait_healthy flyp-postgres 180;;
    authentik)
      "$BIN/new-database" authentik
      secret "$FLYP_SECRETS/authentik/secret-key"
      secret "$FLYP_SECRETS/authentik/admin-password"
      env_file "$FLYP_SECRETS/authentik/authentik.env" \
        AUTHENTIK_SECRET_KEY="$FLYP_SECRETS/authentik/secret-key" \
        AUTHENTIK_POSTGRESQL__PASSWORD="$FLYP_SECRETS/db/authentik" \
        AUTHENTIK_BOOTSTRAP_PASSWORD="$FLYP_SECRETS/authentik/admin-password"
      install -d -m 700 -o 1000 -g 1000 "$FLYP_SECRETS/authentik/blueprints"
      install -d -m 700 "$FLYP_SECRETS/authentik/clients"
      up authentik
      wait_healthy flyp-authentik-server 600
      wait_healthy flyp-authentik-worker 600
      # Mark the local administrator as the backup door (the only account the sign-in flow asks for a password).
      docker exec -i flyp-authentik-worker ak shell >/dev/null 2>&1 <<'PY' || { echo "deploy.sh: could not mark the backup door" >&2; exit 1; }
from authentik.core.models import User
u = User.objects.get(username="akadmin")
if u.attributes.get("flyp_backup_door") is not True:
    u.attributes["flyp_backup_door"] = True
    u.save()
PY
      echo "  backup door: akadmin";;
    monitoring)
      "$BIN/new-oidc-client" grafana Grafana "https://grafana.${FLYP_TEST_DOMAIN}/login/generic_oauth" \
        --group "${FLYP_MONITORING_GROUP:-Flyp admins}" --group "authentik Admins" --launch "https://grafana.${FLYP_TEST_DOMAIN}/"
      secret "$FLYP_SECRETS/base/grafana-admin-password"
      install -d -m 700 "$FLYP_SECRETS/base/alerts"
      secret "$FLYP_SECRETS/base/alerts/webhook-token"
      env_file "$FLYP_SECRETS/base/grafana.env" \
        GF_SECURITY_ADMIN_PASSWORD="$FLYP_SECRETS/base/grafana-admin-password" \
        GF_AUTH_GENERIC_OAUTH_CLIENT_SECRET="$FLYP_SECRETS/authentik/clients/grafana" \
        FLYP_ALERT_RELAY_TOKEN="$FLYP_SECRETS/base/alerts/webhook-token"
      # The alert room's people: the members of the alert group in authentik, plus FLYP_ALERT_EXTRA_MEMBERS.
      FLYP_ALERT_MEMBERS=$( { docker exec -i -e G="${FLYP_ALERT_GROUP:-${FLYP_MONITORING_GROUP:-Flyp admins}}" \
          flyp-authentik-worker ak shell 2>/dev/null <<'PY' | sed -n 's/^member //p'
import os
from authentik.core.models import Group
for g in Group.objects.filter(name=os.environ["G"]):
    for u in g.users.filter(is_active=True):
        print("member", u.username)
PY
        for m in ${FLYP_ALERT_EXTRA_MEMBERS:-}; do echo "$m"; done; } | sort -u | tr '\n' ' ')
      export FLYP_ALERT_MEMBERS=${FLYP_ALERT_MEMBERS% }
      echo "  alert room members: $(wc -w <<<"$FLYP_ALERT_MEMBERS")"
      "$BIN/flyp-alert-account"
      install -d -m 755 "$FLYP_BASE_ROOT/data/textfile" "$FLYP_BASE_ROOT/data/state" "$FLYP_BASE_ROOT/data/uptime"
      install -m 644 "$HERE/monitoring/systemd/"*.service "$HERE/monitoring/systemd/"*.timer /etc/systemd/system/
      { printf 'FLYP_BASE_ROOT=%s\nFLYP_ZFS_POOLS=%s\nFLYP_COPY_UNIT=%s\nFLYP_SMART_DEVICES=%s\n' \
          "$FLYP_BASE_ROOT" "${FLYP_ZFS_POOLS-copies}" "${FLYP_COPY_UNIT:-flyp-ssd-copy.service}" "${FLYP_SMART_DEVICES:-}"
        printf 'FLYP_TEST_DOMAIN=%s\nFLYP_UPTIME_SPACES="%s"\nFLYP_SPACES_DIR=%s\nFLYP_UPTIME_EXTRA="%s"\n' \
          "$FLYP_TEST_DOMAIN" "${FLYP_UPTIME_SPACES:-}" "${FLYP_SPACES_DIR:-/opt/flyp/test/apps/spaces}" \
          "${FLYP_UPTIME_EXTRA:-}"; } > /etc/default/flyp-host-metrics
      chmod 644 /etc/default/flyp-host-metrics
      systemctl daemon-reload
      systemctl enable --now flyp-host-metrics.timer flyp-smart-metrics.timer >/dev/null
      systemctl start flyp-host-metrics.service flyp-smart-metrics.service
      up monitoring
      for c in flyp-prometheus flyp-grafana flyp-loki flyp-alloy flyp-node-exporter flyp-cadvisor flyp-alert-relay; do
        wait_healthy "$c" 300
      done
      "$BIN/flyp-alert-rules" "$HERE/monitoring/prometheus/rules.yml"
      # A token chat no longer accepts (chat's database was reset) is replaced once.
      rc=0; docker exec flyp-alert-relay python -I /app/relay.py check >/dev/null || rc=$?
      if ((rc == 3)) && [[ $(docker inspect -f '{{.State.Running}}' flyp-mas 2>/dev/null) == true ]]; then
        "$BIN/flyp-alert-account" --renew
        docker restart flyp-alert-relay >/dev/null
      fi
      echo "  alert relay: $(docker exec flyp-alert-relay python -I /app/relay.py check || true)";;
  esac
done
echo "deployed: ${stacks[*]} at $(cat "$FLYP_BASE_ROOT/REVISION" 2>/dev/null || echo 'unknown revision')"
