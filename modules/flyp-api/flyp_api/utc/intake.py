"""The UTC intake: the space's encryption worker hands decrypted chat events to the index here.

    POST /internal/utc/<space>/chat     Authorization: Bearer <internal secret>
    {"rooms": {"join": {...}, "invite": {...}, "leave": {...}}}   (shaped like a Matrix /sync response's rooms)
    -> {"count": <items taken in>, "join": [<room ids the worker should join>]}

Only on the internal network: the reverse proxy does not route `/internal/`, a request that came through a proxy
(`X-Forwarded-For`) is refused, and the internal secret is checked in constant time. The body carries message text;
it is never logged (counts only). Refusal codes are listed in docs/guides/unified-threaded-communication.md.
"""
from __future__ import annotations

import hmac
import json
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import logs
from ..security import Refusal
from ..settings import Config
from .spaces import Space
from .worker import take_rooms

MAX_BODY = 8 * 1024 * 1024  # one batch; the worker splits bigger ones


def read_secret(path: str) -> str:
    if not path or not Path(path).is_file():
        return ''
    return Path(path).read_text(encoding='utf-8').strip()


def build_intake_router(config: Config, db: Callable, spaces: Callable[[], dict[str, Space]]) -> APIRouter:
    router = APIRouter(prefix='/internal/utc')
    secret = read_secret(config.deployment.utc_internal_secret_file)

    def authorised(request: Request) -> bool:
        if not secret or request.headers.get('x-forwarded-for') or request.headers.get('x-forwarded-host'):
            return False
        given = request.headers.get('authorization', '')
        return hmac.compare_digest(given.encode(), ('Bearer ' + secret).encode())

    @router.post('/{space_name}/chat')
    async def chat(space_name: str, request: Request, s: AsyncSession = Depends(db)) -> dict:
        if not authorised(request):
            raise Refusal('utc_intake_refused', 401)
        space = spaces().get(space_name)
        if space is None or space.matrix is None or not space.matrix.worker_url:
            raise Refusal('utc_unknown_space', 404)
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise Refusal('utc_intake_invalid', 400)
        try:
            body = json.loads(raw)
        except ValueError:
            raise Refusal('utc_intake_invalid', 400) from None
        rooms = body.get('rooms') if isinstance(body, dict) else None
        if not isinstance(rooms, dict) or not all(isinstance(rooms.get(k, {}), dict)
                                                  for k in ('join', 'invite', 'leave')):
            raise Refusal('utc_intake_invalid', 400)
        count, to_join = await take_rooms(s, config, space, space.matrix.user_id, rooms)
        await s.commit()
        if count:
            logs.event('utc_taken_in', space=space.name, source='matrix', count=count)
        return {'count': count, 'join': to_join}

    return router
