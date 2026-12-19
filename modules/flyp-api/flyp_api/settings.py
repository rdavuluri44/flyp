"""Every setting of the Flyp API, with its default and allowed range, in one place.

Two kinds:

* **Operational settings** (`SETTINGS`): choices an admin may change for their server. Each has a default and an
  allowed range checked here, so a value can never break the system or weaken it below a floor. Until the admin
  screen exists (a later work item), they are read from the environment (`FLYP_<NAME>`) at start-up; a value outside
  its range stops the service with a clear message instead of being clamped silently.
* **Deployment values** (`Deployment`): addresses and the database, which come from the deployment's environment
  file. Secrets are never settings.

The module README lists every setting; `tests/test_settings.py` checks that the README and this file agree.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Setting:
    name: str
    default: int
    minimum: int
    maximum: int
    unit: str
    meaning: str


SETTINGS: dict[str, Setting] = {s.name: s for s in (
    Setting('min_passkeys', 2, 1, 5, 'passkeys',
            'Passkeys, each holding its own wrapped copy of the space key, before a space counts as set up'),
    Setting('desktop_sessions_max', 1, 1, 5, 'sessions',
            'Desktop (web) sessions a user may have at once; a new sign-in ends the oldest'),
    Setting('session_idle_minutes', 30, 5, 240, 'minutes',
            'A session ends after this long without use'),
    Setting('session_absolute_hours', 12, 1, 24, 'hours',
            'A session ends this long after sign-in, used or not'),
    Setting('challenge_seconds', 300, 60, 600, 'seconds',
            'How long a passkey challenge (registration or sign-in) stays valid'),
    Setting('duress_pin_min_length', 6, 6, 12, 'digits',
            'Shortest duress PIN accepted (digits only)'),
    # Unified Threaded Communication (docs/guides/unified-threaded-communication.md)
    Setting('utc_mail_poll_seconds', 30, 5, 600, 'seconds',
            "How often the server asks each space's mail server for new and changed mail"),
    Setting('utc_chat_wait_seconds', 30, 5, 120, 'seconds',
            'How long one Matrix sync waits for new chat events before asking again'),
    Setting('utc_first_import_days', 30, 1, 365, 'days',
            'How far back mail is taken in the first time a space is indexed'),
    Setting('utc_preview_chars', 200, 80, 500, 'characters',
            'Length of the short preview the index keeps of each message'),
    Setting('utc_junk_days', 30, 7, 365, 'days',
            'Junk items leave the index this long after they arrived (the mail itself stays in the mail server)'),
    Setting('utc_reply_max_chars', 10000, 500, 100000, 'characters',
            'Longest reply the reply box sends'),
    Setting('utc_search_text_chars', 20000, 0, 100000, 'characters',
            "Message text kept per item for search only (0: search covers subjects, people and the short preview)"),
    Setting('utc_search_max_results', 50, 10, 200, 'results',
            'Most messages one search returns (people and subjects are capped the same)'),
    Setting('utc_attachment_max_mb', 25, 1, 200, 'MB',
            "Largest attachment filed into the space's Nextcloud or Paperless; larger ones stay in their source"),
    Setting('utc_attachment_poll_seconds', 30, 5, 600, 'seconds',
            'How often waiting attachments are filed (and Paperless asked whether it took a document in)'),
    Setting('utc_documents_poll_seconds', 120, 30, 3600, 'seconds',
            "How often each space's Paperless is asked for documents added, changed or deleted since the last round "
            "(paper mail and other documents into threads) and the owners' Paperless accounts are given access"),
    Setting('utc_task_excerpt_chars', 300, 0, 2000, 'characters',
            "Message text copied into a task's description when a task is made from it (0: none, only the link back)"),
    Setting('utc_task_cache_seconds', 60, 0, 3600, 'seconds',
            "How long a task's title, due date and done state, as read from the space's Vikunja, are shown before "
            'an opened thread asks Vikunja again (0: every time)'),
    Setting('utc_suggest_tasks', 1, 0, 1, 'on (1) or off (0)',
            'Task suggestions on incoming messages, for the whole server (each space can also switch them off in '
            'spaces.json, `suggest_tasks`)'),
    Setting('utc_suggest_days_ahead', 365, 7, 1095, 'days',
            'Furthest a date found in a message may lie ahead to become a suggested due date (further: no due date)'),
)}


class SettingError(ValueError):
    pass


def check_value(name: str, value: int) -> int:
    """Return `value` if it lies in the setting's range; refuse it otherwise."""
    s = SETTINGS[name]
    if not isinstance(value, int) or isinstance(value, bool):
        raise SettingError(f'{name}: must be a whole number')
    if not s.minimum <= value <= s.maximum:
        raise SettingError(f'{name}: {value} is outside {s.minimum} to {s.maximum} {s.unit}')
    return value


@dataclass(frozen=True)
class Deployment:
    rp_id: str = 'localhost'
    rp_name: str = 'Flyp'
    origin: str = 'http://localhost:5173'
    database_url: str = 'sqlite+aiosqlite:///./flyp-api-dev.sqlite'
    cookie_secure: bool = True
    static_dir: str = ''
    utc_spaces_file: str = ''
    utc_internal_secret_file: str = ''


@dataclass(frozen=True)
class Config:
    deployment: Deployment = field(default_factory=Deployment)
    values: dict[str, int] = field(default_factory=lambda: {n: s.default for n, s in SETTINGS.items()})

    def __getattr__(self, name: str) -> int:
        values = object.__getattribute__(self, 'values')
        if name in values:
            return values[name]
        raise AttributeError(name)

    def with_values(self, **changes: int) -> 'Config':
        merged = dict(self.values)
        for name, value in changes.items():
            if name not in SETTINGS:
                raise SettingError(f'{name}: no such setting')
            merged[name] = check_value(name, value)
        return Config(self.deployment, merged)


def _read_password_file(path: str) -> str:
    with open(path, encoding='utf-8') as handle:
        return handle.read().strip()


def from_environment(env: os._Environ | dict[str, str] = os.environ) -> Config:
    values = {}
    for name, s in SETTINGS.items():
        raw = env.get('FLYP_' + name.upper())
        if raw is None or raw == '':
            values[name] = s.default
            continue
        try:
            number = int(raw)
        except ValueError:
            raise SettingError(f'{name}: must be a whole number') from None
        values[name] = check_value(name, number)
    database_url = env.get('FLYP_DATABASE_URL', Deployment.database_url)
    password_file = env.get('FLYP_DATABASE_PASSWORD_FILE')
    if password_file and '{password}' in database_url:
        from urllib.parse import quote
        database_url = database_url.replace('{password}', quote(_read_password_file(password_file), safe=''))
    deployment = Deployment(
        rp_id=env.get('FLYP_RP_ID', Deployment.rp_id),
        rp_name=env.get('FLYP_RP_NAME', Deployment.rp_name),
        origin=env.get('FLYP_ORIGIN', Deployment.origin),
        database_url=database_url,
        cookie_secure=env.get('FLYP_COOKIE_SECURE', '1') != '0',
        static_dir=env.get('FLYP_STATIC_DIR', ''),
        utc_spaces_file=env.get('FLYP_UTC_SPACES_FILE', ''),
        utc_internal_secret_file=env.get('FLYP_UTC_INTERNAL_SECRET_FILE', ''),
    )
    return Config(deployment, values)
