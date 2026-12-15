#!/usr/bin/env python3
"""Give the UTC service its way into each space's mail and chat, on the test machine. Run as root by deploy.sh.

For every space the apps part made (`<apps root>/spaces/*/space.json`):

* **Mail:** the space's mail server administrator may act as the space's mailbox (Stalwart's `<mailbox>%admin`
  login). Its secret, made by the apps part, is copied for the API's container user only.
* **Chat (a person's own space):** the space's Matrix device. The owner is registered in the Matrix Authentication
  Service (linked to their authentik account, so a later browser sign-in is the same Matrix user), and a device
  token (`FLYPUTC<SPACE>`) is issued once and kept in the secret store.
* **Chat (a family space):** the space has its own Matrix account named after the space (`@<space>:<server>`, like
  its mailbox `<space>@<domain>`), registered without a sign-in link (nobody signs in as it), with the same kind of
  device token. Refused when an authentik person has that name.
* **End-to-end encryption:** each space's device runs in the encryption worker (`flyp-utc-crypto`), whose crypto
  store is encrypted with a per-space store key made here once (`crypto-key`, 32 random bytes; never rotated, or the
  store cannot be opened). `spaces.json` names the worker for every space with chat.
* **Attachments (Nextcloud):** the account attachments are filed into: the owner's own account in a person's space,
  the space's own account (named after the space) in a family space, whose "From messages" folders the UTC shares with
  each owner. An account not there yet is made with a random password nobody keeps (sign-in stays with authentik:
  Nextcloud's sign-in app adopts the account of the same name at the person's first sign-in). An app password named
  "Flyp UTC" is issued once (`files-token`) and replaced only when Nextcloud refuses it.
* **Attachments (Paperless-ngx):** the space's Paperless administrator secret, made by the apps part, copied for the
  API's container user.
* `spaces.json` for the API and the worker (names, addresses and file paths, no secrets).

Secrets are never printed. Each step can be run again: what exists is checked and left alone.

    sudo python3 deployment/web/utc_access.py [--test-people demo2]

`--test-people` also issues chat tokens for test people (used only by the end-to-end check), kept under
`<secrets>/web/utc-test/`: one for plain requests (`FLYPTEST`) and one for the test person's own encrypting client
(`FLYPTESTCRYPTO`), with its store key.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets as random_secrets
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

API_UID = 10001
MAS_UPSTREAM_ID = '01KCHAT0000000000000000000'  # the apps part's authentik provider in MAS (deployment/apps)
CRYPTO_WORKER = 'http://flyp-utc-crypto:8010'  # deployment/web/compose.yml
TOKEN = re.compile(r'\bmct_[A-Za-z0-9_]+\b')
APP_PASSWORD = re.compile(r'^\s*([A-Za-z0-9]{40,})\s*$', re.M)
PAPERLESS_ADMIN = 'flyp-admin'  # deployment/apps (PAPERLESS_ADMIN_USER)


def run(*args: str, input_: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(args, input=input_, capture_output=True, text=True, check=check)


def write_private(path: Path, data: str, uid: int = 0, mode: int = 0o400) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(path.suffix + '.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as handle:
        handle.write(data)
    os.chown(tmp, uid, uid)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def container_ip(name: str) -> str:
    return run('docker', 'inspect', '-f', '{{(index .NetworkSettings.Networks "flyp").IPAddress}}', name).stdout.strip()


def token_works(synapse_ip: str, token: str) -> str | None:
    request = urllib.request.Request(f'http://{synapse_ip}:8008/_matrix/client/v3/account/whoami',
                                     headers={'Authorization': 'Bearer ' + token})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response).get('user_id')
    except (urllib.error.URLError, OSError, ValueError):
        return None


def authentik_uid(username: str) -> str | None:
    """The subject authentik gives this person in the chat sign-in (the provider uses hashed user ids)."""
    script = ('from authentik.core.models import User\n'
              f'u = User.objects.filter(username={username!r}).first()\n'
              'print("UID=" + (u.uid if u else ""))\n')
    out = run('docker', 'exec', 'flyp-authentik-server', 'ak', 'shell', '-c', script, check=False).stdout
    found = re.findall(r'^UID=(\S*)$', out, re.M)
    return found[-1] if found and found[-1] else None


def mas(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    return run('docker', 'exec', 'flyp-mas', 'mas-cli', 'manage', '-c', '/config/config.yaml', *args, check=check)


def ensure_matrix_user(username: str) -> str:
    uid = authentik_uid(username)
    if uid is None:
        return 'no such person in authentik'
    args = ['register-user', '--yes', '-m', f'{MAS_UPSTREAM_ID}:{uid}', '-d', username, username]
    done = mas(*args)
    if done.returncode == 0:
        return 'registered'
    text = (done.stdout + done.stderr).lower()
    if 'already' in text or 'exists' in text or 'taken' in text:
        return 'exists'
    return 'register failed: ' + (done.stderr.strip().splitlines() or ['?'])[-1][:200]


def ensure_space_account(name: str) -> str:
    """A family space's own Matrix account: no sign-in link and no password; only its device token is used."""
    if authentik_uid(name) is not None:
        return 'refused: an authentik person has the name ' + name
    done = mas('register-user', '--yes', '-d', name.title(), name)
    if done.returncode == 0:
        return 'registered'
    text = (done.stdout + done.stderr).lower()
    if 'already' in text or 'exists' in text or 'taken' in text:
        return 'exists'
    return 'register failed: ' + (done.stderr.strip().splitlines() or ['?'])[-1][:200]


def ensure_key(path: Path) -> None:
    """A store key made once (64 hexadecimal characters); an existing key is never replaced."""
    if not path.is_file():
        write_private(path, random_secrets.token_hex(32))


def ensure_token(username: str, device: str, store: Path, synapse_ip: str, expected: str) -> str:
    if store.is_file() and token_works(synapse_ip, store.read_text().strip()) == expected:
        return 'kept'
    done = mas('issue-compatibility-token', username, device)
    found = TOKEN.findall(done.stdout + done.stderr)
    if done.returncode != 0 or not found:
        return 'token not issued (mas-cli exit %d)' % done.returncode
    write_private(store, found[-1])
    return 'issued' if token_works(synapse_ip, found[-1]) == expected else 'issued, not accepted by Synapse yet'


def is_running(container: str) -> bool:
    return run('docker', 'inspect', '-f', '{{.State.Running}}', container, check=False).stdout.strip() == 'true'


def occ(space: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    """Nextcloud's command line in the space's container, as its web user."""
    names = [f'-e{k}' for k in (env or {})]
    return subprocess.run(['docker', 'exec', *names, '-u', 'www-data', f'flyp-space-{space}-nextcloud', 'php', 'occ',
                           *args], capture_output=True, text=True, check=False, env={**os.environ, **(env or {})})


def ensure_nextcloud_user(space: str, uid: str, display: str) -> str:
    if occ(space, 'user:info', uid).returncode == 0:
        return 'exists'
    done = occ(space, 'user:add', '--password-from-env', f'--display-name={display}', uid,
               env={'OC_PASS': random_secrets.token_urlsafe(32)})
    return 'made' if done.returncode == 0 else 'not made (occ exit %d)' % done.returncode


def files_token_works(space: str, uid: str, token: str, host: str) -> bool:
    """Ask the space's Nextcloud, on the internal network and under its public name, for the account's files."""
    ip = container_ip(f'flyp-space-{space}-nextcloud')
    request = urllib.request.Request(f'http://{ip}/remote.php/dav/files/{uid}/', method='PROPFIND', headers={
        'Depth': '0', 'Host': host, 'Authorization': 'Basic ' + base64.b64encode(f'{uid}:{token}'.encode()).decode()})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status == 207
    except (urllib.error.URLError, OSError):
        return False


def ensure_files_token(space: str, uid: str, store: Path, host: str) -> str:
    if store.is_file() and files_token_works(space, uid, store.read_text().strip(), host):
        return 'kept'
    done = occ(space, 'user:auth-tokens:add', '--no-interaction', '--name=Flyp UTC', uid)
    found = APP_PASSWORD.findall(done.stdout)
    if done.returncode != 0 or not found:
        return 'app password not issued (occ exit %d)' % done.returncode
    write_private(store, found[-1])
    return 'issued' if files_token_works(space, uid, found[-1], host) else 'issued, not accepted yet'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--test-people', nargs='*', default=[])
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        print('utc_access.py: run as root', file=sys.stderr)
        return 2
    domain = os.environ['FLYP_TEST_DOMAIN']
    secrets = Path(os.environ.get('FLYP_SECRETS', '/opt/flyp/secrets'))
    apps = Path(os.environ.get('FLYP_APPS_ROOT', '/opt/flyp/test/apps'))
    mail_domain = os.environ.get('FLYP_UTC_MAIL_DOMAIN') or domain
    chat_server = os.environ.get('FLYP_UTC_CHAT_SERVER') or 'matrix.' + domain
    run_dir = secrets / 'web' / 'run' / 'utc'
    keep_dir = secrets / 'web' / 'utc'
    synapse_ip = container_ip('flyp-synapse') if run('docker', 'inspect', 'flyp-synapse', check=False).returncode == 0 \
        else ''
    entries = []
    for space_file in sorted(apps.glob('spaces/*/space.json')):
        space = json.loads(space_file.read_text())
        name, kind, owners = space['name'], space.get('kind', 'user'), space.get('owners', [])
        address = f'{name}@{mail_domain}'
        entry = {'name': name, 'kind': kind, 'owners': owners}
        mail_secret = secrets / 'apps' / 'spaces' / name / 'stalwart-admin'
        if mail_secret.is_file():
            write_private(run_dir / name / 'mail', mail_secret.read_text().strip(), uid=API_UID)
            entry['mail'] = {'url': f'http://flyp-space-{name}-stalwart:8080', 'account': address,
                             'addresses': [address], 'login_as': 'admin',
                             'secret_file': f'/run/flyp/utc/{name}/mail'}
            mail_state = 'ready'
        else:
            mail_state = 'no mail server secret yet'
        chat_state = 'no chat server'
        account = name if kind == 'family' else (owners[0] if len(owners) == 1 else None)
        if account and synapse_ip:
            user_id = f'@{account}:{chat_server}'
            registered = ensure_space_account(name) if kind == 'family' else ensure_matrix_user(account)
            stored = keep_dir / name / 'matrix-token'
            chat_state = registered
            if not registered.startswith('refused'):
                chat_state += ', ' + ensure_token(account, 'FLYPUTC' + name.upper(), stored, synapse_ip, user_id)
            if stored.is_file() and not registered.startswith('refused'):
                ensure_key(keep_dir / name / 'crypto-key')
                write_private(run_dir / name / 'matrix', stored.read_text().strip(), uid=API_UID)
                write_private(run_dir / name / 'crypto-key', (keep_dir / name / 'crypto-key').read_text().strip(),
                              uid=API_UID)
                entry['matrix'] = {'url': 'http://flyp-synapse:8008', 'user_id': user_id,
                                   'token_file': f'/run/flyp/utc/{name}/matrix',
                                   'worker_url': CRYPTO_WORKER,
                                   'store_key_file': f'/run/flyp/utc/{name}/crypto-key'}
        files_state = docs_state = 'no app'
        files_account = name if kind == 'family' else (owners[0] if len(owners) == 1 else None)
        if files_account and is_running(f'flyp-space-{name}-nextcloud'):
            host = f'files-{name}.{domain}'
            made = ensure_nextcloud_user(name, files_account, name.title() if kind == 'family' else files_account)
            share_with = owners if kind == 'family' else []
            for owner in share_with:
                ensure_nextcloud_user(name, owner, owner)
            files_state = made + ', ' + ensure_files_token(name, files_account, keep_dir / name / 'files-token', host)
            if (keep_dir / name / 'files-token').is_file():
                write_private(run_dir / name / 'files', (keep_dir / name / 'files-token').read_text().strip(),
                              uid=API_UID)
                entry['files'] = {'url': f'http://flyp-space-{name}-nextcloud', 'public_url': f'https://{host}',
                                  'user': files_account, 'secret_file': f'/run/flyp/utc/{name}/files',
                                  'share_with': share_with}
        docs_secret = secrets / 'apps' / 'spaces' / name / 'paperless-admin'
        if docs_secret.is_file() and is_running(f'flyp-space-{name}-paperless'):
            write_private(run_dir / name / 'docs', docs_secret.read_text().strip(), uid=API_UID)
            entry['docs'] = {'url': f'http://flyp-space-{name}-paperless:8000',
                             'public_url': f'https://docs-{name}.{domain}', 'user': PAPERLESS_ADMIN,
                             'secret_file': f'/run/flyp/utc/{name}/docs'}
            docs_state = 'ready'
        entries.append(entry)
        print(f'{name}: mail {mail_state}; chat {chat_state}; files {files_state}; documents {docs_state}')
    for person in args.test_people:
        registered = ensure_matrix_user(person)
        state = ensure_token(person, 'FLYPTEST', secrets / 'web' / 'utc-test' / f'{person}-matrix-token', synapse_ip,
                             f'@{person}:{chat_server}')
        crypto_state = ensure_token(person, 'FLYPTESTCRYPTO',
                                    secrets / 'web' / 'utc-test' / f'{person}-matrix-crypto-token', synapse_ip,
                                    f'@{person}:{chat_server}')
        ensure_key(secrets / 'web' / 'utc-test' / f'{person}-crypto-key')
        print(f'test person {person}: {registered}, {state}; encrypting client {crypto_state}')
    write_private(run_dir / 'spaces.json', json.dumps({'spaces': entries}, indent=1), uid=API_UID, mode=0o444)
    os.chown(run_dir, API_UID, API_UID)
    for sub in run_dir.iterdir():
        if sub.is_dir():
            os.chown(sub, API_UID, API_UID)
    return 0


if __name__ == '__main__':
    sys.exit(main())
