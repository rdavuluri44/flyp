"""Search across one space's threads: messages (subject line, sender, text), people and subjects.

Rules (docs/guides/unified-threaded-communication.md, "Search"):

* One space at a time: every query is limited to the space's own rows; nothing reads another space.
* Every word must match, as the start of a word ("tick" finds "tickets"), in any case. No language stemming, so
  names, addresses and mixed languages are found as written.
* Messages in threads and in Requests, and documents (also Unsorted ones), are searched; Junk and blocked people's
  items are not. A document's text is Paperless's text (OCR), cut like a message's.
* On PostgreSQL the full-text index (`search_vector`, migration 0003) answers; other databases (the tests' SQLite)
  read the text columns.
"""
from __future__ import annotations

import re

from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import FOLDER_INBOX, FOLDER_REQUESTS, FOLDER_UNSORTED, UtcIdentity, UtcItem, UtcItemSubject, UtcPerson, UtcSubject

MIN_CHARS, MAX_CHARS, MAX_WORDS = 2, 200, 8


def words(query: str) -> list[str] | None:
    """The query's words (letters and digits, lower case), or None when the query is not searchable."""
    query = (query or '').strip()
    if not MIN_CHARS <= len(query) <= MAX_CHARS:
        return None
    found = [w for w in re.findall(r'\w+', query.lower()) if w]
    return found[:MAX_WORDS] or None


def ts_query(found: list[str]) -> str:
    """A PostgreSQL tsquery: every word as a prefix. Words hold only letters, digits and underscores, so nothing in
    them is tsquery syntax; the text is still passed as a bound value."""
    return ' & '.join(f'{w}:*' for w in found)


async def items(s: AsyncSession, space: str, found: list[str], limit: int) -> list[UtcItem]:
    where = [UtcItem.space == space, UtcItem.folder.in_((FOLDER_INBOX, FOLDER_REQUESTS, FOLDER_UNSORTED))]
    if s.bind.dialect.name == 'postgresql':
        match = text("utc_items.search_vector @@ to_tsquery('simple', :q)").bindparams(q=ts_query(found))
        rank = text("ts_rank(utc_items.search_vector, to_tsquery('simple', :q)) DESC").bindparams(
            q=ts_query(found))
        query = select(UtcItem).where(*where, match).order_by(rank, UtcItem.sent_at.desc())
    else:
        haystack = func.lower(UtcItem.title + ' ' + UtcItem.sender_name + ' ' + UtcItem.preview + ' ' +
                              UtcItem.body)
        query = select(UtcItem).where(*where, *[haystack.contains(w, autoescape=True) for w in found]).order_by(
            UtcItem.sent_at.desc())
    return list((await s.execute(query.limit(limit))).scalars())


async def people(s: AsyncSession, space: str, found: list[str], limit: int) -> list[UtcPerson]:
    """People whose card name, or one of whose addresses, numbers or names on a channel, holds every word."""
    card = func.lower(UtcPerson.name + ' ' + func.coalesce(UtcIdentity.value, '') + ' ' +
                      func.coalesce(UtcIdentity.display_name, ''))
    ids = (select(UtcPerson.id).outerjoin(UtcIdentity, UtcIdentity.person_id == UtcPerson.id)
           .where(UtcPerson.space == space, and_(*[card.contains(w, autoescape=True) for w in found])))
    return list((await s.execute(select(UtcPerson).where(UtcPerson.id.in_(ids)).order_by(UtcPerson.name)
                                 .limit(limit))).scalars())


async def subjects(s: AsyncSession, space: str, found: list[str], limit: int) -> list[tuple[UtcSubject, int]]:
    name = func.lower(UtcSubject.name)
    count = (select(func.count()).select_from(UtcItemSubject).where(UtcItemSubject.subject_id == UtcSubject.id)
             .correlate(UtcSubject).scalar_subquery())
    rows = await s.execute(select(UtcSubject, count).where(UtcSubject.space == space,
                                                           *[name.contains(w, autoescape=True) for w in found])
                           .order_by(UtcSubject.name).limit(limit))
    return [(subject, n) for subject, n in rows]
