"""Encrypted backups and restore tests. Run from backend/:
    python -m app.backup keygen         print a new BACKUP_KEY (store it OFF this server, e.g. a password manager)
    python -m app.backup create         database dump + raw files -> BACKUP_DIR/mis-<time>.tar.enc
    python -m app.backup restore-test   restore the newest backup into a scratch database and check it

Schedule: create nightly, restore-test monthly (or after any upgrade). Copy BACKUP_DIR off-site.
A backup without its key is useless, and a key next to its backups protects nothing: keep them apart.
"""
import datetime as dt
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg2
from cryptography.fernet import Fernet, InvalidToken

from . import db  # noqa: F401  (loads .env)
from .files import storage_root

ROOT = Path(__file__).resolve().parents[2]
TABLES = ["tenants", "users", "branches", "audit_log", "report_types", "submissions", "mappings", "submission_rows",
          "skus", "targets", "report_runs", "report_recipients"]


def backup_dir() -> Path:
    return Path(os.environ.get("BACKUP_DIR", ROOT / "backups"))


def _fernet() -> Fernet:
    key = os.environ.get("BACKUP_KEY")
    if not key:
        raise SystemExit("BACKUP_KEY is not set. Create one with: python -m app.backup keygen")
    return Fernet(key.encode())


def _with_db(url: str, name: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path="/" + name))


def _pg(tool: str, args: list[str], stdin: bytes | None = None) -> bytes:
    """Run pg_dump / pg_restore inside the database container (no Postgres client needed on the host).
    Set BACKUP_PG_CONTAINER to '' to use a locally installed client instead."""
    container = os.environ.get("BACKUP_PG_CONTAINER", "mis-platform-db-1")
    if container:
        cmd, env = ["docker", "exec", "-i", container, tool, "-U", os.environ["POSTGRES_USER"]] + args, None
    else:  # local client (e.g. inside the scheduler container): connection details from the owner URL, via env
        u = urlsplit(os.environ["OWNER_DATABASE_URL"])
        cmd = [tool] + args
        env = {**os.environ, "PGHOST": u.hostname or "localhost", "PGPORT": str(u.port or 5432),
               "PGUSER": u.username or "", "PGPASSWORD": u.password or ""}
    done = subprocess.run(cmd, input=stdin, capture_output=True, timeout=3600, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{tool} failed: {done.stderr.decode(errors='replace')[:500]}")
    return done.stdout


def create(db_name: str | None = None, out_dir: Path | None = None, keep: int | None = None) -> Path:
    db_name = db_name or os.environ["POSTGRES_DB"]
    out_dir = out_dir or backup_dir()
    dump = _pg("pg_dump", ["-Fc", db_name])
    buf = io.BytesIO()
    files = sorted(p for p in storage_root().rglob("*") if p.is_file() and not p.name.endswith(".part"))
    manifest = {"created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "database": db_name,
                "dump_sha256": hashlib.sha256(dump).hexdigest(), "files": len(files)}
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in (("manifest.json", json.dumps(manifest).encode()), ("db.dump", dump)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for p in files:  # raw uploads and reports, stored under their sha256
            tar.add(p, arcname=f"storage/{p.relative_to(storage_root()).as_posix()}")
    # shortcut: whole backup is encrypted in memory (fine up to a few GB); stream it when data grows past that
    token = _fernet().encrypt(buf.getvalue())
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"mis-{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}.tar.enc"
    path.write_bytes(token)
    old = sorted(out_dir.glob("mis-*.tar.enc"))[:-(keep or int(os.environ.get("BACKUP_KEEP", "14")))]
    for p in old:
        p.unlink()
    offsite = os.environ.get("BACKUP_OFFSITE_DIR")  # e.g. a mounted network share or a cloud-synced folder
    if offsite:
        copy = Path(offsite) / path.name
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, copy)  # already encrypted: the copy is safe on storage you do not fully control
        if copy.stat().st_size != path.stat().st_size:
            raise RuntimeError(f"Off-site copy is incomplete: {copy}")
    return path


def restore_test(path: Path | None = None) -> dict:
    """Restore into a scratch database, then check: audit chains intact, row counts sane, files match their hashes."""
    path = path or max(backup_dir().glob("mis-*.tar.enc"), default=None)
    if not path:
        raise SystemExit("No backup found")
    try:
        raw = _fernet().decrypt(path.read_bytes())
    except InvalidToken:
        return {"backup": path.name, "ok": False, "problems": ["cannot decrypt: wrong BACKUP_KEY or damaged file"]}
    problems = []
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        manifest = json.loads(tar.extractfile("manifest.json").read())
        dump = tar.extractfile("db.dump").read()
        stored = [m for m in tar.getmembers() if m.name.startswith("storage/") and m.isfile()]
        for m in stored:
            if hashlib.sha256(tar.extractfile(m).read()).hexdigest() != m.name.rsplit("/", 1)[-1]:
                problems.append(f"file damaged: {m.name}")
    if hashlib.sha256(dump).hexdigest() != manifest["dump_sha256"]:
        problems.append("database dump does not match its checksum")
    if len(stored) != manifest["files"]:
        problems.append(f"expected {manifest['files']} files, found {len(stored)}")

    owner = os.environ["OWNER_DATABASE_URL"]
    scratch = "mis_restore_check"
    admin = psycopg2.connect(_with_db(owner, "postgres"))
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {scratch} WITH (FORCE)")
        cur.execute(f"CREATE DATABASE {scratch}")
    counts = {}
    try:
        _pg("pg_restore", ["--no-owner", "-d", scratch], stdin=dump)
        restored = psycopg2.connect(_with_db(owner, scratch))
        with restored, restored.cursor() as cur:
            for table in TABLES:  # every table must exist and be readable in the restored copy
                cur.execute(f"SELECT count(*) FROM {table}")
                counts[table] = cur.fetchone()[0]
            if counts["tenants"] and not counts["audit_log"]:
                problems.append("restored database has companies but no audit log")
            # Every company's audit chain must be intact in the restored copy.
            cur.execute("""SELECT tenant_id, id FROM (
                               SELECT tenant_id, id, hash, audit_row_hash(a) AS calc, prev_hash,
                                      coalesce(lag(hash) OVER (PARTITION BY tenant_id ORDER BY id), 'genesis') AS expected
                                 FROM audit_log a) x
                            WHERE hash <> calc OR prev_hash <> expected LIMIT 5""")
            problems += [f"audit chain broken: tenant {t}, row {i}" for t, i in cur.fetchall()]
        restored.close()
    except Exception as e:  # report every failure as a failed test, never as a silent pass
        problems.append(f"restore failed: {e}")
    finally:
        with admin.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {scratch} WITH (FORCE)")
        admin.close()
    result = {"backup": path.name, "created_at": manifest["created_at"], "ok": not problems, "problems": problems,
              "rows": counts, "files": len(stored),
              "tested_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    log = backup_dir() / "restore-tests.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(result) + "\n")
    return result


if __name__ == "__main__":
    command = sys.argv[1:]
    if command == ["keygen"]:
        print(Fernet.generate_key().decode())
    elif command == ["create"]:
        print(f"Backup written: {create()}")
    elif command == ["restore-test"]:
        result = restore_test()
        print(ascii({k: v for k, v in result.items() if k != "rows"}))
        sys.exit(0 if result["ok"] else 1)
    else:
        raise SystemExit(__doc__)
