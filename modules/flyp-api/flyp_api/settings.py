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
    )
    return Config(deployment, values)
