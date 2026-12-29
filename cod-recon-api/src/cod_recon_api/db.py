from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Request
from psycopg_pool import AsyncConnectionPool


@asynccontextmanager
async def db_lifespan(app, database_url: str) -> AsyncIterator[None]:
    pool = AsyncConnectionPool(database_url, open=False)
    await pool.open()
    app.state.db_pool = pool
    try:
        yield
    finally:
        await pool.close()


def get_db_pool(request: Request) -> AsyncConnectionPool:
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        raise RuntimeError("Database pool is not initialized")
    return pool
