"""Tasks from messages: a UTC item (mail or chat message) becomes a task in the space's own Vikunja.

Rules (docs/guides/unified-threaded-communication.md, "Tasks from messages"):

* The task goes into the project "From messages", owned by the UTC's own Vikunja account (`flyp-utc`, made by
  `deployment/web/utc_access.py`) and shared, with write permission, with each owner of the space who has a Vikunja
  account. Owners' accounts appear only at their first sign-in through authentik, so the share is tried again each
  time a task is made (and at each run of `utc_access.py`).
* The title is the mail's subject, or the chat message's first line, unless the person gives one. The description
  holds a short excerpt (`utc_task_excerpt_chars`), who sent it, on which channel and when, and a link back to the
  message in the Flyp web client. Never more of the message than the excerpt; never an address or secret.
* One item, one task: asking again returns the same task, unless the person asks for another one (`again`) or the
  task is no longer visible to the UTC (deleted in Vikunja).
* The index keeps the link with the task's title, due date and done state as last read; an opened thread reads them
  from Vikunja again once they are older than `utc_task_cache_seconds`.
"""
from __future__ import annotations

import datetime as dt
import html
import logging
import re

import httpx

from .. import logs
from ..models import UtcItem, UtcItemTask, aware, now
from .index import short

PROJECT_TITLE = 'From messages'
TITLE_MAX = 250                 # Vikunja's own limit for a task title
CHAT_TITLE_CHARS = 80           # a title taken from a chat message's text (the person can type their own)
SHARE_WRITE = 1                 # Vikunja's permission "read and write" for a shared project
NO_DATE = '0001-01-01'          # how Vikunja writes "no due date"
DUE_EARLIEST, DUE_LATEST = dt.date(2000, 1, 1), dt.date(2100, 12, 31)
CHANNEL_WORDS = {'mail': 'mail', 'matrix': 'chat', 'whatsapp': 'WhatsApp', 'telegram': 'Telegram',
                 'document': 'document'}  # 'document': interim wording, in the screen-text table for the owner

# Per Vikunja (its internal address): the project's id once found, and the owners already given the share.
_projects: dict[str, int] = {}
_shared: set[tuple[str, str]] = set()


class TaskError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


# ---------------------------------------------------------------------------------------------------- the task's text
def default_title(item: UtcItem) -> str:
    """The mail's subject; for chat (or a mail without subject), the message's first line, at most 80 characters."""
    if item.channel in ('mail', 'document') and (item.title or '').strip():  # a document: its Paperless title
        text = short(item.title, TITLE_MAX)
    else:
        lines = [x for x in (item.body or item.preview or '').splitlines() if x.strip()]
        text = short(lines[0], CHAT_TITLE_CHARS) if lines else ''
    if not text:
        who = item.sender_name or 'someone'
        text = f'Message from {who}' if item.direction == 'in' else 'Message you sent'
    return text


def clean_title(value: str) -> str | None:
    """A title the person typed: one line, 1 to 250 characters; None when it is not acceptable."""
    text = re.sub(r'\s+', ' ', value or '').strip()
    if not text or len(text) > TITLE_MAX:
        return None
    return text


def parse_due(value: str | None) -> dt.datetime | None:
    """A due date: a date (`2026-12-20`, kept as noon UTC so it shows as that day from UTC-11 to UTC+11) or a date
    and time with its offset. Raises ValueError when it is not one, or lies outside 2000 to 2100."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        day = dt.date.fromisoformat(value)
        when = dt.datetime(day.year, day.month, day.day, 12, tzinfo=dt.timezone.utc)
    else:
        when = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        if when.tzinfo is None:
            raise ValueError('a date and time needs its offset')
        when = when.astimezone(dt.timezone.utc)
    if not DUE_EARLIEST <= when.date() <= DUE_LATEST:
        raise ValueError('outside 2000 to 2100')
    return when


def description(item: UtcItem, link_back: str, excerpt_chars: int, sender: str) -> str:
    """The task's description (Vikunja shows HTML): a short excerpt, where it came from and a link back."""
    parts = []
    excerpt = short(item.body or item.preview or '', excerpt_chars) if excerpt_chars > 0 else ''
    if excerpt and item.kind in ('message', 'document'):
        parts.append(f'<blockquote><p>{html.escape(excerpt)}</p></blockquote>')
    channel = CHANNEL_WORDS.get(item.channel, item.channel)
    who = 'you' if item.direction == 'out' else (sender or 'someone')
    sent = aware(item.sent_at)
    parts.append(f'<p>From a {html.escape(channel)} message by {html.escape(who)}, '
                 f'{sent:%d %b %Y %H:%M} UTC.</p>')
    parts.append(f'<p><a href="{html.escape(link_back, quote=True)}">Open the message in Flyp</a></p>')
    return ''.join(parts)


def link_back(origin: str, space: str, item_id) -> str:
    return f'{origin.rstrip("/")}/?utc={space}&item={item_id}'


def vikunja_time(value) -> dt.datetime | None:
    if not value or str(value).startswith(NO_DATE):
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def task_out(row: UtcItemTask) -> dict:
    due = aware(row.due_at)
    return {'id': row.task_id, 'title': row.title, 'due': due.isoformat() if due else None, 'done': row.done,
            'gone': row.gone, 'link': row.link, 'checked_at': aware(row.checked_at).isoformat()}


def remember(row: UtcItemTask, task: dict) -> None:
    row.title = (task.get('title') or row.title or '')[:TITLE_MAX]
    row.due_at = vikunja_time(task.get('due_date'))
    row.done = bool(task.get('done'))
    row.project_id = int(task.get('project_id') or row.project_id or 0)
    row.gone = False
    row.checked_at = now()


# ---------------------------------------------------------------------------------------------------- Vikunja
class Vikunja:
    """The space's Vikunja, as the UTC's own account (`flyp-utc`) with its API token. All HTTP goes through `http`
    (tests give it a mock transport)."""

    def __init__(self, url: str, public_url: str, user: str, token: str, http: httpx.AsyncClient | None = None):
        self.url, self.public_url, self.user = url.rstrip('/'), public_url.rstrip('/'), user
        self.http = http or httpx.AsyncClient(timeout=15)
        self.headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}

    @classmethod
    def for_space(cls, space, http: httpx.AsyncClient | None = None) -> 'Vikunja':
        user, token = space.tasks.login()
        return cls(space.tasks.url, space.tasks.public_url, user, token, http)

    async def close(self) -> None:
        await self.http.aclose()

    def link(self, task_id: int) -> str:
        return f'{self.public_url}/tasks/{task_id}'

    async def _call(self, method: str, path: str, ok_missing: bool = False, **kw):
        try:
            r = await self.http.request(method, self.url + '/api/v1' + path, headers=self.headers, **kw)
        except (httpx.HTTPError, OSError) as error:
            raise TaskError('vikunja_unreachable') from error
        if ok_missing and r.status_code in (403, 404):
            return None
        if r.status_code == 401:
            raise TaskError('vikunja_token_refused')
        if r.status_code >= 400:
            raise TaskError(f'vikunja_http_{r.status_code}')
        try:
            return r.json()
        except ValueError:
            raise TaskError('vikunja_bad_answer') from None

    async def project(self) -> int:
        """The project "From messages" owned by the UTC's account: found, or made the first time."""
        if self.url in _projects:
            return _projects[self.url]
        found = await self._call('GET', '/projects', params={'s': PROJECT_TITLE, 'per_page': 50}) or []
        mine = [p for p in found if p.get('title') == PROJECT_TITLE and not p.get('is_archived')
                and (p.get('owner') or {}).get('username') == self.user]
        if mine:
            project_id = min(p['id'] for p in mine)
        else:
            made = await self._call('PUT', '/projects', json={
                'title': PROJECT_TITLE,
                'description': 'Tasks made from messages in Flyp. Each task links back to its message.'})
            project_id = made['id']
            logs.event('utc_task_project_made')
        _projects[self.url] = project_id
        return project_id

    async def share(self, project_id: int, owners: tuple[str, ...]) -> list[str]:
        """Share the project (read and write) with each owner who has a Vikunja account; an owner without one yet is
        tried again next time. Returns the owners shared with now."""
        todo = [o for o in owners if (self.url, o) not in _shared and o != self.user]
        if not todo:
            return []
        have = {(u.get('username') or '').lower()
                for u in await self._call('GET', f'/projects/{project_id}/users') or []}
        done = []
        for owner in todo:
            if owner.lower() in have:
                _shared.add((self.url, owner))
                continue
            # Vikunja's user search matches a username exactly (in any case); an owner's Vikunja username is their
            # authentik username (it is the `preferred_username` of their first sign-in).
            found = [u for u in await self._call('GET', '/users', params={'s': owner}) or []
                     if (u.get('username') or '').lower() == owner.lower()]
            if not found:
                continue  # no account yet: the owner has not signed in to this space's Vikunja
            await self._call('PUT', f'/projects/{project_id}/users',
                             json={'username': found[0]['username'], 'permission': SHARE_WRITE})
            _shared.add((self.url, owner))
            done.append(owner)
        if done:
            logs.event('utc_task_project_shared', count=len(done))
        return done

    async def create(self, project_id: int, title: str, text: str, due: dt.datetime | None) -> dict:
        body = {'title': title, 'description': text}
        if due is not None:
            body['due_date'] = due.strftime('%Y-%m-%dT%H:%M:%SZ')
        return await self._call('PUT', f'/projects/{project_id}/tasks', json=body)

    async def task(self, task_id: int) -> dict | None:
        """The task, or None when Vikunja no longer shows it to the UTC (deleted, or moved out of its reach)."""
        return await self._call('GET', f'/tasks/{task_id}', ok_missing=True)


async def refresh(rows: list[UtcItemTask], vikunja: Vikunja, max_age_seconds: int, space: str) -> int:
    """Read again from Vikunja the tasks last read more than `max_age_seconds` ago. Stops at the first failure (the
    rows keep what they had). Returns how many were read."""
    limit = now() - dt.timedelta(seconds=max_age_seconds)
    stale = [r for r in rows if not r.gone and (max_age_seconds == 0 or aware(r.checked_at) <= limit)]
    read = 0
    for row in stale:
        try:
            task = await vikunja.task(row.task_id)
        except TaskError as error:
            logs.event('utc_task_read_failed', logging.WARNING, space=space, code=error.kind)
            break
        if task is None:
            row.gone, row.checked_at = True, now()
            logs.event('utc_task_gone', space=space)
        else:
            remember(row, task)
        read += 1
    return read


def forget_caches() -> None:
    """For tests: forget the projects found and the shares made."""
    _projects.clear()
    _shared.clear()
