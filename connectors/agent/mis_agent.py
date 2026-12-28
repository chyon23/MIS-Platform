"""MIS Platform general agent: sends daily figures from a customer's own systems to MIS, from inside their network.

Standard library only (Python 3.10+); a database other than SQLite also needs the pyodbc package and an ODBC driver.
Each job in mis_agent.ini reads one report from one source and uploads it as CSV:

  folder  a file the ERP exports on a schedule, e.g.  path = C:\\exports\\sales_{date}.csv
  http    a read-only web API (OData / REST returning JSON), with paging through @odata.nextLink
  sql     a fixed query in a .sql file, run through a read-only login on views (or a read replica)

Safety (what the customer's IT can rely on):
  - Connects out only (HTTPS to MIS). No inbound port, no remote shell. MIS can never send it a query or a command.
  - SQL: only the .sql files named in the ini run, each pinned by its sha256 (`sql_sha256`): a changed file is refused
    until IT records the new hash. The text must be one SELECT/WITH statement; the connection is opened read-only,
    with a timeout and a row cap. The database login itself should still be SELECT-only on named views.
  - Secrets: `python mis_agent.py protect` encrypts the MIS key and the source passwords in the ini with Windows
    DPAPI (only this Windows account on this PC can read them).
  - Every upload carries a manifest (sha256, row count, column total) that MIS checks, and an idempotency key, so a
    retry never counts twice. Files wait in ./outbox while MIS is unreachable. After each run the agent tells MIS
    whether it worked, so MIS Setup shows its health and emails the admins when it goes quiet.

Commands:
  run [--date YYYY-MM-DD] [--dry-run]   run every job (default date: today minus `days_back`, default 1)
  job NAME [--date ...] [--dry-run]     run one job
  hash FILE.sql                         print the sha256 to put in `sql_sha256` after IT reviewed the query
  protect                               encrypt secrets in mis_agent.ini (Windows)
"""
import base64
import configparser
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

VERSION = "1.1"
HERE = Path(__file__).resolve().parent
OUTBOX, FAILED = HERE / "outbox", HERE / "failed"
SECRET_KEYS = ("api_key", "password", "auth_header")  # values `protect` encrypts; read back via _secret()


# ---------- Windows DPAPI (secrets readable only by this Windows account on this PC) ----------

def _dpapi(data: bytes, encrypt: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):  # 0x1: no UI
        raise OSError("Windows could not " + ("encrypt" if encrypt else "decrypt (another user or PC?)"))
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def protect(text: str) -> str:
    return "dpapi:" + base64.b64encode(_dpapi(text.encode(), True)).decode()


def unprotect(value: str) -> str:
    return _dpapi(base64.b64decode(value[6:]), False).decode() if value.startswith("dpapi:") else value


def _secret(section, name: str, default: str = "") -> str:
    return unprotect(section.get(name, default))


# ---------- sources ----------

def _fill(text: str, day: dt.date) -> str:
    return text.replace("{date}", day.isoformat()).replace("{date_compact}", day.strftime("%Y%m%d"))


def from_folder(job, day: dt.date) -> tuple[bytes, str]:
    path = Path(_fill(job["path"], day))
    if not path.is_file():
        raise FileNotFoundError(f"No export file {path} (has the ERP's scheduled export run?)")
    return path.read_bytes(), path.name


def _dig(obj, path: str):
    for part in filter(None, path.split(".")):
        obj = obj[part]
    return obj


def from_http(job, day: dt.date) -> tuple[bytes, str]:
    url, headers, rows = _fill(job["url"], day), {"Accept": "application/json"}, []
    auth = _secret(job, "auth_header")
    if auth:
        name, _, value = auth.partition(":")
        headers[name.strip()] = value.strip()
    for _ in range(int(job.get("max_pages", "100"))):
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=int(job.get("timeout", "120"))) as r:
            body = json.loads(r.read())
        rows += _dig(body, job.get("items", "value"))
        url = body.get("@odata.nextLink") or body.get("odata.nextLink") if isinstance(body, dict) else None
        if not url:
            break
    else:
        raise RuntimeError(f"More than {job.get('max_pages', '100')} pages; raise max_pages or filter the request")
    columns = _columns(job, rows[0].keys() if rows else [])
    return to_csv([{dst: _cell(row.get(src)) for src, dst in columns} for row in rows], [d for _, d in columns]), "api.csv"


def _columns(job, available) -> list[tuple[str, str]]:
    """`columns = SourceName:field_name, ...` picks and renames; without it every column is sent as it is."""
    if not job.get("columns"):
        return [(c, c) for c in available]
    return [tuple(p.strip() for p in pair.split(":", 1)) if ":" in pair else (pair.strip(), pair.strip())
            for pair in job["columns"].split(",") if pair.strip()]


def _cell(value) -> str:
    return "" if value is None else str(value)


_SELECT_ONLY = re.compile(r"^\s*(select|with)\b", re.I)


def checked_query(job) -> str:
    """The reviewed query, or a refusal: pinned by sha256, one SELECT/WITH statement."""
    path = (HERE / job["sql_file"]).resolve()
    text = path.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != job.get("sql_sha256", "").strip().lower():
        raise PermissionError(f"{path.name} differs from the reviewed version (sql_sha256); run `hash` after review")
    body = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S).strip().rstrip(";")
    if not _SELECT_ONLY.match(body) or ";" in body:
        raise PermissionError(f"{path.name} must be a single SELECT (or WITH ... SELECT) statement")
    return body


def from_sql(job, day: dt.date) -> tuple[bytes, str]:
    query, cap = checked_query(job), int(job.get("max_rows", "200000"))
    dsn = _fill(job["dsn"], day)
    password = _secret(job, "password")
    if dsn.startswith("sqlite:"):
        conn = sqlite3.connect(f"file:{dsn[7:]}?mode=ro", uri=True, timeout=30)
    else:
        try:
            import pyodbc
        except ImportError:
            raise SystemExit("This job needs the pyodbc package and an ODBC driver: pip install pyodbc")
        conn = pyodbc.connect(dsn + (f";PWD={password}" if password else ""), readonly=True, timeout=30)
        conn.timeout = int(job.get("timeout", "120"))
    try:
        cur = conn.cursor()
        cur.execute(query, [day.isoformat()] * query.count("?"))
        names = [d[0] for d in cur.description]
        rows = cur.fetchmany(cap + 1)
    finally:
        conn.close()
    if len(rows) > cap:
        raise RuntimeError(f"More than max_rows ({cap}) rows; the query should return one day's figures")
    columns = _columns(job, names)
    data = [{dst: _cell(dict(zip(names, r)).get(src)) for src, dst in columns} for r in rows]
    return to_csv(data, [d for _, d in columns]), "query.csv"


SOURCES = {"folder": from_folder, "http": from_http, "sql": from_sql}


def to_csv(rows: list[dict], columns: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


# ---------- talking to MIS ----------

class Rejected(Exception):
    """MIS answered but refused the file (wrong key, bad data): retrying will not help."""


def manifest(report_type: str, day: str, data: bytes, control_field: str | None = None) -> dict:
    """What MIS checks the file against. The key depends only on the content, so a retry reuses it."""
    sha = hashlib.sha256(data).hexdigest()
    out = {"idempotency_key": f"{report_type}:{day}:{sha[:32]}", "sha256": sha, "agent_version": f"general-{VERSION}"}
    try:
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    except UnicodeDecodeError:
        return out  # not a UTF-8 CSV (e.g. an Excel export): MIS still checks the sha256
    out["row_count"] = str(len(rows))
    if control_field:
        out["control_field"] = control_field
        out["control_total"] = f"{sum(float(r[control_field]) for r in rows if (r[control_field] or '').strip()):.2f}"
    return out


_TOKENS: dict = {}  # api key -> (agent token, expires at), for this run


def _auth(mis_url: str, api_key: str) -> dict:
    """Swap the API key for a 30-minute token, so the key itself crosses the network once per run."""
    held = _TOKENS.get(api_key)
    if not held or held[1] < time.time() + 60:
        try:
            r = _send(mis_url, "/connector/token", b"", "application/json", {"X-API-Key": api_key})
        except Rejected as e:
            if str(e).startswith("404"):  # MIS older than tokens: keep sending the key
                return {"X-API-Key": api_key}
            raise
        held = _TOKENS[api_key] = (r["access_token"], time.time() + r["expires_in"])
    return {"Authorization": f"Bearer {held[0]}"}


def _send(mis_url: str, path: str, body: bytes, content_type: str, auth: dict) -> dict:
    req = urllib.request.Request(f"{mis_url.rstrip('/')}{path}", data=body, method="POST",
                                 headers={"Content-Type": content_type, **auth})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        if 400 <= e.code < 500 and e.code not in (408, 429):
            raise Rejected(f"{e.code}: {detail}")
        raise ConnectionError(f"{e.code}: {detail}")
    except (urllib.error.URLError, OSError) as e:
        raise ConnectionError(str(e))


def _post(cfg, path: str, body: bytes, content_type: str) -> dict:
    key = _secret(cfg["mis"], "api_key")
    return _send(cfg["mis"]["url"], path, body, content_type, _auth(cfg["mis"]["url"], key))


def upload(cfg, report_type: str, day: str, name: str, data: bytes, extra: dict) -> dict:
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in (("report_type", report_type), ("business_date", day), *extra.items())]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 f"Content-Type: application/octet-stream\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return _post(cfg, "/connector/submissions", b"".join(parts), f"multipart/form-data; boundary={boundary}")


def report_run(cfg, ok: bool, error: str = "") -> None:
    """Best effort: the outcome is only for MIS's health view, so a failure to report it is ignored."""
    body = json.dumps({"ok": ok, "error": error[:500] or None, "agent_version": f"general-{VERSION}"}).encode()
    try:
        _post(cfg, "/connector/heartbeat", body, "application/json")
    except (ConnectionError, Rejected):
        pass


def send_or_queue(cfg, report_type: str, day: str, name: str, data: bytes, control_field: str | None) -> str:
    m = manifest(report_type, day, data, control_field)
    try:
        r = upload(cfg, report_type, day, name, data, m)
        return f"{report_type} {day}: {'already received' if r.get('duplicate') else 'sent'}"
    except ConnectionError as e:
        OUTBOX.mkdir(exist_ok=True)
        stem = f"{time.strftime('%Y%m%d-%H%M%S')}_{report_type}_{day}"
        (OUTBOX / f"{stem}.dat").write_bytes(data)
        (OUTBOX / f"{stem}.json").write_text(json.dumps({"report_type": report_type, "date": day, "name": name,
                                                          "manifest": m}))
        return f"{report_type} {day}: MIS not reachable ({e}); saved to outbox, will retry"


def flush_outbox(cfg) -> list[str]:
    out = []
    for meta in sorted(OUTBOX.glob("*.json")) if OUTBOX.exists() else []:
        info, data = json.loads(meta.read_text()), meta.with_suffix(".dat").read_bytes()
        try:
            upload(cfg, info["report_type"], info["date"], info["name"], data, info["manifest"])
        except ConnectionError:
            out.append(f"outbox: still offline, {meta.stem} kept")
            break
        except Rejected as e:
            FAILED.mkdir(exist_ok=True)
            meta.with_suffix(".dat").replace(FAILED / (meta.stem + ".dat"))
            meta.replace(FAILED / meta.name)
            out.append(f"outbox: {meta.stem} refused by MIS ({e}); moved to failed/")
            continue
        meta.with_suffix(".dat").unlink()
        meta.unlink()
        out.append(f"outbox: {meta.stem} sent")
    return out


# ---------- command line ----------

def load_config(path: Path = HERE / "mis_agent.ini") -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read(path, encoding="utf-8"):
        raise SystemExit(f"Missing {path.name}: copy mis_agent.ini.example and fill it in")
    return cfg


def jobs_of(cfg) -> dict:
    return {s[4:]: cfg[s] for s in cfg.sections() if s.startswith("job:")}


def run_job(cfg, job, day: dt.date, dry: bool) -> str:
    if job.get("source") not in SOURCES:
        raise SystemExit(f"Unknown source '{job.get('source')}' (use: {', '.join(SOURCES)})")
    data, name = SOURCES[job["source"]](job, day)
    if dry:
        return data.decode("utf-8", errors="replace")
    return send_or_queue(cfg, job["report_type"], day.isoformat(), name, data, job.get("control_field") or None)


def protect_file(path: Path = HERE / "mis_agent.ini") -> int:
    cfg = load_config(path)
    changed = 0
    for section in cfg.sections():
        for name in SECRET_KEYS:
            value = cfg[section].get(name, "")
            if value and not value.startswith("dpapi:"):
                cfg[section][name] = protect(value)
                changed += 1
    with path.open("w", encoding="utf-8") as f:
        cfg.write(f)
    return changed


def main(argv: list[str]) -> int:
    args = list(argv)
    dry = "--dry-run" in args
    if dry:
        args.remove("--dry-run")
    day = None
    if "--date" in args:
        i = args.index("--date")
        day = dt.date.fromisoformat(args[i + 1])
        del args[i:i + 2]
    command = args[0] if args else "run"
    if command == "hash" and len(args) == 2:
        print(hashlib.sha256(Path(args[1]).read_text(encoding="utf-8").encode("utf-8")).hexdigest())
        return 0
    if command == "protect":
        print(f"{protect_file()} secret(s) encrypted for this Windows account")
        return 0
    cfg = load_config()
    jobs = jobs_of(cfg)
    if command == "job" and len(args) == 2 and args[1] in jobs:
        chosen = [args[1]]
    elif command == "run":
        chosen = list(jobs)
    else:
        print(__doc__)
        return 2
    day = day or dt.date.today() - dt.timedelta(days=int(cfg["mis"].get("days_back", "1")))
    if dry:
        for name in chosen:
            sys.stdout.write(run_job(cfg, jobs[name], day, True))
        return 0
    try:
        for line in flush_outbox(cfg):
            print(line)
        for name in chosen:
            print(run_job(cfg, jobs[name], day, False))
    except BaseException as e:  # a source down, a file refused, a bug: MIS shows it, then it is raised as before
        report_run(cfg, False, f"{type(e).__name__}: {e}")
        raise
    report_run(cfg, True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
