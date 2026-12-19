"""Alembic environment: runs migrations on the API's own database (FLYP_DATABASE_URL), asynchronously."""
import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from flyp_api.models import Base
from flyp_api.settings import from_environment

target_metadata = Base.metadata


def run(connection):
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def main():
    engine = create_async_engine(from_environment().deployment.database_url)
    async with engine.connect() as connection:
        await connection.run_sync(run)
        await connection.commit()
    await engine.dispose()


asyncio.run(main())
