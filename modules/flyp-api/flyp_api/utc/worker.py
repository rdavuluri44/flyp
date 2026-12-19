"""Taking in, on the server: one mail loop and one chat loop per space, writing to the UTC index.

    python -m flyp_api.utc.worker

Mail: a short poll of the space's mail server (`Email/changes` since the last state; setting
`utc_mail_poll_seconds`). The first run takes in the last `utc_first_import_days` days. Chat: Matrix `/sync` with
the space's own device, waiting up to `utc_chat_wait_seconds` for new events, unless the space has an encryption
worker (`matrix.worker_url`), which then syncs instead and hands its events to the API's intake. Attachments: every
`utc_attachment_poll_seconds` the waiting attachments of items in threads are filed into the space's Nextcloud or
Paperless (`attachments.py`). Documents: every `utc_documents_poll_seconds` the space's Paperless is read for
documents added, changed or deleted, which become items (`documents.py`). Logs carry counts only, never senders,
subjects, file names or text.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
from typing import Callable

import httpx

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .. import logs
from ..models import UtcCursor, now
from ..settings import Config, from_environment
from . import index, suggest
from .attachments import file_once
from .documents import documents_once
from .jmap import Jmap, JmapError
from .matrix import Matrix, MatrixError
from .spaces import Space, load

RETRY_SECONDS = (5, 15, 60, 300)


async def cursor(s: AsyncSession, space: str, source: str) -> UtcCursor:
    row = await s.get(UtcCursor, (space, source))
    if row is None:
        row = UtcCursor(space=space, source=source, value='')
        s.add(row)
    return row


# ---------------------------------------------------------------------------------------------------- mail
async def mail_once(factory: async_sessionmaker, config: Config, space: Space, jmap: Jmap,
                    clock: Callable[[], dt.datetime] = now) -> int:
    """One round of taking in mail. Returns the number of items added or changed."""
    boxes = await jmap.mailboxes()
    async with factory() as s:
        state = await cursor(s, space.name, 'jmap')
        book_state = await cursor(s, space.name, 'jmap-contacts')
        addresses, new_book_state = await jmap.contact_addresses()
        if new_book_state and new_book_state != book_state.value:
            for address in addresses:
                await index.identity(s, space.name, 'email', address, known=True)
            book_state.value = new_book_state
        count = 0
        opts = suggest.options(config, space)
        if not state.value:
            since = (clock() - dt.timedelta(days=config.utc_first_import_days)).strftime('%Y-%m-%dT%H:%M:%SZ')
            emails, new_state = await jmap.recent(since, body_chars=config.utc_search_text_chars)
            for email in reversed(emails):
                if await index.take_mail(s, space.name, space.mail.addresses, email, boxes, config.utc_preview_chars,
                                         addresses, config.utc_search_text_chars, opts):
                    count += 1
            state.value = new_state
        else:
            more = True
            while more:
                try:
                    changed, destroyed, new_state, more = await jmap.changes(state.value)
                except JmapError as error:
                    if error.kind == 'cannotCalculateChanges':
                        state.value = ''
                        await s.commit()
                        return await mail_once(factory, config, space, jmap, clock)
                    raise
                emails, _ = await jmap.emails(changed, body_chars=config.utc_search_text_chars)
                for email in emails:
                    if await index.take_mail(s, space.name, space.mail.addresses, email, boxes,
                                             config.utc_preview_chars, addresses, config.utc_search_text_chars, opts):
                        count += 1
                count += await index.forget_mail(s, space.name, destroyed)
                state.value = new_state
        state.updated_at = clock()
        await index.empty_junk(s, space.name, config.utc_junk_days, clock())
        await s.commit()
    if count:
        logs.event('utc_taken_in', space=space.name, source='mail', count=count)
    return count


async def mail_loop(factory: async_sessionmaker, config: Config, space: Space) -> None:
    failures = 0
    while True:
        jmap = Jmap(space.mail.url, space.mail.login())
        try:
            while True:
                await mail_once(factory, config, space, jmap)
                failures = 0
                await asyncio.sleep(config.utc_mail_poll_seconds)
        except Exception as error:  # noqa: BLE001 - any failure: log its kind (never content), wait, retry
            logs.event('utc_source_failed', logging.WARNING, space=space.name, source='mail',
                       reason=type(error).__name__, code=getattr(error, 'kind', None))
        finally:
            await jmap.close()
        await asyncio.sleep(RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)])
        failures += 1


# ---------------------------------------------------------------------------------------------------- chat
def member_names(events: list[dict]) -> dict[str, str]:
    return {ev['state_key']: (ev.get('content') or {}).get('displayname') or ''
            for ev in events if ev.get('type') == 'm.room.member' and ev.get('state_key')}


async def owners_known(s: AsyncSession, space: Space) -> None:
    """In a family space the owners' own Matrix accounts are known: their invitations are joined, their messages go
    to their threads."""
    if space.kind != 'family' or not space.matrix or ':' not in space.matrix.user_id:
        return
    server = space.matrix.user_id.split(':', 1)[1]
    for owner in space.owners:
        await index.identity(s, space.name, 'matrix', f'@{owner}:{server}', known=True)


async def take_rooms(s: AsyncSession, config: Config, space: Space, me: str, rooms: dict) -> tuple[int, list[str]]:
    """Take in one batch of rooms shaped like a Matrix `/sync` response's `rooms` (joined rooms' state and timeline,
    invitations, rooms left). Used by the chat loop below and by the intake of the encryption worker, which hands
    decrypted events in the same shape. Returns the number of items taken in and the rooms to join."""
    await owners_known(s, space)
    opts = suggest.options(config, space)
    count = 0
    to_join: list[str] = []
    for room_id, joined in (rooms.get('join') or {}).items():
        state_events = (joined.get('state') or {}).get('events') or []
        timeline = (joined.get('timeline') or {}).get('events') or []
        row = await index.room(s, space.name, room_id)
        row.joined = True
        await index.update_room(s, space.name, me, row, state_events + [
            ev for ev in timeline if ev.get('type') == 'm.room.member'])
        names = member_names(state_events + timeline)
        for event in timeline:
            if await index.take_chat(s, space.name, me, row, event, config.utc_preview_chars, names,
                                       config.utc_search_text_chars, opts):
                count += 1
    for room_id, invited in (rooms.get('invite') or {}).items():
        events = (invited.get('invite_state') or {}).get('events') or []
        item, join = await index.take_invite(s, space.name, me, room_id, events, member_names(events))
        if item:
            count += 1
        if join:
            to_join.append(room_id)
    for room_id in (rooms.get('leave') or {}):
        row = await index.room(s, space.name, room_id)
        row.joined = False
    return count, to_join


async def chat_once(factory: async_sessionmaker, config: Config, space: Space, matrix: Matrix, me: str,
                    wait_seconds: int | None = None) -> int:
    async with factory() as s:
        since = (await cursor(s, space.name, 'matrix')).value or None
    data = await matrix.sync(since, config.utc_chat_wait_seconds if wait_seconds is None else wait_seconds)
    async with factory() as s:
        count, to_join = await take_rooms(s, config, space, me, data.get('rooms') or {})
        state = await cursor(s, space.name, 'matrix')
        state.value = data.get('next_batch', state.value)
        state.updated_at = now()
        await s.commit()
    for room_id in to_join:
        try:
            await matrix.join(room_id)
        except MatrixError as error:
            logs.event('utc_join_failed', logging.WARNING, space=space.name, source='matrix', code=error.kind)
    if count:
        logs.event('utc_taken_in', space=space.name, source='matrix', count=count)
    return count


async def chat_loop(factory: async_sessionmaker, config: Config, space: Space) -> None:
    failures = 0
    while True:
        matrix = Matrix(space.matrix.url, space.matrix.token())
        try:
            me = await matrix.whoami()
            while True:
                await chat_once(factory, config, space, matrix, me)
                failures = 0
        except Exception as error:  # noqa: BLE001 - any failure: log its kind (never content), wait, retry
            logs.event('utc_source_failed', logging.WARNING, space=space.name, source='matrix',
                       reason=type(error).__name__, code=getattr(error, 'kind', None))
        finally:
            await matrix.close()
        await asyncio.sleep(RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)])
        failures += 1


# ---------------------------------------------------------------------------------------------------- attachments
async def attachments_loop(factory: async_sessionmaker, config: Config, space: Space) -> None:
    failures = 0
    while True:
        http = httpx.AsyncClient(timeout=120)
        jmap = Jmap(space.mail.url, space.mail.login()) if space.mail else None
        try:
            while True:
                await file_once(factory, config, space, http, jmap)
                failures = 0
                await asyncio.sleep(config.utc_attachment_poll_seconds)
        except Exception as error:  # noqa: BLE001 - any failure: log its kind (never content), wait, retry
            logs.event('utc_source_failed', logging.WARNING, space=space.name, source='attachments',
                       reason=type(error).__name__, code=getattr(error, 'kind', None))
        finally:
            await http.aclose()
            if jmap:
                await jmap.close()
        await asyncio.sleep(RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)])
        failures += 1


# ---------------------------------------------------------------------------------------------------- documents
async def documents_loop(factory: async_sessionmaker, config: Config, space: Space) -> None:
    failures = 0
    while True:
        http = httpx.AsyncClient(timeout=120)
        try:
            while True:
                await documents_once(factory, config, space, http)
                failures = 0
                await asyncio.sleep(config.utc_documents_poll_seconds)
        except Exception as error:  # noqa: BLE001 - any failure: log its kind (never content), wait, retry
            logs.event('utc_source_failed', logging.WARNING, space=space.name, source='documents',
                       reason=type(error).__name__, code=getattr(error, 'kind', None))
        finally:
            await http.aclose()
        await asyncio.sleep(RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)])
        failures += 1


async def main() -> None:
    config = from_environment()
    logs.setup()
    spaces = load(config.deployment.utc_spaces_file)
    engine = create_async_engine(config.deployment.database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    tasks = []
    for space in spaces.values():
        if space.mail:
            tasks.append(asyncio.create_task(mail_loop(factory, config, space)))
        if space.matrix and not space.matrix.worker_url:
            # With an encryption worker, the worker is the space's Matrix device and hands events to the intake.
            tasks.append(asyncio.create_task(chat_loop(factory, config, space)))
        if space.files or space.docs:
            tasks.append(asyncio.create_task(attachments_loop(factory, config, space)))
        if space.docs:
            tasks.append(asyncio.create_task(documents_loop(factory, config, space)))
    logs.event('utc_worker_started', count=len(spaces))
    if not tasks:
        logs.event('utc_no_spaces', logging.WARNING)
    if tasks:
        await asyncio.gather(*tasks)
    else:
        await asyncio.Event().wait()


if __name__ == '__main__':
    asyncio.run(main())

