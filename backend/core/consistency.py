"""Shared persistence invariants; no external service calls inside transactions."""
import asyncio
import weakref
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

DAILY_SCHEMA = """CREATE TABLE IF NOT EXISTS workspace_daily_usage(
 workspace_id TEXT NOT NULL,day TEXT NOT NULL,search_calls INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(workspace_id,day));
CREATE TABLE IF NOT EXISTS document_cleanup(
 document_id TEXT NOT NULL,user_id TEXT NOT NULL,version INTEGER NOT NULL,object_key TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(document_id,version));"""

_locks = weakref.WeakValueDictionary()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def uid() -> str:
    return uuid4().hex


@asynccontextmanager
async def local_guard(key):
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        yield


def affected(result):
    return result.rowcount if hasattr(result, "rowcount") else int(result.split()[-1])
