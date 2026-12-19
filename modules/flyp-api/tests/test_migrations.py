"""The Alembic migrations build exactly the schema the models describe."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.ext.asyncio import create_async_engine

from flyp_api.models import Base

MODULE = Path(__file__).resolve().parents[1]


def test_migrations_match_models(tmp_path):
    url = f'sqlite+aiosqlite:///{tmp_path / "m.sqlite"}'
    env = dict(os.environ, FLYP_DATABASE_URL=url)
    subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=MODULE, env=env, check=True)

    async def diff():
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            result = await conn.run_sync(lambda c: compare_metadata(MigrationContext.configure(c), Base.metadata))
        await engine.dispose()
        return result
    assert asyncio.run(diff()) == []
