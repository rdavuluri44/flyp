"""Structured logs: one JSON object per line on standard output. Only an event name and whitelisted fields are
written; request bodies, tokens, PINs, PRF salts, keys and usernames never are."""
from __future__ import annotations

import datetime as dt
import json
import logging
import sys

ALLOWED_FIELDS = {'user', 'session', 'reason', 'code', 'status', 'path', 'method', 'count', 'kind', 'ms', 'space',
                  'source'}

_logger = logging.getLogger('flyp_api')


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            'time': dt.datetime.fromtimestamp(record.created, dt.timezone.utc).isoformat(timespec='milliseconds'),
            'level': record.levelname.lower(),
            'event': record.getMessage(),
        }
        entry.update(getattr(record, 'fields', {}))
        return json.dumps(entry, separators=(',', ':'))


def setup() -> None:
    if any(isinstance(h.formatter, JsonFormatter) for h in _logger.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    _logger.addHandler(handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False


def event(name: str, level: int = logging.INFO, **fields) -> None:
    unknown = set(fields) - ALLOWED_FIELDS
    if unknown:
        raise ValueError('log fields not allowed: ' + ', '.join(sorted(unknown)))
    _logger.log(level, name, extra={'fields': {k: str(v) for k, v in fields.items() if v is not None}})
