#!/usr/bin/env python3
"""Flyp alert relay: Grafana's webhook contact point in, the "Flyp alerts" Matrix room out.

Serious alerts (severity in FLYP_ALERT_NOW_SEVERITIES) are posted at once, firing and resolved; the rest are kept
and posted as one daily summary at FLYP_ALERT_DIGEST_TIME. Every message waits in an outbox on disk until Synapse
takes it, so nothing is lost while chat is down, and a chat outage is itself reported once chat is back.

    relay.py serve                 the service (webhook on :9095/grafana, /health, /metrics)
    relay.py digest --dry-run      print the daily summary as it would be sent now; change nothing
    relay.py digest --send         queue the daily summary now (the service posts it)
    relay.py check                 exit 0 when the chat token works, 3 when chat refuses it, 1 when chat is down

Standard library only. Settings and their ranges: deployment/base/monitoring/README.md. Part of Flyp (AGPL-3.0).
"""
import datetime as dt
import hmac
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zoneinfo
try:
    import fcntl
except ImportError:  # not on Linux: the unit tests do not lock
    fcntl = None
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = os.environ.get('FLYP_ALERT_DATA', '/data')
SECRETS = os.environ.get('FLYP_ALERT_SECRETS', '/run/secrets/alerts')
MATRIX_URL = os.environ.get('FLYP_ALERT_MATRIX_URL', 'http://flyp-synapse:8008').rstrip('/')
SERVER_NAME = os.environ.get('FLYP_ALERT_SERVER_NAME', '')
ROOM_ALIAS = os.environ.get('FLYP_ALERT_ROOM_ALIAS', 'flyp-alerts')
ROOM_NAME = os.environ.get('FLYP_ALERT_ROOM_NAME', 'Flyp alerts')
GRAFANA_URL = os.environ.get('FLYP_ALERT_GRAFANA_URL', '').rstrip('/')
DAY = 86400


def setting_int(name, default, low, high):
    v = os.environ.get(name, '') or str(default)
    if not v.isdigit() or not low <= int(v) <= high:
        raise SystemExit(f'relay: {name}={v} is outside {low}..{high} (see the monitoring README)')
    return int(v)


def settings():
    """Every setting, checked against its range; a bad value stops the relay with a message."""
    members = os.environ.get('FLYP_ALERT_MEMBERS', '').split()
    for m in members:
        if not re.fullmatch(r'[a-z0-9._=/-]{1,64}', m):
            raise SystemExit(f'relay: FLYP_ALERT_MEMBERS has a bad user name: {m!r}')
    at = os.environ.get('FLYP_ALERT_DIGEST_TIME', '') or '08:00'
    if not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', at):
        raise SystemExit(f'relay: FLYP_ALERT_DIGEST_TIME={at} is not HH:MM')
    tz = os.environ.get('FLYP_ALERT_TIMEZONE', '') or 'UTC'
    try:
        zone = dt.timezone.utc if tz == 'UTC' else zoneinfo.ZoneInfo(tz)
    except Exception:
        raise SystemExit(f'relay: FLYP_ALERT_TIMEZONE={tz} is not a time zone name')
    now_sev = (os.environ.get('FLYP_ALERT_NOW_SEVERITIES', '') or 'critical').split()
    empty = (os.environ.get('FLYP_ALERT_DIGEST_EMPTY', '') or 'true').lower()
    if empty not in ('true', 'false'):
        raise SystemExit(f'relay: FLYP_ALERT_DIGEST_EMPTY={empty} is not true or false')
    return {
        'members': members, 'digest_time': at, 'zone': zone, 'now_severities': set(now_sev),
        'digest_empty': empty == 'true',
        'outage_minutes': setting_int('FLYP_ALERT_CHAT_OUTAGE_MINUTES', 2, 1, 60),
        'repeat_hours': setting_int('FLYP_ALERT_STILL_FIRING_HOURS', 12, 1, 168),
    }


# ---------------------------------------------------------------- state on disk (one lock for all files)

class State:
    def __init__(self, folder=None):
        self.folder = folder or DATA
        os.makedirs(self.folder, exist_ok=True)
        self.lock_path = os.path.join(self.folder, '.lock')

    def __enter__(self):
        self.lock = open(self.lock_path, 'a')
        if fcntl:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.data = {k: self._read(k) for k in ('outbox', 'alerts', 'status')}
        return self.data

    def __exit__(self, *exc):
        if exc[0] is None:
            for k, v in self.data.items():
                tmp = os.path.join(self.folder, f'{k}.json.tmp')
                with open(tmp, 'w') as f:
                    json.dump(v, f)
                os.replace(tmp, os.path.join(self.folder, f'{k}.json'))
        if fcntl:
            fcntl.flock(self.lock, fcntl.LOCK_UN)
        self.lock.close()

    def _read(self, key):
        try:
            with open(os.path.join(self.folder, f'{key}.json')) as f:
                return json.load(f)
        except (OSError, ValueError):
            return [] if key == 'outbox' else {}


# ---------------------------------------------------------------- texts (no secrets: scrub what looks like one)

SECRET_LIKE = re.compile(
    r'(?i)((?:password|passwd|secret|token|api[_-]?key|authorization)\s*[=:]\s*)\S+'
    r'|\b(?:mct|mat|syt|glsa|ghp|gho)_[A-Za-z0-9_-]{8,}'
    r'|\bBearer\s+\S+'
    r'|(?<=://)[^/\s:@]+:[^/\s@]+@')


def scrub(text):
    return SECRET_LIKE.sub(lambda m: (m.group(1) or '') + '[hidden]', str(text or ''))[:600]


def when(ts, zone):
    return dt.datetime.fromtimestamp(ts, zone).strftime('%d %b %H:%M %Z')


def parse_time(s):
    try:
        t = dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
        return t.timestamp() if t.year > 1 else None
    except (ValueError, AttributeError):
        return None


def describe(alert):
    labels = alert.get('labels', {})
    ann = alert.get('annotations', {})
    summary = scrub(ann.get('summary') or ann.get('description') or labels.get('alertname', 'alert'))
    return scrub(labels.get('alertname', 'alert')), summary


def message(kind, alert, cfg, now):
    """kind: firing, resolved or still; returns (plain, html)."""
    name, summary = describe(alert)
    sev = scrub(alert.get('labels', {}).get('severity', 'none'))
    start = parse_time(alert.get('startsAt', '')) or now
    head = {'firing': f'FIRING ({sev})', 'resolved': 'RESOLVED', 'still': f'STILL FIRING ({sev})'}[kind]
    tail = {'firing': f'since {when(start, cfg["zone"])}',
            'resolved': f'after {max(1, round((now - start) / 60))} min',
            'still': f'since {when(start, cfg["zone"])}'}[kind]
    plain = f'{head}: {name}: {summary} ({tail})'
    link = GRAFANA_URL and f'{GRAFANA_URL}/alerting/list'
    body = f'<b>{html.escape(head)}</b>: {html.escape(name)}: {html.escape(summary)} ({html.escape(tail)})'
    if link:
        plain += f'\n{link}'
        body += f'<br><a href="{html.escape(link)}">Grafana, Alerting</a>'
    return plain, body


def digest(state, cfg, now):
    """The daily summary of every alert seen in the last 24 hours. Returns (plain, html) or None when empty and
    FLYP_ALERT_DIGEST_EMPTY is false."""
    since = now - DAY
    seen = [a for a in state['alerts'].values() if a['status'] == 'firing' or (a.get('resolved') or 0) >= since]
    firing = sorted((a for a in seen if a['status'] == 'firing'), key=lambda a: a['first'])
    resolved = sorted((a for a in seen if a['status'] != 'firing'), key=lambda a: a['first'])
    day = dt.datetime.fromtimestamp(now, cfg['zone']).strftime('%d %b %Y')
    if not seen and not cfg['digest_empty']:
        return None
    lines = [f'Daily alert summary, {day}: {len(firing)} still firing, {len(resolved)} resolved in the last 24 hours.']
    if not seen:
        lines.append('Nothing to report. (This message also shows that alert delivery works.)')
    for title, group in (('Still firing', firing), ('Resolved', resolved)):
        if group:
            lines.append(f'{title}:')
            for a in group:
                extra = f', resolved {when(a["resolved"], cfg["zone"])}' if a.get('resolved') else ''
                lines.append(f'- [{a["severity"]}] {a["name"]}: {a["summary"]} (since {when(a["first"], cfg["zone"])}'
                             f'{extra}; {a["count"]}x)')
    if GRAFANA_URL:
        lines.append(f'{GRAFANA_URL}/alerting/list')
    plain = '\n'.join(lines)
    return plain, '<br>'.join(html.escape(x) for x in lines)


def queue(state, plain, body, kind):
    state['outbox'].append({'id': uuid.uuid4().hex, 'plain': plain, 'html': body, 'kind': kind, 'queued': time.time()})


def take(state, payload, cfg, now):
    """Grafana's webhook payload into the state: serious alerts queued at once, every alert kept for the digest."""
    for alert in payload.get('alerts', []):
        labels = alert.get('labels', {})
        key = alert.get('fingerprint') or json.dumps(labels, sort_keys=True)
        name, summary = describe(alert)
        sev = labels.get('severity', 'none')
        firing = alert.get('status') == 'firing'
        old = state['alerts'].get(key)
        was_firing = bool(old) and old['status'] == 'firing'
        rec = old or {'first': parse_time(alert.get('startsAt', '')) or now, 'count': 0, 'notified': 0}
        new_episode = firing and not was_firing
        was_resolved = old and old['status'] != 'firing' and old.get('resolved')
        rec.update(name=name, summary=summary, severity=scrub(sev), status='firing' if firing else 'resolved',
                   last=now, resolved=None if firing else (was_resolved or now))
        if new_episode:
            rec['count'] += 1
            if old:
                rec['first'] = parse_time(alert.get('startsAt', '')) or now
        state['alerts'][key] = rec
        if sev in cfg['now_severities']:
            if new_episode:
                queue(state, *message('firing', alert, cfg, now), 'firing')
                rec['notified'] = now
            elif firing and now - rec.get('notified', 0) >= cfg['repeat_hours'] * 3600:
                queue(state, *message('still', alert, cfg, now), 'still')
                rec['notified'] = now
            elif not firing and was_firing:
                queue(state, *message('resolved', alert, cfg, now), 'resolved')


def prune(state, now):
    # Grafana re-sends a firing alert every hour; one not heard of for 3 hours (a test alert, a lost resolution) is
    # taken as over, so it does not stay "still firing" in every summary.
    for a in state['alerts'].values():
        if a['status'] == 'firing' and now - a.get('last', now) > 3 * 3600:
            a.update(status='resolved', resolved=a['last'], summary=a['summary'] + ' (no longer reported by Grafana)')
    for k in [k for k, a in state['alerts'].items() if a['status'] != 'firing' and (a.get('resolved') or 0) < now - 2 * DAY]:
        del state['alerts'][k]


def digest_due(status, cfg, now):
    local = dt.datetime.fromtimestamp(now, cfg['zone'])
    hh, mm = map(int, cfg['digest_time'].split(':'))
    due = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return local >= due and status.get('digest_day') != local.strftime('%Y-%m-%d'), local.strftime('%Y-%m-%d')


# ---------------------------------------------------------------- Matrix client API

class Chat:
    def __init__(self):
        self.token = None

    def load_token(self):
        try:
            with open(os.path.join(SECRETS, 'matrix-token')) as f:
                self.token = f.read().strip() or None
        except OSError:
            self.token = None
        return self.token

    def call(self, method, path, body=None, timeout=10):
        req = urllib.request.Request(MATRIX_URL + path, method=method,
                                     data=None if body is None else json.dumps(body).encode())
        req.add_header('Content-Type', 'application/json')
        if self.token:
            req.add_header('Authorization', 'Bearer ' + self.token)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b'{}')

    def healthy(self):
        try:
            with urllib.request.urlopen(MATRIX_URL + '/health', timeout=5) as r:
                return r.status == 200
        except Exception:
            return False

    def uid(self, name):
        return f'@{name}:{SERVER_NAME}'

    def ensure_room(self, members):
        """The unencrypted room #<alias>, made once; its members follow FLYP_ALERT_MEMBERS (invited or removed)."""
        alias = urllib.parse.quote(f'#{ROOM_ALIAS}:{SERVER_NAME}')
        try:
            room = self.call('GET', f'/_matrix/client/v3/directory/room/{alias}')['room_id']
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            room = self.call('POST', '/_matrix/client/v3/createRoom', {
                'name': ROOM_NAME, 'room_alias_name': ROOM_ALIAS, 'preset': 'private_chat', 'visibility': 'private',
                'topic': 'Alerts from the Flyp test system monitoring (Grafana). Unencrypted on purpose: the relay '
                         'posts without a device key.',
                'invite': [self.uid(m) for m in members]})['room_id']
        r = urllib.parse.quote(room)
        try:
            self.call('GET', f'/_matrix/client/v3/rooms/{r}/state/m.room.encryption/')
            print(f'relay: room {ROOM_ALIAS} is encrypted; the relay cannot post readable alerts there', flush=True)
            return None
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        me = self.call('GET', '/_matrix/client/v3/account/whoami')['user_id']
        state = self.call('GET', f'/_matrix/client/v3/rooms/{r}/members')['chunk']
        have = {m['state_key']: m['content'].get('membership') for m in state}
        want = {self.uid(m) for m in members}
        for u in sorted(want):
            if have.get(u) not in ('join', 'invite'):
                self.call('POST', f'/_matrix/client/v3/rooms/{r}/invite', {'user_id': u})
        for u, ms in sorted(have.items()):
            if u != me and u not in want and ms in ('join', 'invite'):
                self.call('POST', f'/_matrix/client/v3/rooms/{r}/kick',
                          {'user_id': u, 'reason': 'not in the alert group (FLYP_ALERT_MEMBERS)'})
        return room

    def send(self, room, item):
        r = urllib.parse.quote(room)
        self.call('PUT', f'/_matrix/client/v3/rooms/{r}/send/m.room.message/{item["id"]}', {
            'msgtype': 'm.text', 'body': item['plain'], 'format': 'org.matrix.custom.html',
            'formatted_body': item['html']})


# ---------------------------------------------------------------- the service

class Relay:
    def __init__(self, cfg):
        self.cfg = cfg
        self.chat = Chat()
        self.room = None
        self.room_checked = 0
        self.wake = threading.Event()
        self.metrics = {'chat_up': 0, 'token_ok': 0, 'room_ready': 0, 'last_delivery': 0, 'webhooks': 0,
                        'webhook_refused': 0, 'delivery_errors': 0}

    def webhook_token(self):
        try:
            with open(os.path.join(SECRETS, 'webhook-token')) as f:
                return f.read().strip()
        except OSError:
            return ''

    def receive(self, payload):
        with State() as s:
            take(s, payload, self.cfg, time.time())
        self.metrics['webhooks'] += 1
        self.wake.set()  # deliver now, not at the next 15-second round

    def tick(self, now=None):
        now = now or time.time()
        up = self.chat.healthy()
        self.metrics['chat_up'] = int(up)
        with State() as s:
            st = s['status']
            if not up:
                st.setdefault('chat_down_since', now)
            elif st.get('chat_down_since'):
                down = st.pop('chat_down_since')
                if now - down >= self.cfg['outage_minutes'] * 60:
                    text = (f'Chat (Synapse) was unreachable from {when(down, self.cfg["zone"])} to '
                            f'{when(now, self.cfg["zone"])} ({round((now - down) / 60)} min). Alerts raised meanwhile '
                            f'follow; while chat is down, Grafana (Alerting) is the place to look.')
                    s['outbox'].insert(0, {'id': uuid.uuid4().hex, 'plain': text, 'html': html.escape(text),
                                           'kind': 'outage', 'queued': now})
            due, day = digest_due(st, self.cfg, now)
            if due:
                d = digest(s, self.cfg, now)
                if d:
                    queue(s, *d, 'digest')
                st['digest_day'] = day
                st['digest_queued'] = now
            prune(s, now)
        if not up or not self.chat.load_token():
            self.metrics['token_ok'] = 0
            return
        try:
            if not self.room or now - self.room_checked > 3600:
                self.room = self.chat.ensure_room(self.cfg['members'])
                self.room_checked = now
            self.metrics['token_ok'] = 1
        except urllib.error.HTTPError as e:
            self.metrics['token_ok'] = int(e.code not in (401, 403))
            print(f'relay: chat refused the room set-up ({e.code})', flush=True)
            return
        except Exception as e:  # chat went away between the health check and here
            print(f'relay: room set-up failed: {type(e).__name__}', flush=True)
            return
        self.metrics['room_ready'] = int(bool(self.room))
        if self.room:
            self.flush()

    def flush(self):
        while True:
            with State() as s:
                if not s['outbox']:
                    return
                item = s['outbox'][0]
            try:
                self.chat.send(self.room, item)
            except Exception as e:
                self.metrics['delivery_errors'] += 1
                print(f'relay: delivery failed, kept in the outbox: {type(e).__name__}', flush=True)
                return
            with State() as s:
                s['outbox'] = [x for x in s['outbox'] if x['id'] != item['id']]
            self.metrics['last_delivery'] = time.time()

    def prometheus(self):
        with State() as s:
            out = s['outbox']
            st = s['status']
        oldest = min((x['queued'] for x in out), default=time.time())
        m = self.metrics
        lines = [
            ('flyp_alert_relay_chat_up', m['chat_up']), ('flyp_alert_relay_token_ok', m['token_ok']),
            ('flyp_alert_relay_room_ready', m['room_ready']), ('flyp_alert_relay_outbox', len(out)),
            ('flyp_alert_relay_oldest_queued_seconds', round(time.time() - oldest)),
            ('flyp_alert_relay_last_delivery_timestamp_seconds', round(m['last_delivery'])),
            ('flyp_alert_relay_last_digest_timestamp_seconds', round(st.get('digest_queued', 0))),
            ('flyp_alert_relay_webhooks_total', m['webhooks']),
            ('flyp_alert_relay_webhooks_refused_total', m['webhook_refused']),
            ('flyp_alert_relay_delivery_errors_total', m['delivery_errors'])]
        return ''.join(f'{k} {v}\n' for k, v in lines)


def serve(cfg):
    relay = Relay(cfg)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, text='', ctype='text/plain'):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):
            if self.path == '/health':
                return self.reply(200, 'ok\n')
            if self.path == '/metrics':
                return self.reply(200, relay.prometheus(), 'text/plain; version=0.0.4')
            self.reply(404)

        def do_POST(self):
            if self.path != '/grafana':
                return self.reply(404)
            want = relay.webhook_token()
            got = self.headers.get('Authorization', '')
            if not want or not hmac.compare_digest(got.encode(), f'Bearer {want}'.encode()):
                relay.metrics['webhook_refused'] += 1
                return self.reply(401)
            try:
                n = int(self.headers.get('Content-Length', '0'))
                payload = json.loads(self.rfile.read(min(n, 2_000_000)))
            except ValueError:
                return self.reply(400)
            relay.receive(payload)
            self.reply(200, 'kept\n')

    def loop():
        while True:
            try:
                relay.tick()
            except Exception as e:
                print(f'relay: tick failed: {type(e).__name__}: {e}', flush=True)
            relay.wake.wait(15)
            relay.wake.clear()

    threading.Thread(target=loop, daemon=True).start()
    print(f'relay: listening on :9095, {len(cfg["members"])} room member(s), digest at {cfg["digest_time"]} '
          f'{cfg["zone"]}', flush=True)
    ThreadingHTTPServer(('0.0.0.0', 9095), Handler).serve_forever()


def main(argv):
    cfg = settings()
    cmd = argv[1] if len(argv) > 1 else 'serve'
    if cmd == 'serve':
        return serve(cfg)
    if cmd == 'digest' and len(argv) == 3 and argv[2] in ('--dry-run', '--send'):
        with State() as s:
            d = digest(s, cfg, time.time())
            if argv[2] == '--send' and d:
                queue(s, *d, 'digest')
        print(d[0] if d else '(empty summary: nothing would be sent)')
        return 0
    if cmd == 'check':
        chat = Chat()
        if not chat.healthy():
            print('chat: down')
            return 1
        if not chat.load_token():
            print('chat: no token')
            return 3
        try:
            print('chat: token works for', chat.call('GET', '/_matrix/client/v3/account/whoami')['user_id'])
            return 0
        except urllib.error.HTTPError as e:
            print(f'chat: token refused ({e.code})')
            return 3 if e.code in (401, 403) else 1
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
