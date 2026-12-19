#!/usr/bin/env python3
"""Flyp apps on a server (P3): the shared services and the locked spaces.

Run on the server as root (it writes secrets and starts containers):

    sudo python3 deployment/apps/flyp_apps.py check            # settings, with defaults and ranges
    sudo python3 deployment/apps/flyp_apps.py shared up         # mail front, chat (Synapse + MAS), office
    sudo python3 deployment/apps/flyp_apps.py space new demo1   # one locked space (also: deployment/spaces/new-space)
    sudo python3 deployment/apps/flyp_apps.py space configure demo1
    sudo python3 deployment/apps/flyp_apps.py mail sync         # the mail front's routes for every space
    sudo python3 deployment/apps/flyp_apps.py authentik blueprint
    sudo python3 deployment/apps/flyp_apps.py measure           # memory per space and for the shared services

What it relies on from the base (P3, base part): the Docker network `flyp`, Traefik on it, the shared PostgreSQL
server with its `new-database` script, the test certificate authority, and authentik.

Every setting has a default and an allowed range, here in SETTINGS and nowhere else; the server's settings file
(`/opt/flyp/test/apps/apps.env`, not in the repository) overrides them and is checked against the ranges.
Secrets are made on the server, kept in files of mode 600 under FLYP_SECRETS/apps and never printed.

Parts of the chat configuration and the Stalwart admin calls follow the maintainers' other project
(ERPNext_Owncloud_Stalwart_Integrations: integrations/chat/configure.py, integrations/mail/stalwart_bootstrap.py),
AGPL-3.0-or-later.
"""
import argparse
import base64
import gzip
import ipaddress
import json
import os
import re
import secrets as _secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
APPS = REPO / 'deployment' / 'apps'
TEMPLATE = REPO / 'deployment' / 'spaces' / 'template' / 'compose.yaml'
DEFAULT_SETTINGS_FILE = '/opt/flyp/test/apps/apps.env'

# ---------------------------------------------------------------------------------------------------------------
# Settings: name -> (default, kind, allowed range, what it does). Default None means it must be set on the server.
# Kinds: text, domain, cidr, path, host, int (range (min, max)), choice (tuple of values), memory (range in MB),
# cron (five fields). Shown in the module READMEs; tests/test_flyp_apps.py checks the READMEs list every one.
# ---------------------------------------------------------------------------------------------------------------
SETTINGS = {
    # The test system
    'FLYP_TEST_DOMAIN': (None, 'domain', None, 'Every web address is <app>.<this>; on the FX machine a public wildcard name'),
    'FLYP_HOME_NETWORK': (None, 'cidr', None, 'The only network (besides the spaces) the mail front accepts mail from'),
    'FLYP_MAIL_DOMAIN': ('', 'domain-or-empty', None, 'The Flyp mail domain; empty means FLYP_TEST_DOMAIN'),
    'FLYP_TIME_ZONE': ('UTC', 'text', None, 'Time zone of Paperless and Vikunja'),
    'FLYP_APPS_ROOT': ('/opt/flyp/test/apps', 'path', None, 'Folder of the apps part on the server'),
    'FLYP_SECRETS': ('/opt/flyp/secrets', 'path', None, 'Root-only folder of secrets; the apps use <this>/apps'),
    'FLYP_POSTGRES_HOST': ('flyp-postgres', 'host', None, 'The shared PostgreSQL server on the flyp network'),
    'FLYP_NEW_DATABASE': ('/opt/flyp/test/base/bin/new-database', 'path', None, "The base's script that makes a database and its login"),
    'FLYP_DB_SECRETS': ('/opt/flyp/secrets/db', 'path', None, 'Where that script keeps each database password'),
    'FLYP_CA_CERT': ('/opt/flyp/test/base/ca/flyp-test-ca.crt', 'path', None, "The test certificate authority's public certificate"),
    'FLYP_TRAEFIK_ENTRYPOINT': ('websecure', 'text', None, "Traefik's HTTPS entry point name"),
    'FLYP_AUTH_HOST': ('', 'domain-or-empty', None, 'authentik address; empty means auth.<FLYP_TEST_DOMAIN>'),
    'FLYP_NEW_OIDC_CLIENT': ('/opt/flyp/test/base/bin/new-oidc-client', 'path', None, "The base's script that makes a sign-in client in authentik"),
    'FLYP_OIDC_CLIENT_SECRETS': ('/opt/flyp/secrets/authentik/clients', 'path', None, 'Where that script keeps each client secret'),
    'FLYP_NEW_SPACE_GROUP': ('/opt/flyp/test/base/bin/new-space-group', 'path', None, "The base's script that makes a space's authentik group, its owners and the flyp_space claim"),
    'FLYP_SPACE_GROUP_PREFIX': ('flyp-space-', 'text', None, "Only members of the authentik group <prefix><space> may open a space's apps; empty: any signed-in person (only for a base without space groups)"),
    'FLYP_MAIL_CLAIM': ('flyp_space', 'choice', ('flyp_space', 'preferred_username'), "The sign-in claim a space's mail server takes as the mailbox name: flyp_space (the space's name, set by the base for the space's members) or preferred_username (only a space named after its one owner)"),
    # Mail front
    'FLYP_MAIL_FRONT_BIND': ('0.0.0.0', 'text', None, 'Host address the mail front listens on for SMTP'),
    'FLYP_MAIL_FRONT_SMTP_PORT': (25, 'int', (1, 65535), 'Host port of the mail front (SMTP)'),
    'FLYP_MAIL_PIPE_HOST': ('', 'text', None, 'The rented server that passes mail to and from the internet; empty: no outside mail'),
    # Chat
    'FLYP_CHAT_FEDERATION': ('off', 'choice', ('off', 'on'), 'Chat with other Matrix servers (needs the rented pipe)'),
    'FLYP_CHAT_MAX_UPLOAD_MB': (50, 'int', (1, 2048), 'Largest file a chat message can carry'),
    # Spaces
    'FLYP_SPACE_MAINTENANCE_HOUR': (23, 'int', (0, 23), "Start (UTC) of each Nextcloud's 4-hour night window for heavy jobs such as photo recognition"),
    'FLYP_SPACE_OCR_LANGUAGE': ('eng', 'text', None, "Paperless's text-recognition languages (Tesseract codes joined by +)"),
    'FLYP_SPACE_PAPERLESS_AI': ('true', 'choice', ('true', 'false'), "Paperless's AI features (local embeddings only; no cloud AI)"),
    'FLYP_SPACE_PAPERLESS_AI_CRON': ('10 23 * * *', 'cron', None, 'When Paperless refreshes its AI index'),
    'FLYP_SPACE_PHP_MEMORY_LIMIT': ('512M', 'text', None, "Nextcloud's PHP memory limit"),
    'FLYP_SPACE_UPLOAD_LIMIT': ('4G', 'text', None, 'Largest file uploaded to Nextcloud'),
    'FLYP_SPACE_REDIS_MAXMEMORY': ('64mb', 'text', None, "Cap of each space's Redis"),
    # Memory limits (docker mem_limit), in MB
    'FLYP_MEM_MAIL_FRONT': (256, 'memory', (128, 2048), 'Mail front'),
    'FLYP_MEM_SYNAPSE': (768, 'memory', (256, 8192), 'Synapse'),
    'FLYP_MEM_MAS': (192, 'memory', (64, 1024), 'Matrix Authentication Service'),
    'FLYP_MEM_ONLYOFFICE': (3072, 'memory', (1536, 8192), 'ONLYOFFICE Docs'),
    'FLYP_MEM_SPACE_STALWART': (256, 'memory', (128, 2048), "Each space's Stalwart"),
    'FLYP_MEM_SPACE_REDIS': (96, 'memory', (32, 512), "Each space's Redis"),
    'FLYP_MEM_SPACE_NEXTCLOUD': (768, 'memory', (384, 4096), "Each space's Nextcloud (web)"),
    'FLYP_MEM_SPACE_NEXTCLOUD_CRON': (2048, 'memory', (256, 6144), "Each space's Nextcloud background jobs (photo recognition)"),
    'FLYP_MEM_SPACE_PAPERLESS': (1536, 'memory', (512, 4096), "Each space's Paperless-ngx"),
    'FLYP_MEM_SPACE_VIKUNJA': (128, 'memory', (64, 1024), "Each space's Vikunja"),
    'FLYP_MEM_SPACE_BRIDGE': (128, 'memory', (64, 1024), "Each space's WhatsApp and Telegram bridge (each)"),
}

SPACE_NAME = re.compile(r'^[a-z][a-z0-9]{1,19}$')
DOMAIN = re.compile(r'^(?=.{1,200}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$')
USERNAME = re.compile(r'^[a-z0-9][a-z0-9._-]{0,63}$')
RESERVED_SPACE_NAMES = {'admin', 'auth', 'matrix', 'account', 'office', 'mail', 'front', 'postmaster', 'abuse', 'root'}

# Nextcloud apps, pinned: (app id, version, download, sha256 published by the release).
NEXTCLOUD_APPS = [
    ('notes', '6.1.2', 'https://github.com/nextcloud-releases/notes/releases/download/v6.1.2/notes-v6.1.2.tar.gz',
     'f5ecc32c73f2f2ec9fff9e6246aea23a1b426dbd6436d22955d38e849a40ba59'),
    ('memories', '11.1.4', 'https://github.com/pulsejet/memories/releases/download/v11.1.4/memories.tar.gz',
     '39b5ec6bf175334432e8c409a0484da866fff903c634942ccb3c41809f906353'),
    ('recognize', '13.2.1', 'https://github.com/nextcloud/recognize/releases/download/v13.2.1/recognize-13.2.1.tar.gz',
     'f75c71605e5f08cbb6f58eb890cf896929fb2af04d4307419c91e3b0b381fec2'),
    ('user_oidc', '8.13.0', 'https://github.com/nextcloud-releases/user_oidc/releases/download/v8.13.0/user_oidc-v8.13.0.tar.gz',
     '6f13fa0477144a6812d8648626c64cee91807d1d0b60ca41424543086b9e2775'),
    ('onlyoffice', '10.2.1', 'https://github.com/ONLYOFFICE/onlyoffice-nextcloud/releases/download/v10.2.1/onlyoffice.tar.gz',
     '144998af0610ccd17ee8d7025e2f8001472da03f6dab90ff38039247825e3a9b'),
]

# MAS's id for authentik (a ULID; MAS needs one). Fixed, so authentik's redirect address stays the same.
MAS_UPSTREAM_ID = '01KCHAT0000000000000000000'
BRIDGES = {'whatsapp': {'prefix': 'wa', 'port': 29318, 'label': 'WhatsApp'},
           'telegram': {'prefix': 'tg', 'port': 29317, 'label': 'Telegram'}}
SYNAPSE_UID, MAS_UID, STALWART_UID, WWW_UID, PAPERLESS_UID, VIKUNJA_UID, BRIDGE_UID = 991, 65532, 2000, 33, 1000, 1000, 1337


class SettingError(ValueError):
    pass


def parse_env_file(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        values[key.strip()] = value
    return values


def check_value(name, raw):
    default, kind, allowed, _ = SETTINGS[name]
    value = raw
    if kind in ('int', 'memory'):
        try:
            value = int(str(raw).rstrip('mM') if kind == 'memory' else raw)
        except ValueError:
            raise SettingError('%s must be a whole number' % name)
        low, high = allowed
        if not low <= value <= high:
            raise SettingError('%s must be from %d to %d' % (name, low, high))
    elif kind == 'choice':
        if value not in allowed:
            raise SettingError('%s must be one of %s' % (name, ', '.join(allowed)))
    elif kind == 'domain' or (kind == 'domain-or-empty' and value):
        if not DOMAIN.match(value):
            raise SettingError('%s must be a domain name' % name)
    elif kind == 'cidr':
        try:
            ipaddress.ip_network(value, strict=False)
        except ValueError:
            raise SettingError('%s must be a network such as 192.0.2.0/24' % name)
    elif kind == 'path':
        if not value.startswith('/'):
            raise SettingError('%s must be an absolute path' % name)
    elif kind == 'host':
        if not re.match(r'^[a-z0-9][a-z0-9.-]*$', value):
            raise SettingError('%s must be a host name' % name)
    elif kind == 'cron':
        if len(value.split()) != 5:
            raise SettingError('%s must be a cron expression of five fields' % name)
    elif kind == 'text':
        if '\n' in value or '$' in value:
            raise SettingError('%s may not hold a line break or $' % name)
    return value


def settings(overrides):
    """The effective settings: defaults, then the server's file; each checked against its range."""
    unknown = sorted(set(k for k in overrides if k.startswith('FLYP_')) - set(SETTINGS))
    values = {}
    for name, (default, _, _, _) in SETTINGS.items():
        raw = overrides.get(name, default)
        if raw is None or raw == '' and SETTINGS[name][1] not in ('domain-or-empty', 'text'):
            raise SettingError('%s must be set in the settings file' % name)
        values[name] = check_value(name, raw)
    values['FLYP_MAIL_DOMAIN'] = values['FLYP_MAIL_DOMAIN'] or values['FLYP_TEST_DOMAIN']
    values['FLYP_AUTH_HOST'] = values['FLYP_AUTH_HOST'] or 'auth.' + values['FLYP_TEST_DOMAIN']
    values['FLYP_CHAT_HOST'] = 'matrix.' + values['FLYP_TEST_DOMAIN']
    values['FLYP_CHAT_ACCOUNT_HOST'] = 'account.' + values['FLYP_TEST_DOMAIN']
    values['FLYP_OFFICE_HOST'] = 'office.' + values['FLYP_TEST_DOMAIN']
    # The chat server name is the address people's Matrix IDs end in.
    values['FLYP_CHAT_SERVER_NAME'] = values['FLYP_CHAT_HOST']
    return values, unknown


def compose_env(values, extra=None):
    """The .env a compose project reads: plain settings, memory limits as Docker sizes."""
    out = {}
    for name, value in values.items():
        if name in SETTINGS and SETTINGS[name][1] == 'memory':
            value = '%dm' % value
        out[name] = str(value)
    out.update(extra or {})
    return ''.join('%s=%s\n' % (k, v) for k, v in sorted(out.items()))


def validate_space_name(name):
    if not SPACE_NAME.match(name or ''):
        raise SettingError('A space name is 2 to 20 lower-case letters and digits, starting with a letter')
    if name in RESERVED_SPACE_NAMES:
        raise SettingError('The space name %s is reserved' % name)
    return name


def space_hosts(name, domain):
    return {app: '%s-%s.%s' % (app, name, domain) for app in ('mail', 'files', 'docs', 'tasks')}


def oidc_clients(values, spaces):
    """Every OIDC client the apps need from authentik: id -> (name, redirect addresses, space or None)."""
    d = values['FLYP_TEST_DOMAIN']
    clients = {'flyp-chat': ('Flyp chat', ['https://%s/upstream/callback/%s' % (values['FLYP_CHAT_ACCOUNT_HOST'],
                                                                              MAS_UPSTREAM_ID)], None)}
    for space in spaces:
        hosts = space_hosts(space, d)
        clients['flyp-%s-mail' % space] = ('Mail (%s)' % space, ['https://%s/' % hosts['mail']], space)
        clients['flyp-%s-files' % space] = ('Files (%s)' % space, ['https://%s/apps/user_oidc/code' % hosts['files']], space)
        clients['flyp-%s-docs' % space] = ('Documents (%s)' % space,
                                           ['https://%s/accounts/oidc/authentik/login/callback/' % hosts['docs']], space)
        clients['flyp-%s-tasks' % space] = ('Tasks (%s)' % space, ['https://%s/auth/openid/authentik' % hosts['tasks']], space)
    return clients


def client_secret(values, client_id):
    """A sign-in client's secret, kept by the base's new-oidc-client; empty until the client exists."""
    path = Path(values['FLYP_OIDC_CLIENT_SECRETS']) / client_id
    return path.read_text().strip() if path.exists() else ''


def ensure_space_group(values, space, owners):
    """The space's authentik group with its owners, and the flyp_space claim on its mail client, made by the base's
    new-space-group. It must run before the space's clients are made: new-oidc-client refuses a group that does not
    exist. An unknown owner is reported (the group and the other owners are still made), not fatal."""
    if not values['FLYP_SPACE_GROUP_PREFIX']:
        return 'off (FLYP_SPACE_GROUP_PREFIX empty)'
    script = values['FLYP_NEW_SPACE_GROUP']
    if not Path(script).exists():
        raise RuntimeError('FLYP_SPACE_GROUP_PREFIX is set but the base has no ' + script)
    code = run(script, space, *owners, check=False, quiet=True)
    if code == 2:
        raise RuntimeError('new-space-group refused the space name or the owners')
    return 'made' if code == 0 else 'made; an owner is not an authentik user yet (exit %d)' % code


def ensure_clients(values, spaces):
    """Make (or update) every sign-in client in authentik with the base's script. Returns the client ids."""
    script = values['FLYP_NEW_OIDC_CLIENT']
    if not Path(script).exists():
        return []
    made = []
    for client_id, (name, redirects, space) in sorted(oidc_clients(values, spaces).items()):
        args = [script, client_id, name, redirects[0]]
        for extra in redirects[1:]:
            args += ['--redirect', extra]
        if space and values['FLYP_SPACE_GROUP_PREFIX']:
            args += ['--group', values['FLYP_SPACE_GROUP_PREFIX'] + space]
        run(*args, quiet=True)
        made.append(client_id)
    return made


def issuer(values, client_id):
    return 'https://%s/application/o/%s/' % (values['FLYP_AUTH_HOST'], client_id)


# ---------------------------------------------------------------------------------------------------------------
# Mail: the front and each space's Stalwart
# ---------------------------------------------------------------------------------------------------------------
def space_address_condition(space, domain):
    """True for the space's own address and its plus-addresses (one per shop, for example)."""
    return "(rcpt == '{0}@{1}' || (starts_with(rcpt, '{0}+') && ends_with(rcpt, '@{1}')))".format(space, domain)


def front_rules(spaces, domain, home_network, flyp_network, pipe_host=''):
    """The mail front's RCPT and routing expressions.

    A recipient is accepted only when it is a Flyp address of an existing space and the sender connects from the
    home network or from a space; every other recipient is refused at RCPT (no open relay, no backscatter). Each
    space's address is routed to that space's Stalwart. Anything else (bounces to outside senders) goes to the
    rented pipe when there is one, and otherwise to a route that never delivers, so the test system cannot send
    mail to the internet."""
    for value in (home_network, flyp_network):
        ipaddress.ip_network(value, strict=False)
    networks = "(is_ip_in_cidr(remote_ip, '%s') || is_ip_in_cidr(remote_ip, '%s'))" % (home_network, flyp_network)
    known = ' || '.join(space_address_condition(s, domain) for s in sorted(spaces)) or 'false'
    # A sender address of the Flyp domain is accepted only from a space, so the spaces can trust it (space_spam_rule).
    own_sender = "(is_ip_in_cidr(remote_ip, '%s') || sender_domain != '%s')" % (flyp_network, domain)
    relaying = {'match': {}, 'else': '%s && (%s) && %s' % (networks, known, own_sender)}
    route = {'match': {str(i): {'if': space_address_condition(s, domain), 'then': "'space-%s'" % s}
                       for i, s in enumerate(sorted(spaces))},
             'else': "'pipe'" if pipe_host else "'nowhere'"}
    routes = {'space-%s' % s: {'@type': 'Relay', 'name': 'space-%s' % s, 'description': 'Space %s' % s,
                               'host': 'flyp-space-%s-stalwart' % s, 'port': 25, 'protocol': 'smtp',
                               'implicitTls': False, 'allowInvalidCerts': True}
              for s in spaces}
    if pipe_host:
        routes['pipe'] = {'@type': 'Relay', 'name': 'pipe', 'description': 'The rented pipe to the internet',
                          'host': pipe_host, 'port': 25, 'protocol': 'smtp', 'implicitTls': False,
                          'allowInvalidCerts': False}
    else:
        # Port 9 (discard) on the front itself: nothing listens, so mail waits in the queue and expires.
        routes['nowhere'] = {'@type': 'Relay', 'name': 'nowhere', 'description': 'No outside mail on this system',
                             'host': '127.0.0.1', 'port': 9, 'protocol': 'smtp', 'implicitTls': False,
                             'allowInvalidCerts': False}
    return relaying, route, routes


def space_mail_route(space, domain):
    """A space keeps its own mail and hands everything else to the front."""
    return {'match': {'0': {'if': space_address_condition(space, domain), 'then': "'local'"}}, 'else': "'front'"}


def space_spam_rule(domain, flyp_network):
    """A space files mail from another Flyp space without its spam filter: it comes through the front, which accepts
    a Flyp sender only from a space (front_rules), so SPF and DMARC, which fail for the internal addresses, are not
    a sign of spam there. All other mail is filtered as Stalwart's default does."""
    ipaddress.ip_network(flyp_network, strict=False)
    return {'match': {'0': {'if': "is_ip_in_cidr(remote_ip, '%s') && sender_domain == '%s'" % (flyp_network, domain),
                            'then': 'false'}},
            'else': 'is_empty(authenticated_as)'}


FRONT_ROUTE = {'@type': 'Relay', 'name': 'front', 'description': 'The mail front', 'host': 'flyp-mail-front',
               'port': 25, 'protocol': 'smtp', 'implicitTls': False, 'allowInvalidCerts': True}
KEEP_LISTENERS = {'smtp', 'http'}


class JmapError(RuntimeError):
    def __init__(self, method, result):
        # Error codes and property names only: never the payload, which may hold secrets.
        problems = [p for section in ('notCreated', 'notUpdated', 'notDestroyed')
                    for p in (result.get(section) or {}).values()]
        detail = sorted({str(p.get('type')) for p in problems} | {str(f) for p in problems for f in p.get('properties', [])})
        super().__init__('Stalwart refused %s: %s %s' % (method, result.get('type', ''), ' '.join(detail)))
        self.kind = result.get('type')
        self.bootstrap = 'bootstrap mode' in str(result.get('description', '')).lower()


class Stalwart:
    """Stalwart's admin API (JMAP with the x: objects), as the recovery administrator."""

    def __init__(self, url, credential):
        self.url = url.rstrip('/')
        self.auth = 'Basic ' + base64.b64encode(credential.encode()).decode()

    def call(self, method, arguments):
        body = json.dumps({'using': ['urn:ietf:params:jmap:core'], 'methodCalls': [[method, arguments, 'c']]}).encode()
        request = urllib.request.Request(self.url + '/jmap', data=body,
                                         headers={'Authorization': self.auth, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
        if data[:2] == b'\x1f\x8b':
            data = gzip.decompress(data)
        name, result, _ = json.loads(data)['methodResponses'][0]
        if name == 'error' or result.get('notCreated') or result.get('notUpdated') or result.get('notDestroyed'):
            raise JmapError(method, result)
        return result

    def get(self, kind, ids=None):
        return self.call('x:%s/get' % kind, {'ids': ids} if ids else {})['list']

    def singleton(self, kind, update):
        self.call('x:%s/set' % kind, {'update': {'singleton': update}})

    def live(self):
        try:
            with urllib.request.urlopen(self.url + '/healthz/live', timeout=5):
                return True
        except (OSError, urllib.error.URLError):
            return False

    def in_bootstrap(self):
        try:
            self.get('Domain')
            return False
        except JmapError as error:
            if error.bootstrap or error.kind == 'forbidden':
                return True
            raise


def stalwart_bootstrap(client, container, domain, hostname):
    """First start: leave bootstrap mode with our domain, no certificate request (Traefik ends HTTPS), no DKIM keys
    (the rented pipe signs later), and logs to the container's output. The answer holds a generated administrator
    secret: it is not kept or shown; the recovery administrator (from the env file) stays the way in."""
    if not client.in_bootstrap():
        return False
    client.singleton('Bootstrap', {
        'defaultDomain': domain, 'defaultHostname': hostname, 'requestTlsCertificate': False,
        'generateDkimKeys': False,
        'tracer': {'@type': 'Stdout', 'level': 'info', 'ansi': False, 'enable': True, 'multiline': False,
                   'lossy': False, 'events': {}, 'eventsPolicy': 'exclude'}})
    restart(container, client)
    return True


def restart(container, client):
    docker('restart', container, quiet=True)
    for _ in range(60):
        if client.live():
            return
        time.sleep(1)
    raise RuntimeError(container + ' did not come back after a restart')


def stalwart_listeners(client):
    """Only SMTP (25, from the front or the home network) and the HTTP port behind Traefik (JMAP and admin):
    no IMAP, POP3, ManageSieve or submission. Returns True when a restart is needed."""
    rows = client.get('NetworkListener')
    destroy = [row['id'] for row in rows if row.get('name') not in KEEP_LISTENERS]
    if destroy:
        client.call('x:NetworkListener/set', {'destroy': destroy})
    return bool(destroy)


def stalwart_routes(client, wanted, prefix_owned):
    """Make the Relay routes in `wanted` exist as given; remove our own routes (names matching prefix_owned)
    that are no longer wanted. Returns True when anything changed."""
    rows = {row['name']: row for row in client.get('MtaRoute')}
    changed = False
    for name, value in wanted.items():
        row = rows.get(name)
        if row is None:
            client.call('x:MtaRoute/set', {'create': {name: value}})
            changed = True
        elif any(row.get(k) != v for k, v in value.items() if k != 'name'):
            client.call('x:MtaRoute/set', {'update': {row['id']: {k: v for k, v in value.items() if k != 'name'}}})
            changed = True
    stale = [row['id'] for name, row in rows.items() if prefix_owned(name) and name not in wanted]
    if stale:
        client.call('x:MtaRoute/set', {'destroy': stale})
        changed = True
    return changed


def stalwart_route_expression(client, expression):
    current = client.get('MtaOutboundStrategy', ['singleton'])[0].get('route')
    if current != expression:
        client.singleton('MtaOutboundStrategy', {'route': expression})
        return True
    return False


def configure_front(values, spaces, client):
    domain = values['FLYP_MAIL_DOMAIN']
    stalwart_bootstrap(client, 'flyp-mail-front', 'front.' + domain, 'mx.' + domain)
    restart_needed = stalwart_listeners(client)
    relaying, route, routes = front_rules(spaces, domain, values['FLYP_HOME_NETWORK'], network_subnet(),
                                          values['FLYP_MAIL_PIPE_HOST'])
    changed = stalwart_routes(client, routes, lambda n: n.startswith('space-') or n in ('pipe', 'nowhere'))
    changed = stalwart_route_expression(client, route) or changed
    current = client.get('MtaStageRcpt', ['singleton'])[0].get('allowRelaying')
    if current != relaying:
        client.singleton('MtaStageRcpt', {'allowRelaying': relaying})
        changed = True
    # Stalwart reads listeners, the RCPT rules and routes when it starts (seen on the test system: a changed
    # allowRelaying had no effect until a restart). A restart takes a few seconds; senders retry.
    if restart_needed or changed:
        restart('flyp-mail-front', client)
    return {'spaces_routed': len(spaces), 'changed': changed, 'restarted': restart_needed or changed}


def configure_space_mail(values, space, client, with_signin):
    domain = values['FLYP_MAIL_DOMAIN']
    container = 'flyp-space-%s-stalwart' % space
    stalwart_bootstrap(client, container, domain, 'mail-%s.%s' % (space, values['FLYP_TEST_DOMAIN']))
    restart_needed = stalwart_listeners(client)
    domains = {row['name']: row['id'] for row in client.get('Domain')}
    if domain not in domains:
        made = client.call('x:Domain/set', {'create': {'d': {'name': domain, 'enable': True}}})
        domains[domain] = made['created']['d']['id']
    # Split delivery: the domain is shared by every space, so an address of it that is not this space's mailbox is
    # not refused here ("mailbox does not exist", seen on the test system) but passed on by the route to the front.
    row = next(r for r in client.get('Domain') if r['name'] == domain)
    if row.get('allowRelaying') is not True:
        client.call('x:Domain/set', {'update': {row['id']: {'allowRelaying': True}}})
        restart_needed = True
    spam = space_spam_rule(domain, network_subnet())
    if client.get('MtaStageData', ['singleton'])[0].get('enableSpamFilter') != spam:
        client.singleton('MtaStageData', {'enableSpamFilter': spam})
        restart_needed = True
    accounts = {row['name'] for row in client.get('Account') if row.get('domainId') == domains[domain]}
    if space not in accounts:
        client.call('x:Account/set', {'create': {'a': {'@type': 'User', 'name': space, 'domainId': domains[domain],
                                                       'description': 'Space ' + space, 'roles': {'@type': 'User'}}}})
    restart_needed = stalwart_routes(client, {'front': FRONT_ROUTE}, lambda n: n == 'front') or restart_needed
    restart_needed = stalwart_route_expression(client, space_mail_route(space, domain)) or restart_needed
    signin = 'not yet (authentik not ready)'
    if with_signin:
        client_id = 'flyp-%s-mail' % space
        directory = {'@type': 'Oidc', 'description': 'Flyp sign-in', 'issuerUrl': issuer(values, client_id),
                     # The mailbox is named after the space; the claim must carry that name (see the guide).
                     'claimUsername': values['FLYP_MAIL_CLAIM'], 'claimGroups': None, 'claimName': None,
                     'acceptedAudiences': {client_id: True}, 'opaqueTokenValidation': 'none',
                     'unscopedTokens': 'interoperable', 'skipAudienceValidation': False, 'allowIdTokenClaims': False,
                     'allowInvalidCerts': True, 'trustedProvider': False, 'lenientIssuerMatch': False,
                     'usernameDomain': domain}
        rows = [row for row in client.get('Directory') if row.get('description') == 'Flyp sign-in']
        if rows:
            ident = rows[0]['id']
            client.call('x:Directory/set', {'update': {ident: directory}})
        else:
            ident = client.call('x:Directory/set', {'create': {'d': directory}})['created']['d']['id']
        client.singleton('Authentication', {'directoryId': ident})
        signin = 'through authentik'
    if restart_needed:
        restart(container, client)
    return {'address': '%s@%s' % (space, domain), 'signin': signin}


MAIL_CAPS = ['urn:ietf:params:jmap:core', 'urn:ietf:params:jmap:mail', 'urn:ietf:params:jmap:submission']


class Jmap:
    """A person's JMAP session (mail and submission), as people's apps use it."""

    def __init__(self, url, login, password):
        self.url = url.rstrip('/')
        self.auth = 'Basic ' + base64.b64encode(('%s:%s' % (login, password)).encode()).decode()
        request = urllib.request.Request(self.url + '/jmap/session', headers={'Authorization': self.auth})
        with urllib.request.urlopen(request, timeout=30) as response:
            session = json.load(response)
        self.account = session['primaryAccounts']['urn:ietf:params:jmap:mail']

    def call(self, *calls):
        body = json.dumps({'using': MAIL_CAPS, 'methodCalls': [[m, dict(a, accountId=self.account), str(i)]
                                                               for i, (m, a) in enumerate(calls)]}).encode()
        request = urllib.request.Request(self.url + '/jmap', data=body,
                                         headers={'Authorization': self.auth, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
        if data[:2] == b'\x1f\x8b':
            data = gzip.decompress(data)
        answers = json.loads(data)['methodResponses']
        for name, result, _ in answers:
            if name == 'error' or result.get('notCreated') or result.get('notUpdated'):
                raise JmapError(name, result)
        return [result for _, result, _ in answers]

    def mailboxes(self):
        return {row.get('role'): row['id'] for row in self.call(('Mailbox/get', {}))[0]['list'] if row.get('role')}


def temporary_login(values, space):
    """An app password for the space's mailbox, made by the recovery administrator for a mail check and removed
    by the caller (people themselves have no password: they sign in through authentik)."""
    admin = Stalwart('http://%s:8080' % container_ip('flyp-space-%s-stalwart' % space),
                     'admin:' + secret(values, 'spaces/%s/stalwart-admin' % space))
    account = next(r for r in admin.get('Account') if r.get('name') == space)
    made = admin.call('x:AppPassword/set', {'accountId': account['id'], 'create': {'t': {
        'description': 'Flyp mail check (removed at once)'}}})['created']['t']
    return admin, account['id'], made


def mail_check(values, sender, recipient, seconds=90):
    """Send from one space to another through JMAP submission, as a person's app does, and find the message in
    the recipient's Inbox (not Junk). Returns what was seen; raises when it did not arrive."""
    domain = values['FLYP_MAIL_DOMAIN']
    token = 'flyp-mail-check-' + _secrets.token_hex(6)
    logins = []
    try:
        for space in (sender, recipient):
            logins.append((space,) + temporary_login(values, space))
        def session(space, made):
            return Jmap('http://%s:8080' % container_ip('flyp-space-%s-stalwart' % space),
                        '%s@%s' % (space, domain), made['secret'])
        out, into = session(sender, logins[0][3]), session(recipient, logins[1][3])
        boxes = out.mailboxes()
        identity = out.call(('Identity/get', {}))[0]['list'][0]['id']
        email = out.call(('Email/set', {'create': {'m': {
            'mailboxIds': {boxes['drafts']: True}, 'keywords': {'$draft': True, '$seen': True},
            'from': [{'email': '%s@%s' % (sender, domain)}], 'to': [{'email': '%s@%s' % (recipient, domain)}],
            'subject': token, 'textBody': [{'partId': 'b', 'type': 'text/plain'}],
            'bodyValues': {'b': {'value': 'A mail check between two Flyp spaces.'}}}}}))[0]['created']['m']['id']
        out.call(('EmailSubmission/set', {'create': {'s': {'identityId': identity, 'emailId': email}},
                                          'onSuccessUpdateEmail': {'#s': {'mailboxIds/%s' % boxes['drafts']: None,
                                                                         'mailboxIds/%s' % boxes['sent']: True,
                                                                         'keywords/$draft': None}}}))
        targets = into.mailboxes()
        for _ in range(seconds):
            found = into.call(('Email/query', {'filter': {'subject': token}}))[0]['ids']
            if found:
                boxes_in = into.call(('Email/get', {'ids': found, 'properties': ['mailboxIds']}))[0]['list'][0]['mailboxIds']
                where = 'inbox' if targets.get('inbox') in boxes_in else 'junk' if targets.get('junk') in boxes_in else 'other'
                into.call(('Email/set', {'destroy': found}))
                out.call(('Email/set', {'destroy': [email]}))
                if where != 'inbox':
                    raise RuntimeError('the check message arrived in %s, not the Inbox' % where)
                return {'from': sender, 'to': recipient, 'delivered_to': where}
            time.sleep(1)
        raise RuntimeError('the check message did not arrive within %d s' % seconds)
    finally:
        for space, admin, account_id, made in logins:
            admin.call('x:AppPassword/set', {'accountId': account_id, 'destroy': [made['id']]})


# ---------------------------------------------------------------------------------------------------------------
# Chat: Synapse, MAS and the space bridges
# ---------------------------------------------------------------------------------------------------------------
def homeserver(values, appservice_files, db_password, secrets_):
    server = values['FLYP_CHAT_SERVER_NAME']
    federation = values['FLYP_CHAT_FEDERATION'] == 'on'
    config = {
        'server_name': server,
        'public_baseurl': 'https://%s/' % values['FLYP_CHAT_HOST'],
        'pid_file': '/data/homeserver.pid',
        'listeners': [{'port': 8008, 'type': 'http', 'tls': False, 'x_forwarded': True, 'bind_addresses': ['0.0.0.0'],
                       'resources': [{'names': ['client', 'federation'] if federation else ['client'],
                                      'compress': False}]}],
        'database': {'name': 'psycopg2', 'args': {
            'user': 'flyp_synapse', 'password': db_password, 'dbname': 'flyp_synapse',
            'host': values['FLYP_POSTGRES_HOST'], 'port': 5432, 'cp_min': 2, 'cp_max': 10},
            # The base's script makes databases with the server's default collation, not C.
            'allow_unsafe_locale': True},
        'media_store_path': '/data/media_store',
        'signing_key_path': '/config/signing.key',
        'max_upload_size': '%dM' % values['FLYP_CHAT_MAX_UPLOAD_MB'],
        'report_stats': False,
        'macaroon_secret_key': secrets_['macaroon'],
        'form_secret': secrets_['form'],
        'enable_registration': False,
        'password_config': {'enabled': False},
        'matrix_authentication_service': {'enabled': True, 'endpoint': 'http://flyp-mas:8080/',
                                          'secret': secrets_['mas_shared']},
        'trusted_key_servers': [],
        'allow_public_rooms_over_federation': False,
        'url_preview_enabled': False,
        'app_service_config_files': ['/appservices/' + name for name in appservice_files],
        'serve_server_wellknown': True,
    }
    if not federation:
        config['federation_domain_whitelist'] = []
    return config


def mas_config(values, db_password, secrets_, upstream_secret):
    return {
        'http': {'public_base': 'https://%s/' % values['FLYP_CHAT_ACCOUNT_HOST'],
                 'trusted_proxies': [network_subnet()],
                 'listeners': [{'name': 'web', 'binds': [{'address': '[::]:8080'}],
                                'resources': [{'name': n} for n in ('discovery', 'human', 'oauth', 'compat',
                                                                    'graphql', 'assets')]},
                               {'name': 'internal', 'binds': [{'address': '[::]:8081'}],
                                'resources': [{'name': 'health'}]}]},
        'database': {'uri': 'postgresql://flyp_mas:%s@%s:5432/flyp_mas?sslmode=disable'
                            % (db_password, values['FLYP_POSTGRES_HOST'])},
        'matrix': {'kind': 'synapse', 'homeserver': values['FLYP_CHAT_SERVER_NAME'],
                   'endpoint': 'http://flyp-synapse:8008', 'secret': secrets_['mas_shared']},
        'secrets': {'encryption': secrets_['mas_encryption'], 'keys': [{'kid': 'flyp-1', 'key_file': '/config/signing.pem'}]},
        'passwords': {'enabled': False},
        'account': {'email_change_allowed': False, 'displayname_change_allowed': False,
                    'password_registration_enabled': False, 'password_change_allowed': False,
                    'password_recovery_enabled': False, 'account_deactivation_allowed': False},
        'upstream_oauth2': {'providers': [{
            'id': MAS_UPSTREAM_ID, 'human_name': 'Flyp sign-in', 'issuer': issuer(values, 'flyp-chat'),
            'client_id': 'flyp-chat', 'client_secret': upstream_secret,
            'token_endpoint_auth_method': 'client_secret_basic', 'scope': 'openid profile email',
            'claims_imports': {'skip_confirmation': True,
                               'localpart': {'action': 'require', 'template': '{{ user.preferred_username }}'},
                               'displayname': {'action': 'force', 'template': '{{ user.name }}'},
                               'email': {'action': 'force', 'template': '{{ user.email }}'}}}]},
    }


def bridge_names(kind, space):
    prefix = BRIDGES[kind]['prefix']
    return {'id': '%s-%s' % (prefix, space), 'bot': '%s_%s_bot' % (prefix, space),
            'users': '%s_%s_' % (prefix, space), 'container': 'flyp-space-%s-%s' % (space, kind),
            'database': 'sp_%s_%s' % (space, kind)}


def bridge_config(values, kind, space, owners, tokens, db_password):
    """A mautrix bridge's settings; the bridge fills in every other setting from its own defaults on start."""
    names = bridge_names(kind, space)
    server = values['FLYP_CHAT_SERVER_NAME']
    port = BRIDGES[kind]['port']
    return {
        'homeserver': {'address': 'http://flyp-synapse:8008', 'domain': server, 'software': 'standard'},
        'appservice': {'address': 'http://%s:%d' % (names['container'], port), 'hostname': '0.0.0.0', 'port': port,
                       'id': names['id'], 'as_token': tokens['as'], 'hs_token': tokens['hs'],
                       'bot': {'username': names['bot'], 'displayname': '%s link' % BRIDGES[kind]['label']},
                       'username_template': names['users'] + '{{.}}'},
        'database': {'type': 'postgres', 'uri': 'postgres://%s:%s@%s:5432/%s?sslmode=disable' % (
            names['database'], db_password, values['FLYP_POSTGRES_HOST'], names['database'])},
        # Only the space's own people may use its links.
        'bridge': {'permissions': {'@%s:%s' % (owner, server): 'admin' for owner in owners}},
        'encryption': {'allow': False},
        'logging': {'min_level': 'info', 'writers': [{'type': 'stdout', 'format': 'json'}]},
    }


def bridge_registration(values, kind, space, tokens):
    names = bridge_names(kind, space)
    server = re.escape(values['FLYP_CHAT_SERVER_NAME'])
    return {'id': names['id'], 'url': 'http://%s:%d' % (names['container'], BRIDGES[kind]['port']),
            'as_token': tokens['as'], 'hs_token': tokens['hs'], 'sender_localpart': names['bot'],
            'rate_limited': False, 'de.sorunome.msc2409.push_ephemeral': True, 'receive_ephemeral': True,
            'namespaces': {'users': [{'exclusive': True, 'regex': '^@%s:%s$' % (names['bot'], server)},
                                     {'exclusive': True, 'regex': '^@%s.*:%s$' % (names['users'], server)}],
                           'aliases': [], 'rooms': []}}


def synapse_signing_key():
    """Synapse's format: 'ed25519 <key id> <unpadded base64 of the 32-byte seed>'."""
    key_id = 'a_' + ''.join(_secrets.choice('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ') for _ in range(4))
    return 'ed25519 %s %s\n' % (key_id, base64.b64encode(os.urandom(32)).decode().rstrip('='))


# ---------------------------------------------------------------------------------------------------------------
# Small helpers for the server
# ---------------------------------------------------------------------------------------------------------------
def run(*args, check=True, quiet=False, capture=False, input_=None):
    result = subprocess.run(list(args), check=False, input=input_,
                            stdout=subprocess.PIPE if (quiet or capture) else None,
                            stderr=subprocess.PIPE if quiet else None, text=True)
    if check and result.returncode != 0:
        raise RuntimeError('%s failed (exit %d)' % (' '.join(args[:3]), result.returncode))
    return result.stdout if capture else result.returncode


def docker(*args, **kw):
    return run('docker', *args, **kw)


def network_subnet():
    out = docker('network', 'inspect', 'flyp', '--format', '{{range .IPAM.Config}}{{.Subnet}} {{end}}', capture=True)
    subnets = [s for s in out.split() if ':' not in s]
    if not subnets:
        raise RuntimeError('The flyp network has no IPv4 subnet')
    return subnets[0]


def deploy_extra(values):
    """Values every compose project gets besides the settings. Containers reach https://auth.<domain> through
    Traefik's own name aliases on the flyp network (the base's proxy), not through the server's address."""
    return {'FLYP_NETWORK_SUBNET': network_subnet()}


def container_ip(name):
    out = docker('inspect', '-f', '{{(index .NetworkSettings.Networks "flyp").IPAddress}}', name, capture=True).strip()
    if not out:
        raise RuntimeError(name + ' has no address on the flyp network')
    return out


def write_private(path, data, uid=0, gid=None, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    staged = path.with_name(path.name + '.new')
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w' if isinstance(data, str) else 'wb') as handle:
        handle.write(data)
    os.chmod(staged, mode)
    os.chown(staged, uid, uid if gid is None else gid)
    os.replace(staged, path)


def secret(values, relative, make=lambda: _secrets.token_hex(32)):
    """A secret kept in FLYP_SECRETS/apps/<relative>; made once, never printed."""
    path = Path(values['FLYP_SECRETS']) / 'apps' / relative
    if not path.exists():
        write_private(path, make())
    return path.read_text().strip()


def database(values, name):
    """A database and login of the same name on the shared server, made by the base's script; its password."""
    path = Path(values['FLYP_DB_SECRETS']) / name
    if not path.exists():
        run(values['FLYP_NEW_DATABASE'], name, quiet=True)
    if not path.exists():
        raise RuntimeError('new-database did not leave a password for ' + name)
    return path.read_text().strip()


def env_lines(pairs):
    for key, value in pairs.items():
        if '\n' in str(value) or '$' in str(value):
            raise ValueError('env value of %s cannot hold a line break or $' % key)
    return ''.join('%s=%s\n' % (k, v) for k, v in pairs.items())


def prepare_ca(values):
    """One certificate bundle for the containers: the host's public authorities plus the test system's own."""
    ca = Path(values['FLYP_CA_CERT'])
    bundle = Path(values['FLYP_APPS_ROOT']) / 'ca' / 'bundle.crt'
    bundle.parent.mkdir(parents=True, exist_ok=True)
    data = Path('/etc/ssl/certs/ca-certificates.crt').read_text()
    if ca.exists():
        data += '\n' + ca.read_text()
    bundle.write_text(data)
    os.chmod(bundle, 0o644)
    return ca.exists()


def compose(project_dir, *args):
    return docker('compose', '--project-directory', str(project_dir), '-f', str(Path(project_dir) / 'compose.yaml'),
                  *args)


def base_ready(values):
    """What the apps need from the base helper, each True or False."""
    def running(name):
        out = run('docker', 'inspect', '-f', '{{.State.Health.Status}}{{if not .State.Health}}{{.State.Status}}{{end}}',
                  name, check=False, capture=True) or ''
        return out.strip() in ('healthy', 'running')
    network = run('docker', 'network', 'inspect', 'flyp', check=False, quiet=True) == 0
    return {'network': network, 'postgres': running(values['FLYP_POSTGRES_HOST']),
            'new_database': Path(values['FLYP_NEW_DATABASE']).exists(), 'ca': Path(values['FLYP_CA_CERT']).exists(),
            'authentik': authentik_ready(values)}


def authentik_up(values):
    return https_ok(values, 'https://%s/-/health/live/' % values['FLYP_AUTH_HOST'])


def authentik_ready(values, client_id='flyp-chat'):
    return https_ok(values, issuer(values, client_id) + '.well-known/openid-configuration')


def https_ok(values, url):
    try:
        import ssl
        context = ssl.create_default_context(cafile=values['FLYP_CA_CERT']) if Path(values['FLYP_CA_CERT']).exists() else None
        with urllib.request.urlopen(url, timeout=10, context=context):
            return True
    except Exception:
        return False


def spaces_on_server(values):
    root = Path(values['FLYP_APPS_ROOT']) / 'spaces'
    if not root.is_dir():
        return {}
    return {p.parent.name: json.loads(p.read_text()) for p in sorted(root.glob('*/space.json'))}


# ---------------------------------------------------------------------------------------------------------------
# Shared services
# ---------------------------------------------------------------------------------------------------------------
def write_chat(values, spaces):
    root = Path(values['FLYP_APPS_ROOT']) / 'shared' / 'chat'
    s = {'macaroon': secret(values, 'chat/macaroon'), 'form': secret(values, 'chat/form'),
         'mas_shared': secret(values, 'chat/mas-shared'), 'mas_encryption': secret(values, 'chat/mas-encryption')}
    upstream = client_secret(values, 'flyp-chat')
    synapse_db, mas_db = database(values, 'flyp_synapse'), database(values, 'flyp_mas')
    appservices = root / 'appservices'
    appservices.mkdir(parents=True, exist_ok=True)
    os.chmod(appservices, 0o755)
    files = sorted(p.name for p in appservices.glob('*.yaml'))
    config = homeserver(values, files, synapse_db, s)
    write_private(root / 'synapse' / 'homeserver.yaml', json.dumps(config, indent=1) + '\n', SYNAPSE_UID)
    key = root / 'synapse' / 'signing.key'
    if not key.exists():
        write_private(key, synapse_signing_key(), SYNAPSE_UID)
    os.chown(root / 'synapse', SYNAPSE_UID, SYNAPSE_UID)
    (root / 'synapse-data').mkdir(exist_ok=True)
    os.chown(root / 'synapse-data', SYNAPSE_UID, SYNAPSE_UID)
    write_private(root / 'mas' / 'config.yaml', json.dumps(mas_config(values, mas_db, s, upstream), indent=1) + '\n',
                  MAS_UID)
    pem = root / 'mas' / 'signing.pem'
    if not pem.exists():
        made = run('openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', capture=True)
        write_private(pem, made, MAS_UID)
    os.chown(root / 'mas', MAS_UID, MAS_UID)
    for space, info in spaces.items():
        for kind in BRIDGES:
            tokens = {'as': secret(values, 'spaces/%s/%s-as' % (space, kind)),
                      'hs': secret(values, 'spaces/%s/%s-hs' % (space, kind))}
            registration = bridge_registration(values, kind, space, tokens)
            write_private(appservices / ('%s.yaml' % registration['id']), json.dumps(registration, indent=1) + '\n',
                          SYNAPSE_UID)
    files_now = sorted(p.name for p in appservices.glob('*.yaml'))
    if files_now != files:
        config = homeserver(values, files_now, synapse_db, s)
        write_private(root / 'synapse' / 'homeserver.yaml', json.dumps(config, indent=1) + '\n', SYNAPSE_UID)
    return root


def stack_dir(values, stack):
    """Each shared stack runs from its own folder on the server: the compose file and its .env."""
    target = Path(values['FLYP_APPS_ROOT']) / 'shared' / stack
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(APPS / stack / 'compose.yaml', target / 'compose.yaml')
    (target / '.env').write_text(compose_env(values, deploy_extra(values)))
    return target


def shared_up(values, only=None):
    ready = base_ready(values)
    if not ready['network']:
        raise RuntimeError('The base is not ready: no flyp network yet')
    prepare_ca(values)
    spaces = spaces_on_server(values)
    done = {}
    if only in (None, 'chat') and authentik_up(values):
        done['sign-in clients'] = len(ensure_clients(values, spaces))
    if only in (None, 'mail-front'):
        secret_file = Path(values['FLYP_SECRETS']) / 'apps' / 'mail-front' / 'stalwart.env'
        admin = secret(values, 'mail-front/admin')
        write_private(secret_file, env_lines({'STALWART_RECOVERY_ADMIN': 'admin:' + admin}))
        target = stack_dir(values, 'mail-front')
        for sub in ('etc', 'data'):
            (target / sub).mkdir(exist_ok=True)
            os.chown(target / sub, STALWART_UID, STALWART_UID)
        compose(target, 'up', '-d')
        client = Stalwart('http://%s:8080' % container_ip('flyp-mail-front'), 'admin:' + admin)
        wait_for(client.live, 'the mail front')
        done['mail-front'] = configure_front(values, spaces, client)
    if only in (None, 'office') and ready['postgres'] and ready['new_database']:
        jwt = secret(values, 'office/jwt')
        write_private(Path(values['FLYP_SECRETS']) / 'apps' / 'office' / 'onlyoffice.env',
                      env_lines({'JWT_SECRET': jwt, 'DB_PWD': database(values, 'flyp_onlyoffice')}))
        target = stack_dir(values, 'office')
        compose(target, 'up', '-d')
        done['office'] = 'started'
    if only in (None, 'chat') and ready['postgres'] and ready['new_database']:
        write_chat(values, spaces)
        target = stack_dir(values, 'chat')
        compose(target, 'up', '-d', '--force-recreate')
        done['chat'] = 'started; sign-in ' + ('ready' if ready['authentik'] else 'waits for authentik')
    return done


def wait_for(test, what, seconds=180):
    for _ in range(seconds):
        if test():
            return
        time.sleep(1)
    raise RuntimeError(what + ' did not start')


# ---------------------------------------------------------------------------------------------------------------
# Spaces
# ---------------------------------------------------------------------------------------------------------------
SPACE_FOLDERS = {'stalwart/etc': STALWART_UID, 'stalwart/data': STALWART_UID, 'redis': 999,
                 'nextcloud/html': WWW_UID, 'nextcloud/data': WWW_UID,
                 'paperless/data': PAPERLESS_UID, 'paperless/media': PAPERLESS_UID,
                 'paperless/consume': PAPERLESS_UID, 'paperless/export': PAPERLESS_UID,
                 'vikunja/files': VIKUNJA_UID, 'bridges/whatsapp': BRIDGE_UID, 'bridges/telegram': BRIDGE_UID}


def vikunja_config(values, space, client_secret):
    """Vikunja's sign-in through authentik (its providers can only be set in the configuration file)."""
    return '\n'.join([
        'auth:',
        '  local:',
        '    enabled: false',
        '  openid:',
        '    enabled: true',
        '    providers:',
        '      authentik:',
        '        name: %s' % json.dumps('Flyp sign-in'),
        '        authurl: %s' % json.dumps(issuer(values, 'flyp-%s-tasks' % space)),
        '        clientid: %s' % json.dumps('flyp-%s-tasks' % space),
        '        clientsecret: %s' % json.dumps(client_secret),
        '        scope: %s' % json.dumps('openid profile email'),
        ''])


def paperless_providers(values, space, client_secret):
    return json.dumps({'openid_connect': {'OAUTH_PKCE_ENABLED': True, 'APPS': [{
        'provider_id': 'authentik', 'name': 'Flyp sign-in', 'client_id': 'flyp-%s-docs' % space,
        'secret': client_secret,
        'settings': {'server_url': issuer(values, 'flyp-%s-docs' % space) + '.well-known/openid-configuration'}}]}},
        separators=(',', ':'))


def space_secrets(values, space):
    """The space's env files, written from its secrets and database passwords (all mode 600)."""
    base = Path(values['FLYP_SECRETS']) / 'apps' / 'spaces' / space
    redis = secret(values, 'spaces/%s/redis' % space)
    write_private(base / 'redis.env', env_lines({'REDIS_PASSWORD': redis}))
    write_private(base / 'stalwart.env', env_lines({
        'STALWART_RECOVERY_ADMIN': 'admin:' + secret(values, 'spaces/%s/stalwart-admin' % space)}))
    write_private(base / 'nextcloud.env', env_lines({
        'POSTGRES_PASSWORD': database(values, 'sp_%s_nextcloud' % space),
        'NEXTCLOUD_ADMIN_PASSWORD': secret(values, 'spaces/%s/nextcloud-admin' % space),
        'REDIS_HOST_PASSWORD': redis}))
    write_private(base / 'paperless.env', env_lines({
        'PAPERLESS_DBPASS': database(values, 'sp_%s_paperless' % space),
        'PAPERLESS_SECRET_KEY': secret(values, 'spaces/%s/paperless-key' % space),
        'PAPERLESS_REDIS': 'redis://:%s@flyp-space-%s-redis:6379/1' % (redis, space),
        'PAPERLESS_ADMIN_USER': 'flyp-admin',
        'PAPERLESS_ADMIN_PASSWORD': secret(values, 'spaces/%s/paperless-admin' % space),
        'PAPERLESS_SOCIALACCOUNT_PROVIDERS': paperless_providers(values, space, client_secret(values, 'flyp-%s-docs' % space)),
    }))
    vikunja_secret = secret(values, 'spaces/%s/vikunja-key' % space)
    write_private(base / 'vikunja.env', env_lines({
        'VIKUNJA_DATABASE_PASSWORD': database(values, 'sp_%s_vikunja' % space),
        'VIKUNJA_SERVICE_SECRET': vikunja_secret, 'VIKUNJA_SERVICE_JWTSECRET': vikunja_secret}))
    # Read by Vikunja (uid 1000) inside its container.
    write_private(base / 'vikunja-config.yml',
                  vikunja_config(values, space, client_secret(values, 'flyp-%s-tasks' % space)), VIKUNJA_UID)
    os.chmod(base, 0o711)


def telegram_keys(values):
    """The server's Telegram API id and hash (TELEGRAM_API_ID, TELEGRAM_API_HASH), or None. They come from
    my.telegram.org with a person's phone number, so the set-up never makes them."""
    path = Path(values['FLYP_SECRETS']) / 'apps' / 'telegram-api.env'
    if not path.exists():
        return None
    keys = parse_env_file(path.read_text())
    if keys.get('TELEGRAM_API_ID', '').isdigit() and keys.get('TELEGRAM_API_HASH'):
        return {'api_id': int(keys['TELEGRAM_API_ID']), 'api_hash': keys['TELEGRAM_API_HASH']}
    return None


def space_bridges(values, space, owners):
    root = Path(values['FLYP_APPS_ROOT']) / 'spaces' / space / 'bridges'
    for kind in BRIDGES:
        tokens = {'as': secret(values, 'spaces/%s/%s-as' % (space, kind)),
                  'hs': secret(values, 'spaces/%s/%s-hs' % (space, kind))}
        config = bridge_config(values, kind, space, owners, tokens, database(values, bridge_names(kind, space)['database']))
        if kind == 'telegram' and telegram_keys(values):
            config['network'] = telegram_keys(values)
        # Written at every run (the bridge rewrites it in its own layout on start). The registration file next to
        # it stops the image's start script from generating a registration, which would replace the tokens.
        write_private(root / kind / 'config.yaml', json.dumps(config, indent=1) + '\n', BRIDGE_UID)
        write_private(root / kind / 'registration.yaml',
                      json.dumps(bridge_registration(values, kind, space, tokens), indent=1) + '\n', BRIDGE_UID)
        os.chmod(root / kind, 0o700)
        os.chown(root / kind, BRIDGE_UID, BRIDGE_UID)


def occ(space, *args, check=True, capture=False):
    return docker('exec', '-u', 'www-data', 'flyp-space-%s-nextcloud' % space, 'php', 'occ', '--no-interaction',
                  *args, check=check, quiet=not capture, capture=capture)


INSTALL_APP = r'''set -e
id="$1"; version="$2"; url="$3"; sum="$4"
dir=/var/www/html/custom_apps
current=$(sed -n 's:.*<version>\(.*\)</version>.*:\1:p' "$dir/$id/appinfo/info.xml" 2>/dev/null | head -1)
[ "$current" = "$version" ] && exit 0
tmp=$(mktemp)
curl -fsSL -o "$tmp" "$url"
echo "$sum  $tmp" | sha256sum -c - >/dev/null
rm -rf "$dir/$id"
tar -xzf "$tmp" -C "$dir"
rm -f "$tmp"
'''


def configure_nextcloud(values, space, with_signin):
    container = 'flyp-space-%s-nextcloud' % space
    for app_id, version, url, digest in NEXTCLOUD_APPS:
        docker('exec', '-u', 'www-data', container, 'sh', '-c', INSTALL_APP, 'install', app_id, version, url, digest,
               quiet=True)
        occ(space, 'app:enable', app_id)
    occ(space, 'background:cron')
    # authentik and ONLYOFFICE answer on the flyp network's private addresses; Nextcloud refuses those by default
    # ("violates local access rules", seen on the test system).
    occ(space, 'config:system:set', 'allow_local_remote_servers', '--type=boolean', '--value=true')
    occ(space, 'config:system:set', 'maintenance_window_start', '--type=integer',
        '--value=%d' % values['FLYP_SPACE_MAINTENANCE_HOUR'])
    # Office editing through the shared ONLYOFFICE: the browser opens it at its HTTPS address; Nextcloud and the
    # editor talk to each other on the internal network.
    for key, value in (('DocumentServerUrl', 'https://%s/' % values['FLYP_OFFICE_HOST']),
                       ('DocumentServerInternalUrl', 'http://flyp-onlyoffice/'),
                       ('StorageUrl', 'http://%s/' % container),
                       ('jwt_secret', secret(values, 'office/jwt'))):
        occ(space, 'config:app:set', 'onlyoffice', key, '--value=' + value)
    # Recognize: native TensorFlow (the FX processor has AVX), faces and objects; its heavy jobs keep to the night
    # window above.
    for key, value in (('tensorflow.purejs', 'false'), ('faces.enabled', 'true'), ('imagenet.enabled', 'true'),
                       ('landmarks.enabled', 'true'), ('movinet.enabled', 'false'), ('musicnn.enabled', 'false')):
        occ(space, 'config:app:set', 'recognize', key, '--value=' + value)
    # Recognize's models come from its source archive at the same version (GitHub), once.
    if run('docker', 'exec', container, 'test', '-d', '/var/www/html/custom_apps/recognize/models', check=False) != 0:
        occ(space, 'recognize:download-models')
    if Path(values['FLYP_CA_CERT']).exists():
        docker('cp', values['FLYP_CA_CERT'], container + ':/tmp/flyp-test-ca.crt', quiet=True)
        occ(space, 'security:certificates:import', '/tmp/flyp-test-ca.crt', check=False)
    signin = 'not yet (authentik not ready)'
    if with_signin:
        client_id = 'flyp-%s-files' % space
        occ(space, 'config:app:set', 'user_oidc', 'allow_multiple_user_backends', '--value=1')
        occ(space, 'user_oidc:provider', 'authentik', '--clientid=' + client_id,
            '--clientsecret=' + client_secret(values, client_id),
            '--discoveryuri=' + issuer(values, client_id) + '.well-known/openid-configuration',
            '--mapping-uid=preferred_username', '--unique-uid=0', '--check-bearer=1', '--scope=openid email profile')
        signin = 'through authentik'
    return {'apps': [a[0] + ' ' + a[1] for a in NEXTCLOUD_APPS], 'signin': signin}


def space_new(values, space, owners, kind):
    validate_space_name(space)
    for owner in owners:
        if not USERNAME.match(owner):
            raise SettingError('An owner is an authentik user name: lower-case letters, digits, . _ -')
    ready = base_ready(values)
    missing = [k for k in ('network', 'postgres', 'new_database') if not ready[k]]
    if missing:
        raise RuntimeError('The base is not ready: ' + ', '.join(missing))
    prepare_ca(values)
    root = Path(values['FLYP_APPS_ROOT']) / 'spaces' / space
    for folder, uid in SPACE_FOLDERS.items():
        (root / folder).mkdir(parents=True, exist_ok=True)
        os.chown(root / folder, uid, uid)
    info_path = root / 'space.json'
    info = json.loads(info_path.read_text()) if info_path.exists() else {
        'name': space, 'kind': kind, 'owners': owners, 'created': time.strftime('%Y-%m-%d')}
    info_path.write_text(json.dumps(info, indent=1) + '\n')
    group = 'authentik not answering'
    if authentik_up(values):
        group = ensure_space_group(values, space, info['owners'])
        ensure_clients(values, spaces_on_server(values))
    space_secrets(values, space)
    space_bridges(values, space, info['owners'])
    shutil.copyfile(TEMPLATE, root / 'compose.yaml')
    telegram = telegram_keys(values)
    (root / '.env').write_text(compose_env(values, dict(deploy_extra(values), FLYP_SPACE=space,
                                                        FLYP_SPACE_ROOT=str(root),
                                                        COMPOSE_PROFILES='telegram' if telegram else '')))
    compose(root, 'up', '-d', '--remove-orphans')
    if not telegram:
        # A bridge left from before (or keys removed): stop it rather than let it restart without keys.
        compose(root, '--profile', 'telegram', 'rm', '--stop', '--force', 'telegram')
    result = space_configure(values, space)
    result['group'] = group
    # The front learns the new address, and Synapse the new bridges.
    shared_up(values, 'mail-front')
    if ready['postgres']:
        shared_up(values, 'chat')
    return result


def space_configure(values, space):
    with_signin = authentik_ready(values, 'flyp-%s-files' % space)
    admin = secret(values, 'spaces/%s/stalwart-admin' % space)
    client = Stalwart('http://%s:8080' % container_ip('flyp-space-%s-stalwart' % space), 'admin:' + admin)
    wait_for(client.live, 'the space mail server')
    mail = configure_space_mail(values, space, client, authentik_ready(values, 'flyp-%s-mail' % space))
    wait_for(lambda: run('docker', 'inspect', '-f', '{{.State.Health.Status}}', 'flyp-space-%s-nextcloud' % space,
                         check=False, capture=True).strip() == 'healthy', 'Nextcloud', seconds=900)
    files = configure_nextcloud(values, space, with_signin)
    return {'space': space, 'mail': mail, 'files': files}


# ---------------------------------------------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------------------------------------------
UNITS = {'b': 1, 'kib': 1024, 'kb': 1000, 'mib': 1024 ** 2, 'mb': 1000 ** 2, 'gib': 1024 ** 3, 'gb': 1000 ** 3}


def parse_size(text):
    m = re.match(r'^\s*([\d.]+)\s*([a-zA-Z]+)\s*$', text)
    return float(m.group(1)) * UNITS[m.group(2).lower()] if m else 0.0


def group_of(name):
    m = re.match(r'^flyp-space-([a-z0-9]+)-', name)
    if m:
        return 'space ' + m.group(1)
    if name in ('flyp-mail-front', 'flyp-synapse', 'flyp-mas', 'flyp-onlyoffice'):
        return 'shared apps'
    return None


def measure_rows(lines):
    """`docker stats --no-stream --format '{{.Name}}\t{{.MemUsage}}'` lines -> MB per container and per group."""
    per, groups = {}, {}
    for line in lines:
        if '\t' not in line:
            continue
        name, usage = line.split('\t', 1)
        group = group_of(name.strip())
        if not group:
            continue
        mb = parse_size(usage.split('/')[0]) / 1024 ** 2
        per[name.strip()] = round(mb)
        groups[group] = groups.get(group, 0) + mb
    return per, {k: round(v) for k, v in groups.items()}


def measure():
    out = docker('stats', '--no-stream', '--format', '{{.Name}}\t{{.MemUsage}}', capture=True)
    per, groups = measure_rows(out.splitlines())
    spaces = [v for k, v in groups.items() if k.startswith('space ')]
    result = {'containers_mb': per, 'groups_mb': groups}
    if spaces:
        shared = groups.get('shared apps', 0)
        per_space = max(spaces)
        result['largest_space_mb'] = per_space
        result['spaces_in_16_gb_besides_shared_apps'] = int((16 * 1024 - shared) // per_space)
    return result


# ---------------------------------------------------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--settings', default=DEFAULT_SETTINGS_FILE)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('check')
    shared = sub.add_parser('shared')
    shared.add_argument('action', choices=['up'])
    shared.add_argument('--only', choices=['mail-front', 'chat', 'office'])
    space = sub.add_parser('space')
    space.add_argument('action', choices=['new', 'configure', 'list'])
    space.add_argument('name', nargs='?')
    space.add_argument('--owner', action='append', help='authentik user name (repeat for a family space)')
    space.add_argument('--kind', choices=['user', 'family'], default='user')
    mail = sub.add_parser('mail')
    mail.add_argument('action', choices=['sync', 'check'])
    mail.add_argument('spaces', nargs='*', help='check: the sending and the receiving space')
    auth = sub.add_parser('authentik')
    auth.add_argument('action', choices=['clients', 'list'])
    sub.add_parser('measure')
    sub.add_parser('ready')
    args = parser.parse_args(argv)

    path = Path(args.settings)
    overrides = parse_env_file(path.read_text()) if path.exists() else {}
    try:
        values, unknown = settings(overrides)
    except SettingError as error:
        print(error, file=sys.stderr)
        return 2
    if unknown:
        print('Unknown settings (ignored): ' + ', '.join(unknown), file=sys.stderr)
    if args.command == 'check':
        for name in SETTINGS:
            print('%s=%s' % (name, values[name]))
        return 0
    if args.command == 'ready':
        print(json.dumps(base_ready(values)))
        return 0
    if args.command == 'shared':
        print(json.dumps(shared_up(values, args.only), indent=1))
    elif args.command == 'space':
        if args.action == 'list':
            print(json.dumps(spaces_on_server(values), indent=1))
        elif args.action == 'new':
            owners = args.owner or [args.name]
            print(json.dumps(space_new(values, args.name, owners, args.kind), indent=1))
        else:
            print(json.dumps(space_configure(values, validate_space_name(args.name)), indent=1))
    elif args.command == 'mail':
        if args.action == 'check':
            if len(args.spaces) != 2:
                print('mail check needs the sending and the receiving space', file=sys.stderr)
                return 2
            print(json.dumps(mail_check(values, *[validate_space_name(s) for s in args.spaces])))
        else:
            print(json.dumps(shared_up(values, 'mail-front'), indent=1))
    elif args.command == 'authentik':
        spaces = spaces_on_server(values)
        if args.action == 'list':
            for client_id, (name, redirects, space_) in sorted(oidc_clients(values, spaces).items()):
                print(client_id, ' '.join(redirects))
        else:
            print(json.dumps({'clients': ensure_clients(values, spaces)}, indent=1))
    elif args.command == 'measure':
        print(json.dumps(measure(), indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
