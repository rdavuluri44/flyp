"""The UTC calls of the Flyp API, under /api/utc. Refusal codes are listed in
docs/guides/unified-threaded-communication.md."""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Any, Callable

import httpx
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import logs
from ..models import (FOLDER_INBOX, FOLDER_JUNK, FOLDER_REQUESTS, FOLDER_UNSORTED, PERSON_BLOCKED, SPACE_CLOSED_BY_DURESS,
                      SUGGESTION_DISMISSED, SUGGESTION_MADE, SUGGESTION_SUGGESTED, UtcAttachment, UtcIdentity, UtcItem,
                      UtcDocument, UtcItemSubject, UtcItemSuggestion, UtcItemTag, UtcItemTask, UtcPerson, UtcRoom, UtcSubject, User,
                      now)
from ..security import Refusal
from ..settings import Config
from . import documents as document_rules
from . import index, search, suggest
from . import tasks as task_rules
from .jmap import Jmap, JmapError
from .matrix import Matrix, MatrixError, WorkerMatrix
from .spaces import Space, spaces_of
from .tasks import TaskError, Vikunja

LIST_LIMIT = 2000  # items read for one list; older ones are reached through their thread
SUGGESTED_LIMIT = 100  # open suggestions listed at once ("Suggested tasks")
SHOWN_FOLDERS = (FOLDER_INBOX, FOLDER_REQUESTS, FOLDER_UNSORTED)  # not shown: items in Junk or from blocked people


class NameIn(BaseModel):
    name: str = Field(max_length=200)


class SubjectIn(BaseModel):
    name: str = Field(max_length=120)


class TagIn(BaseModel):
    tag: str = Field(max_length=64)


class LinkIn(BaseModel):
    person_id: uuid.UUID | None = None
    identity_id: uuid.UUID | None = None


class IdentityIn(BaseModel):
    kind: str = Field(max_length=16)
    value: str = Field(max_length=320)


class ReplyIn(BaseModel):
    text: str = Field(max_length=200000)


class PersonIn(BaseModel):
    person_id: uuid.UUID


class TaskIn(BaseModel):
    title: str | None = Field(None, max_length=2000)
    due: str | None = Field(None, max_length=40)
    again: bool = False


def default_jmap(space: Space) -> Jmap:
    return Jmap(space.mail.url, space.mail.login())


def default_matrix(space: Space, config: Config | None = None) -> Matrix | WorkerMatrix:
    """The space's Matrix device: through its encryption worker when it has one (replies are then encrypted where
    the room is), otherwise the plain client."""
    if space.matrix.worker_url:
        return WorkerMatrix.from_files(space.name, space.matrix.worker_url,
                                       config.deployment.utc_internal_secret_file if config else '')
    return Matrix(space.matrix.url, space.matrix.token())


def default_vikunja(space: Space) -> Vikunja:
    return Vikunja.for_space(space)


def build_router(config: Config, db: Callable, current: Callable, spaces: Callable[[], dict[str, Space]],
                 jmap_for: Callable[[Space], Jmap] = default_jmap,
                 matrix_for: Callable[[Space], Matrix | WorkerMatrix] | None = None,
                 vikunja_for: Callable[[Space], Vikunja] = default_vikunja) -> APIRouter:
    router = APIRouter(prefix='/api/utc')
    if matrix_for is None:
        def matrix_for(space: Space) -> Matrix | WorkerMatrix:
            return default_matrix(space, config)

    # ------------------------------------------------------------------------------------------------ helpers
    def space_of(user: User, name: str) -> Space:
        if user.space_state == SPACE_CLOSED_BY_DURESS:
            raise Refusal('space_closed_by_duress', 409)
        found = {s.name: s for s in spaces_of(spaces(), user.username)}
        if name not in found:
            raise Refusal('utc_unknown_space', 404)
        return found[name]

    async def person(s: AsyncSession, space: Space, person_id: uuid.UUID) -> UtcPerson:
        row = await s.get(UtcPerson, person_id)
        if row is None or row.space != space.name:
            raise Refusal('utc_not_found', 404)
        return row

    async def item(s: AsyncSession, space: Space, item_id: uuid.UUID) -> UtcItem:
        row = await s.get(UtcItem, item_id)
        if row is None or row.space != space.name:
            raise Refusal('utc_not_found', 404)
        return row

    async def subject(s: AsyncSession, space: Space, name: str) -> UtcSubject:
        name = index.clean_name(name)[:120]
        if not name:
            raise Refusal('utc_name_invalid')
        row = (await s.execute(select(UtcSubject).where(UtcSubject.space == space.name, UtcSubject.name == name))
               ).scalar_one_or_none()
        if row is None:
            row = UtcSubject(id=uuid.uuid4(), space=space.name, name=name)
            s.add(row)
            await s.flush()
        return row

    async def items_out(s: AsyncSession, rows: list[UtcItem]) -> list[dict]:
        ids = [r.id for r in rows]
        idents = {r.identity_id for r in rows if r.identity_id}
        ident_rows = {i.id: i for i in (await s.execute(
            select(UtcIdentity).where(UtcIdentity.id.in_(idents)))).scalars()} if idents else {}
        people = {p.id: p for p in (await s.execute(select(UtcPerson).where(
            UtcPerson.id.in_({i.person_id for i in ident_rows.values()})))).scalars()} if ident_rows else {}
        subjects: dict[uuid.UUID, list[dict]] = {}
        tags: dict[uuid.UUID, list[str]] = {}
        files: dict[uuid.UUID, list[dict]] = {}
        made: dict[uuid.UUID, list[dict]] = {}
        suggested: dict[uuid.UUID, dict] = {}
        papers: dict[uuid.UUID, dict] = {}
        if ids:
            for doc in (await s.execute(select(UtcDocument).where(UtcDocument.item_id.in_(ids)))).scalars():
                papers[doc.item_id] = document_rules.document_out(doc)
            for sug in (await s.execute(select(UtcItemSuggestion).where(UtcItemSuggestion.item_id.in_(ids))
                                        )).scalars():
                suggested[sug.item_id] = suggest.suggestion_out(sug)
            for task in (await s.execute(select(UtcItemTask).where(UtcItemTask.item_id.in_(ids))
                                         .order_by(UtcItemTask.created_at))).scalars():
                made.setdefault(task.item_id, []).append(task_rules.task_out(task))
            for att in (await s.execute(select(UtcAttachment).where(UtcAttachment.item_id.in_(ids))
                                        .order_by(UtcAttachment.name))).scalars():
                files.setdefault(att.item_id, []).append({
                    'id': str(att.id), 'name': att.name, 'media_type': att.media_type, 'size': att.size,
                    'kind': att.kind, 'state': att.state, 'target': att.target, 'link': att.link,
                    'reason': att.reason})
            for link, subj in (await s.execute(select(UtcItemSubject, UtcSubject).join(
                    UtcSubject, UtcSubject.id == UtcItemSubject.subject_id).where(UtcItemSubject.item_id.in_(ids)))):
                subjects.setdefault(link.item_id, []).append({'id': str(subj.id), 'name': subj.name})
            for tag in (await s.execute(select(UtcItemTag).where(UtcItemTag.item_id.in_(ids)))).scalars():
                tags.setdefault(tag.item_id, []).append(tag.tag)
        out = []
        for r in rows:
            ident = ident_rows.get(r.identity_id)
            who = people.get(ident.person_id) if ident else None
            out.append({
                'id': str(r.id), 'channel': r.channel, 'kind': r.kind, 'direction': r.direction,
                'source': r.source, 'sent_at': r.sent_at.isoformat(), 'title': r.title, 'preview': r.preview,
                'folder': r.folder, 'sender_name': r.sender_name,
                'identity': {'id': str(ident.id), 'kind': ident.kind, 'value': ident.value} if ident else None,
                'person': {'id': str(who.id), 'name': who.name, 'state': who.state} if who else None,
                'subjects': sorted(subjects.get(r.id, []), key=lambda x: x['name']),
                'tags': sorted(tags.get(r.id, [])),
                'attachments': files.get(r.id, []),
                'tasks': made.get(r.id, []),
                'document': papers.get(r.id),
                'suggestion': suggested.get(r.id) if shows_suggestions(r) else None,
                'can_reply': r.kind == 'message' and (who is None or who.state != PERSON_BLOCKED)})
        return out

    def shows_suggestions(row: UtcItem) -> bool:
        sp = spaces().get(row.space)
        return bool(sp and sp.suggest_tasks and config.utc_suggest_tasks and row.folder in SHOWN_FOLDERS)

    async def folder_items(s: AsyncSession, space: Space, folder: str) -> list[UtcItem]:
        return list((await s.execute(select(UtcItem).where(UtcItem.space == space.name, UtcItem.folder == folder)
                                     .order_by(UtcItem.sent_at.desc()).limit(LIST_LIMIT))).scalars())

    async def card(s: AsyncSession, row: UtcPerson) -> dict:
        idents = (await s.execute(select(UtcIdentity).where(UtcIdentity.person_id == row.id)
                                  .order_by(UtcIdentity.kind, UtcIdentity.value))).scalars().all()
        return {'id': str(row.id), 'name': row.name, 'state': row.state,
                'identities': [{'id': str(i.id), 'kind': i.kind, 'value': i.value, 'display_name': i.display_name}
                               for i in idents],
                'suggestions': [{'id': str(p.id), 'name': p.name} for p in await index.suggestions(s, row)]}

    def grouped(rows: list[dict], key: Callable[[dict], Any]) -> list[dict]:
        groups: dict[Any, dict] = {}
        for r in rows:
            k = key(r)
            if k is None:
                continue
            g = groups.setdefault(k, {'count': 0, 'channels': set(), 'last': r})
            g['count'] += 1
            g['channels'].add(r['channel'])
        return [{'count': g['count'], 'channels': sorted(g['channels']), 'last': g['last']} for g in groups.values()]

    async def fresh_tasks(s: AsyncSession, space: Space, item_ids: list[uuid.UUID]) -> None:
        """An opened thread shows its tasks as Vikunja has them now (read again once older than
        utc_task_cache_seconds); when Vikunja does not answer, the last known state is shown."""
        if not space.tasks or not item_ids:
            return
        rows = list((await s.execute(select(UtcItemTask).where(UtcItemTask.item_id.in_(item_ids),
                                                               UtcItemTask.space == space.name))).scalars())
        if not rows:
            return
        vikunja = vikunja_for(space)
        try:
            if await task_rules.refresh(rows, vikunja, config.utc_task_cache_seconds, space.name):
                await s.commit()
        finally:
            await vikunja.close()

    # ------------------------------------------------------------------------------------------------ calls
    @router.get('/spaces')
    async def list_spaces(who=Depends(current)) -> dict:
        _, user = who
        return {'spaces': [{'name': sp.name, 'kind': sp.kind, 'channels': sp.channels(),
                            'tasks': sp.tasks is not None,
                            'suggestions': bool(sp.suggest_tasks and config.utc_suggest_tasks)}
                           for sp in spaces_of(spaces(), user.username)]}

    @router.get('/{space_name}/threads/contacts')
    async def threads_by_contact(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        rows = await items_out(s, await folder_items(s, space, FOLDER_INBOX))
        threads = grouped(rows, lambda r: r['person']['id'] if r['person'] else None)
        return {'threads': [{'person': t['last']['person'], 'count': t['count'], 'channels': t['channels'],
                             'last': t['last']} for t in threads]}

    @router.get('/{space_name}/threads/subjects')
    async def threads_by_subject(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        subjects = (await s.execute(select(UtcSubject).where(UtcSubject.space == space.name)
                                    .order_by(UtcSubject.name))).scalars().all()
        out = []
        for subj in subjects:
            ids = select(UtcItemSubject.item_id).where(UtcItemSubject.subject_id == subj.id)
            rows = (await s.execute(select(UtcItem).where(UtcItem.id.in_(ids)).order_by(UtcItem.sent_at.desc())
                                    )).scalars().all()
            listed = await items_out(s, list(rows[:1]))
            people = {r.identity_id for r in rows if r.identity_id}
            out.append({'subject': {'id': str(subj.id), 'name': subj.name}, 'count': len(rows),
                        'channels': sorted({r.channel for r in rows}), 'people': len(people),
                        'last': listed[0] if listed else None})
        return {'threads': out}

    @router.get('/{space_name}/people/{person_id}')
    async def get_person(space_name: str, person_id: uuid.UUID, who=Depends(current),
                         s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        return await card(s, await person(s, space, person_id))

    @router.get('/{space_name}/people/{person_id}/items')
    async def person_items(space_name: str, person_id: uuid.UUID, who=Depends(current),
                           s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        idents = select(UtcIdentity.id).where(UtcIdentity.person_id == row.id)
        rows = (await s.execute(select(UtcItem).where(UtcItem.identity_id.in_(idents))
                                .order_by(UtcItem.sent_at).limit(LIST_LIMIT))).scalars().all()
        await fresh_tasks(s, space, [r.id for r in rows])
        return {'person': await card(s, row), 'items': await items_out(s, list(rows))}

    @router.get('/{space_name}/subjects/{subject_id}/items')
    async def subject_items(space_name: str, subject_id: uuid.UUID, who=Depends(current),
                            s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        subj = await s.get(UtcSubject, subject_id)
        if subj is None or subj.space != space.name:
            raise Refusal('utc_not_found', 404)
        ids = select(UtcItemSubject.item_id).where(UtcItemSubject.subject_id == subj.id)
        rows = (await s.execute(select(UtcItem).where(UtcItem.id.in_(ids)).order_by(UtcItem.sent_at))
                ).scalars().all()
        await fresh_tasks(s, space, [r.id for r in rows])
        return {'subject': {'id': str(subj.id), 'name': subj.name}, 'items': await items_out(s, list(rows))}

    @router.get('/{space_name}/requests')
    async def requests(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        rows = await items_out(s, await folder_items(s, space, FOLDER_REQUESTS))
        groups = grouped(rows, lambda r: r['person']['id'] if r['person'] else None)
        return {'requests': [{'person': g['last']['person'], 'count': g['count'], 'channels': g['channels'],
                              'last': g['last']} for g in groups]}

    @router.get('/{space_name}/junk')
    async def junk(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        return {'items': await items_out(s, await folder_items(s, space, FOLDER_JUNK)),
                'kept_days': config.utc_junk_days}

    @router.get('/{space_name}/subjects')
    async def subjects(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        rows = (await s.execute(select(UtcSubject).where(UtcSubject.space == space.name).order_by(UtcSubject.name)
                                )).scalars().all()
        return {'subjects': [{'id': str(r.id), 'name': r.name} for r in rows]}

    @router.post('/{space_name}/subjects')
    async def new_subject(space_name: str, body: SubjectIn, who=Depends(current),
                          s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await subject(s, space, body.name)
        await s.commit()
        return {'id': str(row.id), 'name': row.name}

    # --- the screener's choices
    @router.post('/{space_name}/people/{person_id}/accept')
    async def accept(space_name: str, person_id: uuid.UUID, who=Depends(current), s: AsyncSession = Depends(db),
                     ) -> dict:
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        if row.state == PERSON_BLOCKED:
            raise Refusal('utc_person_blocked', 409)
        await index.accept(s, row)
        joined = await join_invites(s, space, row)
        await s.commit()
        logs.event('utc_person_accepted', user=who[1].id, space=space.name, count=joined)
        return await card(s, row)

    async def join_invites(s: AsyncSession, space: Space, row: UtcPerson) -> int:
        """Accepting a person also accepts their chat invitations."""
        idents = select(UtcIdentity.id).where(UtcIdentity.person_id == row.id)
        invites = (await s.execute(select(UtcItem).where(UtcItem.identity_id.in_(idents),
                                                         UtcItem.kind == 'invite'))).scalars().all()
        if not invites or not space.matrix:
            return 0
        matrix = matrix_for(space)
        joined = 0
        try:
            for inv in invites:
                try:
                    await matrix.join(inv.source_thread)
                    joined += 1
                except MatrixError:
                    pass
        finally:
            await matrix.close()
        return joined

    @router.post('/{space_name}/people/{person_id}/block')
    async def block(space_name: str, person_id: uuid.UUID, who=Depends(current), s: AsyncSession = Depends(db)
                    ) -> dict:
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        await index.block(s, row)
        await s.commit()
        logs.event('utc_person_blocked', user=who[1].id, space=space.name)
        return await card(s, row)

    @router.post('/{space_name}/people/{person_id}/unblock')
    async def unblock(space_name: str, person_id: uuid.UUID, who=Depends(current), s: AsyncSession = Depends(db)
                      ) -> dict:
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        await index.unblock(s, row)
        await s.commit()
        return await card(s, row)

    @router.post('/{space_name}/people/{person_id}/file')
    async def file_into_subject(space_name: str, person_id: uuid.UUID, body: SubjectIn, who=Depends(current),
                                s: AsyncSession = Depends(db)) -> dict:
        """From Requests: accept the person and file their waiting items into a subject."""
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        if row.state == PERSON_BLOCKED:
            raise Refusal('utc_person_blocked', 409)
        subj = await subject(s, space, body.name)
        idents = select(UtcIdentity.id).where(UtcIdentity.person_id == row.id)
        waiting = (await s.execute(select(UtcItem).where(UtcItem.identity_id.in_(idents),
                                                         UtcItem.folder == FOLDER_REQUESTS))).scalars().all()
        for it in waiting:
            if await s.get(UtcItemSubject, (it.id, subj.id)) is None:
                s.add(UtcItemSubject(item_id=it.id, subject_id=subj.id))
        await index.accept(s, row)
        await join_invites(s, space, row)
        await s.commit()
        return {'person': await card(s, row), 'subject': {'id': str(subj.id), 'name': subj.name}}

    @router.post('/{space_name}/items/{item_id}/not-junk')
    async def not_junk(space_name: str, item_id: uuid.UUID, who=Depends(current), s: AsyncSession = Depends(db)
                       ) -> dict:
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        await index.not_junk(s, row)
        await s.commit()
        return (await items_out(s, [row]))[0]

    # --- documents from the space's Paperless (paper mail and other documents)
    @router.get('/{space_name}/documents/unsorted')
    async def unsorted_documents(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        """Documents not yet tied to a person (no correspondent in Paperless), newest first."""
        space = space_of(who[1], space_name)
        return {'items': await items_out(s, await folder_items(s, space, FOLDER_UNSORTED))}

    @router.post('/{space_name}/items/{item_id}/person')
    async def set_document_person(space_name: str, item_id: uuid.UUID, body: PersonIn, who=Depends(current),
                                  s: AsyncSession = Depends(db)) -> dict:
        """Tie one document to a person by hand; its correspondent (if any) stays where it is."""
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        if row.kind != 'document':
            raise Refusal('utc_person_not_possible', 409)
        target = await person(s, space, body.person_id)
        await document_rules.set_person(s, row, target)
        await s.commit()
        logs.event('utc_document_person_set', user=who[1].id, space=space.name)
        return (await items_out(s, [row]))[0]

    # --- the contact card
    @router.put('/{space_name}/people/{person_id}')
    async def rename(space_name: str, person_id: uuid.UUID, body: NameIn, who=Depends(current),
                     s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        name = index.clean_name(body.name)
        if not name:
            raise Refusal('utc_name_invalid')
        row.name = name
        await s.commit()
        return await card(s, row)

    @router.post('/{space_name}/people/{person_id}/link')
    async def link(space_name: str, person_id: uuid.UUID, body: LinkIn, who=Depends(current),
                   s: AsyncSession = Depends(db)) -> dict:
        """Tie another card (all its identities) or one identity to this person."""
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        if body.identity_id:
            ident = await s.get(UtcIdentity, body.identity_id)
            if ident is None or ident.space != space.name:
                raise Refusal('utc_not_found', 404)
            moving = [ident]
        elif body.person_id:
            other = await person(s, space, body.person_id)
            moving = list((await s.execute(select(UtcIdentity).where(UtcIdentity.person_id == other.id))).scalars())
        else:
            raise Refusal('utc_not_found', 404)
        for ident in moving:
            await index.link(s, row, ident)
        await s.commit()
        logs.event('utc_identity_linked', user=who[1].id, space=space.name, count=len(moving))
        return await card(s, row)

    @router.post('/{space_name}/people/{person_id}/identities')
    async def add_identity(space_name: str, person_id: uuid.UUID, body: IdentityIn, who=Depends(current),
                           s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await person(s, space, person_id)
        value = index.normalize(body.kind, body.value)
        if body.kind not in index.IDENTITY_KINDS or not value or (body.kind == 'email' and '@' not in value) or (
                body.kind == 'matrix' and not (value.startswith('@') and ':' in value)):
            raise Refusal('utc_identity_invalid')
        ident = await index.identity(s, space.name, body.kind, value)
        await index.link(s, row, ident)
        await s.commit()
        return await card(s, row)

    @router.post('/{space_name}/identities/{identity_id}/unlink')
    async def unlink(space_name: str, identity_id: uuid.UUID, who=Depends(current), s: AsyncSession = Depends(db)
                     ) -> dict:
        space = space_of(who[1], space_name)
        ident = await s.get(UtcIdentity, identity_id)
        if ident is None or ident.space != space.name:
            raise Refusal('utc_not_found', 404)
        row = await index.unlink(s, ident)
        await s.commit()
        return await card(s, row)

    # --- subjects and tags on items
    @router.post('/{space_name}/items/{item_id}/subjects')
    async def add_subject(space_name: str, item_id: uuid.UUID, body: SubjectIn, who=Depends(current),
                          s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        subj = await subject(s, space, body.name)
        if await s.get(UtcItemSubject, (row.id, subj.id)) is None:
            s.add(UtcItemSubject(item_id=row.id, subject_id=subj.id))
        await s.commit()
        return (await items_out(s, [row]))[0]

    @router.delete('/{space_name}/items/{item_id}/subjects/{subject_id}')
    async def remove_subject(space_name: str, item_id: uuid.UUID, subject_id: uuid.UUID, who=Depends(current),
                             s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        link_row = await s.get(UtcItemSubject, (row.id, subject_id))
        if link_row:
            await s.delete(link_row)
        await s.commit()
        return (await items_out(s, [row]))[0]

    @router.post('/{space_name}/items/{item_id}/tags')
    async def add_tag(space_name: str, item_id: uuid.UUID, body: TagIn, who=Depends(current),
                      s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        tag = index.clean_name(body.tag).lower()[:64]
        if not tag:
            raise Refusal('utc_name_invalid')
        if await s.get(UtcItemTag, (row.id, tag)) is None:
            s.add(UtcItemTag(item_id=row.id, tag=tag))
        await s.commit()
        return (await items_out(s, [row]))[0]

    @router.delete('/{space_name}/items/{item_id}/tags/{tag}')
    async def remove_tag(space_name: str, item_id: uuid.UUID, tag: str, who=Depends(current),
                         s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        found = await s.get(UtcItemTag, (row.id, tag))
        if found:
            await s.delete(found)
        await s.commit()
        return (await items_out(s, [row]))[0]

    # --- replies go back the way the item came
    @router.post('/{space_name}/items/{item_id}/reply')
    async def reply(space_name: str, item_id: uuid.UUID, body: ReplyIn, who=Depends(current),
                    s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        text = body.text.strip()
        if not text:
            raise Refusal('utc_reply_empty')
        if len(text) > config.utc_reply_max_chars:
            raise Refusal('utc_reply_too_long')
        if row.kind != 'message':
            raise Refusal('utc_reply_not_possible', 409)
        ident = await s.get(UtcIdentity, row.identity_id) if row.identity_id else None
        who_row = await s.get(UtcPerson, ident.person_id) if ident else None
        if who_row and who_row.state == PERSON_BLOCKED:
            raise Refusal('utc_person_blocked', 409)
        sent_at = dt.datetime.now(dt.timezone.utc)
        if row.source == 'jmap':
            if not space.mail or ident is None or ident.kind != 'email':
                raise Refusal('utc_reply_not_possible', 409)
            title = row.title or ''
            title = title if title.lower().startswith('re:') else ('Re: ' + title).strip()
            jmap = jmap_for(space)
            try:
                new_id = await jmap.send(space.mail.account, [{'email': ident.value}], title, text,
                                         in_reply_to=row.message_id)
            except (JmapError, httpx.HTTPError, OSError) as error:
                logs.event('utc_reply_failed', logging.WARNING, space=space.name, source='mail',
                           code=getattr(error, 'kind', type(error).__name__))
                raise Refusal('utc_source_unavailable', 502) from None
            finally:
                await jmap.close()
            new = index.NewItem(source='jmap', source_id=new_id, source_thread=row.source_thread, channel='mail',
                                direction='out', sent_at=sent_at, preview=index.short(text, config.utc_preview_chars),
                                title=title)
        elif row.source == 'matrix':
            if not space.matrix:
                raise Refusal('utc_reply_not_possible', 409)
            matrix = matrix_for(space)
            try:
                event_id = await matrix.send_text(row.source_thread, text, reply_to=row.source_id)
            except (MatrixError, httpx.HTTPError, OSError) as error:
                logs.event('utc_reply_failed', logging.WARNING, space=space.name, source='matrix',
                           code=getattr(error, 'kind', type(error).__name__))
                raise Refusal('utc_source_unavailable', 502) from None
            finally:
                await matrix.close()
            room = (await s.execute(select(UtcRoom).where(UtcRoom.space == space.name,
                                                          UtcRoom.room_id == row.source_thread))).scalar_one_or_none()
            new = index.NewItem(source='matrix', source_id=event_id, source_thread=row.source_thread,
                                channel=room.channel if room else row.channel, direction='out', sent_at=sent_at,
                                preview=index.short(text, config.utc_preview_chars), title=row.title)
        else:
            raise Refusal('utc_reply_not_possible', 409)
        out, _ = await index.put_item(s, space.name, ident, new)
        for link_row in (await s.execute(select(UtcItemSubject).where(UtcItemSubject.item_id == row.id))).scalars():
            # A reply stays in the subjects of the item it answers.
            if await s.get(UtcItemSubject, (out.id, link_row.subject_id)) is None:
                s.add(UtcItemSubject(item_id=out.id, subject_id=link_row.subject_id))
        await s.commit()
        logs.event('utc_reply_sent', user=who[1].id, space=space.name, source=row.source)
        return (await items_out(s, [out]))[0]

    # --- tasks from messages, into the space's Vikunja
    @router.get('/{space_name}/items/{item_id}')
    async def get_item(space_name: str, item_id: uuid.UUID, who=Depends(current), s: AsyncSession = Depends(db)
                       ) -> dict:
        """One item (the web client opens its thread from a task's link back)."""
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        await fresh_tasks(s, space, [row.id])
        return (await items_out(s, [row]))[0]

    @router.post('/{space_name}/items/{item_id}/task')
    async def make_task(space_name: str, item_id: uuid.UUID, body: TaskIn, who=Depends(current),
                        s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        if not space.tasks:
            raise Refusal('utc_tasks_unavailable', 409)
        # The item's row is locked while the task is made, so two clicks make one task (PostgreSQL).
        row = (await s.execute(select(UtcItem).where(UtcItem.id == item_id).with_for_update())).scalar_one_or_none()
        if row is None or row.space != space.name:
            raise Refusal('utc_not_found', 404)
        if row.kind not in ('message', 'document'):
            raise Refusal('utc_task_not_possible', 409)
        if body.title is not None and body.title.strip():
            title = task_rules.clean_title(body.title)
            if title is None:
                raise Refusal('utc_task_title_invalid')
        elif body.title is not None and body.title != '':
            raise Refusal('utc_task_title_invalid')
        else:
            title = task_rules.default_title(row)
        try:
            due = task_rules.parse_due(body.due)
        except ValueError:
            raise Refusal('utc_task_due_invalid') from None
        vikunja = vikunja_for(space)
        try:
            if not body.again:
                existing = list((await s.execute(select(UtcItemTask).where(
                    UtcItemTask.item_id == row.id, UtcItemTask.space == space.name).order_by(UtcItemTask.created_at)
                    )).scalars())
                await task_rules.refresh(existing, vikunja, config.utc_task_cache_seconds, space.name)
                visible = [t for t in existing if not t.gone]
                if visible:
                    await mark_made(s, row, visible[0], who[1].username)
                    await s.commit()
                    return {'task': task_rules.task_out(visible[0]), 'created': False}
            ident = await s.get(UtcIdentity, row.identity_id) if row.identity_id else None
            person_row = await s.get(UtcPerson, ident.person_id) if ident else None
            sender = row.sender_name or (person_row.name if person_row else '')
            text = task_rules.description(row, task_rules.link_back(config.deployment.origin, space.name, row.id),
                                          config.utc_task_excerpt_chars, sender)
            try:
                made = await make_in_vikunja(vikunja, space, title, text, due)
            except TaskError as error:
                logs.event('utc_task_failed', logging.WARNING, space=space.name, code=error.kind)
                raise Refusal('utc_tasks_unreachable', 502) from None
        finally:
            await vikunja.close()
        task = UtcItemTask(id=uuid.uuid4(), space=space.name, item_id=row.id, task_id=int(made['id']),
                           link=vikunja.link(int(made['id'])), created_by=who[1].username[:64], title=title)
        task_rules.remember(task, made)
        s.add(task)
        await s.flush()
        await mark_made(s, row, task, who[1].username)
        await s.commit()
        logs.event('utc_task_made', user=who[1].id, space=space.name, source=row.source)
        return {'task': task_rules.task_out(task), 'created': True}

    async def mark_made(s: AsyncSession, row: UtcItem, task: UtcItemTask, username: str) -> None:
        """An item that has a task no longer needs its suggestion: an open one is marked made, linked to the task."""
        sug = await s.get(UtcItemSuggestion, row.id)
        if sug is not None and sug.state == SUGGESTION_SUGGESTED:
            sug.state, sug.task_id, sug.decided_by, sug.decided_at = SUGGESTION_MADE, task.id, username[:64], now()

    # --- task suggestions on incoming items
    @router.post('/{space_name}/items/{item_id}/suggestion/dismiss')
    async def dismiss_suggestion(space_name: str, item_id: uuid.UUID, who=Depends(current),
                                 s: AsyncSession = Depends(db)) -> dict:
        """"Not a task": the suggestion stays dismissed (taking the item in again does not bring it back)."""
        space = space_of(who[1], space_name)
        row = await item(s, space, item_id)
        sug = await s.get(UtcItemSuggestion, row.id)
        if sug is None:
            raise Refusal('utc_suggestion_not_found', 404)
        if sug.state == SUGGESTION_MADE:
            raise Refusal('utc_suggestion_made', 409)
        if sug.state == SUGGESTION_SUGGESTED:
            sug.state, sug.decided_by, sug.decided_at = SUGGESTION_DISMISSED, who[1].username[:64], now()
            await s.commit()
            logs.event('utc_suggestion_dismissed', user=who[1].id, space=space.name)
        return (await items_out(s, [row]))[0]

    @router.get('/{space_name}/suggestions')
    async def open_suggestions(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        """Suggested tasks not yet made or dismissed, newest first (items in threads and Requests only)."""
        space = space_of(who[1], space_name)
        if not (space.suggest_tasks and config.utc_suggest_tasks):
            return {'items': [], 'on': False}
        rows = (await s.execute(select(UtcItem).join(UtcItemSuggestion, UtcItemSuggestion.item_id == UtcItem.id).where(
            UtcItemSuggestion.space == space.name, UtcItemSuggestion.state == SUGGESTION_SUGGESTED,
            UtcItem.folder.in_(SHOWN_FOLDERS)).order_by(UtcItem.sent_at.desc()).limit(SUGGESTED_LIMIT))).scalars()
        return {'items': await items_out(s, list(rows)), 'on': True}

    async def make_in_vikunja(vikunja: Vikunja, space: Space, title: str, text: str, due) -> dict:
        project = await vikunja.project()
        try:
            await vikunja.share(project, space.owners)
        except TaskError as error:  # the task is still made; the share is tried again next time
            logs.event('utc_task_share_failed', logging.WARNING, space=space.name, code=error.kind)
        try:
            return await vikunja.create(project, title, text, due)
        except TaskError as error:
            if error.kind not in ('vikunja_http_403', 'vikunja_http_404'):
                raise
        # The project was deleted or archived in Vikunja: find or make it again, once.
        task_rules._projects.pop(vikunja.url, None)
        return await vikunja.create(await vikunja.project(), title, text, due)

    # --- search, within one space
    @router.get('/{space_name}/search')
    async def search_space(space_name: str, q: str = Query('', max_length=1000), who=Depends(current),
                           s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        found = search.words(q)
        if found is None:
            raise Refusal('utc_search_invalid')
        limit = config.utc_search_max_results
        people_rows = await search.people(s, space.name, found, limit)
        return {
            'query': q.strip(),
            'items': await items_out(s, await search.items(s, space.name, found, limit)),
            'people': [{'id': str(p.id), 'name': p.name, 'state': p.state} for p in people_rows],
            'subjects': [{'id': str(subj.id), 'name': subj.name, 'count': n}
                         for subj, n in await search.subjects(s, space.name, found, limit)],
        }

    @router.get('/{space_name}/counts')
    async def counts(space_name: str, who=Depends(current), s: AsyncSession = Depends(db)) -> dict:
        space = space_of(who[1], space_name)
        rows = (await s.execute(select(UtcItem.folder, func.count()).where(UtcItem.space == space.name)
                                .group_by(UtcItem.folder))).all()
        return {folder: n for folder, n in rows}

    return router

