# infrastructure/db/pool.py
from __future__ import annotations

from psycopg_pool import ConnectionPool


def create_pool(database_url: str, min_size: int, max_size: int) -> ConnectionPool:
    pool = ConnectionPool(conninfo=database_url, min_size=min_size, max_size=max_size, open=False)
    pool.open()
    return pool
