"""Shared test setup: a throwaway database (mis_test) rebuilt for each test module."""
import os
from urllib.parse import urlsplit, urlunsplit

import psycopg2

from app import db  # loads .env

TEST_DB = "mis_test"


def with_db(url: str, name: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path="/" + name))


def fresh_db() -> str:
    """Recreate mis_test, apply the schema, point the app at it. Returns the owner URL."""
    reset_pool()
    owner = os.environ["OWNER_DATABASE_URL"]
    admin = psycopg2.connect(with_db(owner, "postgres"))
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        cur.execute(f"CREATE DATABASE {TEST_DB}")
    admin.close()
    os.environ["DATABASE_URL"] = with_db(os.environ["DATABASE_URL"], TEST_DB)
    from app import bootstrap
    owner_test = with_db(owner, TEST_DB)
    bootstrap.init(owner_test)
    return owner_test


def reset_pool():
    if db._pool:
        db._pool.closeall()
        db._pool = None
