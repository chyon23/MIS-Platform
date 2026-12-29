"""Database access. Every tenant query runs inside tenant_tx(), which sets app.tenant_id for RLS."""
import os
import threading
from contextlib import contextmanager
from pathlib import Path

import psycopg2
import psycopg2.extras
from psycopg2.pool import ThreadedConnectionPool


def _load_env() -> None:
    # Minimal .env reader; real environment variables win.
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


_load_env()
psycopg2.extras.register_uuid()
_pool: ThreadedConnectionPool | None = None
_pool_lock = threading.Lock()
POOL_MAX = int(os.environ.get("DB_POOL_MAX", "20"))
POOL_WAIT = 30  # seconds a request waits for a free connection before it is told to retry
_slots = threading.BoundedSemaphore(POOL_MAX)  # a busy minute queues requests instead of failing "pool exhausted"
_local = threading.local()


class DatabaseBusy(Exception):
    """Every connection stayed in use for POOL_WAIT seconds."""


def pool() -> ThreadedConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:  # first requests after start arrive together; two pools would mix up connections
            if _pool is None:
                _pool = ThreadedConnectionPool(1, POOL_MAX, os.environ["DATABASE_URL"])
    return _pool


def after_commit(fn) -> None:
    """Run fn once the current transaction has committed (never if it rolls back), outside it, so a slow or failing
    email cannot hold a connection or undo what was saved. With no transaction open, fn runs now."""
    stack = getattr(_local, "hooks", None)
    if stack:
        stack[-1].append(fn)
    else:
        _run_hook(fn)


def _run_hook(fn) -> None:
    try:
        fn()
    except Exception as e:  # the data is already saved; a failed notice is logged, not raised to the caller
        print(f"[after-commit] {type(e).__name__}: {ascii(str(e))[:300]}")


@contextmanager
def tx(tenant_id=None, user_id=None):
    """One transaction. With tenant_id, RLS limits every statement to that tenant."""
    if not _slots.acquire(timeout=POOL_WAIT):
        raise DatabaseBusy()
    hooks: list = []
    stack = _local.__dict__.setdefault("hooks", [])
    stack.append(hooks)
    try:
        conn = pool().getconn()
        try:
            with conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                if tenant_id is not None:
                    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
                    cur.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id or ""),))
                yield cur
        finally:
            # a connection broken by a database restart or network drop is discarded, not handed to the next request
            pool().putconn(conn, close=bool(conn.closed))
    finally:
        stack.pop()
        _slots.release()
    for fn in hooks:  # reached only after a commit
        _run_hook(fn)
