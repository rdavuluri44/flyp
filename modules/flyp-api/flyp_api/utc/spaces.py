"""Which spaces the UTC service takes in, and how it reaches each space's sources.

The deployment writes one JSON file (`FLYP_UTC_SPACES_FILE`); secrets are separate files it names, never values in it:

    {"spaces": [{"name": "demo1", "kind": "user", "owners": ["demo1"],
                 "mail": {"url": "http://<space mail server>:8080", "account": "<mailbox address>",
                          "addresses": ["<mailbox address>"], "login_as": "admin",
                          "secret_file": "/run/flyp/utc/demo1/mail"},
                 "matrix": {"url": "http://<synapse>:8008", "user_id": "@demo1:<server>",
                            "token_file": "/run/flyp/utc/demo1/matrix",
                            "worker_url": "http://<crypto worker>:8010",
                            "store_key_file": "/run/flyp/utc/demo1/crypto-key"},
                 "files": {"url": "http://<space nextcloud>", "public_url": "https://files-<space>.<domain>",
                           "user": "demo1", "secret_file": "/run/flyp/utc/demo1/files", "share_with": []},
                 "docs": {"url": "http://<space paperless>:8000", "public_url": "https://docs-<space>.<domain>",
                          "user": "flyp-admin", "secret_file": "/run/flyp/utc/demo1/docs"},
                 "tasks": {"url": "http://<space vikunja>:3456", "public_url": "https://tasks-<space>.<domain>",
                           "user": "flyp-utc", "secret_file": "/run/flyp/utc/demo1/tasks"}}]}

`mail.login_as` names the mail server's administrator that may act as the mailbox (Stalwart's `<mailbox>%<admin>`
login); see the guide for why. A space without `matrix` takes in mail only. With `matrix.worker_url` the space's
Matrix device is the end-to-end encryption worker (`modules/utc-matrix-crypto`): it syncs, decrypts and hands the
events to the API's intake, and replies and joins go through it; without it, the Python worker syncs (unencrypted
rooms only).

`files` (the space's Nextcloud, WebDAV as `user` with an app password) and `docs` (the space's Paperless-ngx) are where
attachments are filed (`attachments.py`); `public_url` makes the links the browser opens. In a family space `user` is
the space's own Nextcloud account and `share_with` names the owners its "From messages" folders are shared with.

`tasks` is the space's Vikunja, where tasks made from messages go (`tasks.py`): `user` is the UTC's own Vikunja account
and `secret_file` holds its API token. Without `tasks`, making a task is refused in that space.

`suggest_tasks` (true or false, default true) switches task suggestions on incoming messages on or off for the space;
`time_zone` (an IANA name, default `Asia/Kolkata`) is the zone in which "tomorrow" or "Friday" in a message is read.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .suggest import DEFAULT_TIME_ZONE, zone

NAME = re.compile(r'^[a-z][a-z0-9]{1,19}$')


@dataclass(frozen=True)
class MailSource:
    url: str
    account: str
    addresses: tuple[str, ...]
    login_as: str
    secret_file: str

    def login(self) -> tuple[str, str]:
        secret = Path(self.secret_file).read_text(encoding='utf-8').strip()
        user = f'{self.account}%{self.login_as}' if self.login_as else self.account
        return user, secret


@dataclass(frozen=True)
class ChatSource:
    url: str
    user_id: str
    token_file: str
    worker_url: str = ''
    store_key_file: str = ''

    def token(self) -> str:
        return Path(self.token_file).read_text(encoding='utf-8').strip()


@dataclass(frozen=True)
class AppTarget:
    """A space's own app the UTC files into: Nextcloud or Paperless-ngx (attachments), Vikunja (tasks)."""
    url: str
    public_url: str
    user: str
    secret_file: str
    share_with: tuple[str, ...] = ()

    def login(self) -> tuple[str, str]:
        return self.user, Path(self.secret_file).read_text(encoding='utf-8').strip()


def _target(row: dict | None) -> AppTarget | None:
    if not row:
        return None
    return AppTarget(row['url'].rstrip('/'), row.get('public_url', row['url']).rstrip('/'), row['user'],
                     row['secret_file'], tuple(row.get('share_with', ())))


@dataclass(frozen=True)
class Space:
    name: str
    kind: str = 'user'
    owners: tuple[str, ...] = ()
    mail: MailSource | None = None
    matrix: ChatSource | None = None
    files: AppTarget | None = None
    docs: AppTarget | None = None
    tasks: AppTarget | None = None
    suggest_tasks: bool = True
    time_zone: str = DEFAULT_TIME_ZONE
    extra: dict = field(default_factory=dict)

    def channels(self) -> dict:
        return {'mail': self.mail is not None, 'chat': self.matrix is not None}


def parse(data: dict) -> dict[str, Space]:
    spaces: dict[str, Space] = {}
    for row in data.get('spaces', []):
        name = row['name']
        if not NAME.match(name):
            raise ValueError(f'space name not allowed: {name!r}')
        mail = row.get('mail')
        chat = row.get('matrix')
        suggest_tasks = row.get('suggest_tasks', True)
        if not isinstance(suggest_tasks, bool):
            raise ValueError(f'{name}: suggest_tasks must be true or false')
        time_zone = row.get('time_zone') or DEFAULT_TIME_ZONE
        zone(time_zone)  # an unknown zone stops the start with a clear message
        spaces[name] = Space(
            name=name, kind=row.get('kind', 'user'), owners=tuple(row.get('owners', ())),
            mail=MailSource(mail['url'].rstrip('/'), mail['account'].lower(),
                            tuple(a.lower() for a in mail.get('addresses', [mail['account']])),
                            mail.get('login_as', ''), mail['secret_file']) if mail else None,
            matrix=ChatSource(chat['url'].rstrip('/'), chat['user_id'], chat['token_file'],
                              chat.get('worker_url', '').rstrip('/'), chat.get('store_key_file', ''))
            if chat else None,
            files=_target(row.get('files')), docs=_target(row.get('docs')), tasks=_target(row.get('tasks')),
            suggest_tasks=suggest_tasks, time_zone=time_zone)
    return spaces


def load(path: str) -> dict[str, Space]:
    if not path or not Path(path).is_file():
        return {}
    return parse(json.loads(Path(path).read_text(encoding='utf-8')))


def spaces_of(spaces: dict[str, Space], username: str) -> list[Space]:
    """The spaces a signed-in person owns. Until sign-in links Flyp names to authentik names, the Flyp name must be
    the same as the owner's name in the space (see the guide)."""
    return [s for s in spaces.values() if username in s.owners]
