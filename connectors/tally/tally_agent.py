"""MIS Platform agent for TallyPrime. Runs on the PC where Tally runs; standard library only (Python 3.10+).

It asks Tally (its built-in XML server, default http://localhost:9000) for one day's sales vouchers and closing
stock, turns them into CSV, and uploads them to MIS with a branch-scoped API key. If MIS cannot be reached
(power or internet cut), files wait in ./outbox and go with the next run. Nothing is ever written to Tally.

Safety: the requests sent to Tally are fixed in this file (read-only exports); MIS can never send this agent a query
or a command. Each upload carries a manifest (sha256, row count, column total) that MIS checks, and an idempotency
key, so a retry never counts twice. After each run the agent tells MIS whether it worked, so a failing or silent
agent shows up in MIS Setup and its admins are emailed.

Setup on the Tally PC:
  1. TallyPrime: F1 Help > Settings > Connectivity > "TallyPrime acts as" = Server (or Both), port 9000.
  2. Copy tally_agent.ini.example to tally_agent.ini; fill in the MIS address and the API key from MIS Setup.
  3. Try it:  python tally_agent.py check   then   python tally_agent.py run --dry-run
  4. Schedule  python tally_agent.py run  in Windows Task Scheduler (e.g. every evening after closing).

Commands:
  check                       test the connection to Tally and to MIS
  run [--date YYYY-MM-DD]     send sales and closing stock for the date (default: today)
  sales | stock [--date ...]  send only one of them
  protect                     encrypt the API key in tally_agent.ini with Windows DPAPI (this account, this PC)
  add --dry-run to print the CSV instead of sending it.
"""
import base64
import configparser
import csv
import datetime as dt
import hashlib
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

VERSION = "1.2"
HERE = Path(__file__).resolve().parent
OUTBOX, FAILED = HERE / "outbox", HERE / "failed"


# ---------- Windows DPAPI (same as connectors/agent/mis_agent.py; each agent stays one file to copy) ----------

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


def unprotect(value: str) -> str:
    return _dpapi(base64.b64decode(value[6:]), False).decode() if value.startswith("dpapi:") else value


# ---------- talking to Tally ----------

def _envelope(collection: str, tdl: str, day: dt.date, company: str) -> str:
    company_tag = f"<SVCURRENTCOMPANY>{_xml_escape(company)}</SVCURRENTCOMPANY>" if company else ""
    ymd = day.strftime("%Y%m%d")
    return (f"<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE>"
            f"<ID>{collection}</ID></HEADER><BODY><DESC><STATICVARIABLES>"
            f"<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT><SVFROMDATE>{ymd}</SVFROMDATE><SVTODATE>{ymd}</SVTODATE>"
            f"{company_tag}</STATICVARIABLES><TDL><TDLMESSAGE>{tdl}</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>")


def _xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


SALES_TDL = ('<COLLECTION NAME="MISSalesVouchers" ISMODIFY="No"><TYPE>Voucher</TYPE>'
             "<FETCH>Date, VoucherNumber, VoucherTypeName, PartyLedgerName, Amount</FETCH>"
             "<FILTER>MISIsSales</FILTER></COLLECTION>"
             '<SYSTEM TYPE="Formulae" NAME="MISIsSales">$$IsSales:$VoucherTypeName</SYSTEM>')
STOCK_TDL = ('<COLLECTION NAME="MISStockItems" ISMODIFY="No"><TYPE>StockItem</TYPE>'
             "<FETCH>Name, ClosingBalance, ClosingValue</FETCH></COLLECTION>")


def ask_tally(url: str, body: str) -> str:
    req = urllib.request.Request(url, data=body.encode("utf-8"), headers={"Content-Type": "text/xml; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
    except (urllib.error.URLError, OSError) as e:
        raise SystemExit(f"Cannot reach Tally at {url} ({e}). Is TallyPrime open, with the company loaded and "
                         "'TallyPrime acts as Server' on this port?")
    for enc in ("utf-8", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


# Tally sometimes emits control characters (e.g. &#4;) that are not valid XML.
_BAD_CHARS = re.compile(r"&#(?:x0*[0-8bcef]|x0*1[0-9a-f]|0*[0-8]|0*1[1-2]|0*1[4-9]|0*2[0-9]|0*3[01]);", re.I)
_RAW_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _parse(xml_text: str) -> ET.Element:
    return ET.fromstring(_RAW_CTRL.sub("", _BAD_CHARS.sub("", xml_text)))


def _text(el: ET.Element, tag: str) -> str:
    found = el.find(tag)
    return (found.text or "").strip() if found is not None else ""


_NUM = re.compile(r"\(?-?\s*[\d,]+(?:\.\d+)?\)?")


def _number(text: str) -> float | None:
    """'1,500.00' -> 1500.0, '-25 Nos' -> -25.0, '(-)5 Nos' -> -5.0, '' -> None"""
    text = text.strip().replace("(-)", "-")
    m = _NUM.search(text)
    if not m:
        return None
    token = m.group(0)
    negative = token.lstrip("(").lstrip().startswith("-") or (token.startswith("(") and token.endswith(")"))
    value = float(re.sub(r"[^\d.]", "", token))
    return -value if negative else value


def sales_rows(xml_text: str, day: dt.date) -> list[dict]:
    """One row per sales voucher of that day. Amount is reported positive.
    shortcut: sign taken as absolute; credit notes are not sales vouchers, so returns are not netted here."""
    rows, ymd = [], day.strftime("%Y%m%d")
    for v in _parse(xml_text).iter("VOUCHER"):
        if _text(v, "DATE") not in ("", ymd):
            continue  # some Tally versions ignore the date range for collections
        amount = _number(_text(v, "AMOUNT"))
        if amount is None:
            continue
        rows.append({"voucher_no": _text(v, "VOUCHERNUMBER") or v.get("VCHKEY", ""),
                     "party": _text(v, "PARTYLEDGERNAME"), "amount": f"{abs(amount):.2f}"})
    return rows


def stock_rows(xml_text: str) -> list[dict]:
    """One row per stock item: closing quantity (sign kept: negative stock is a data problem MIS will show)."""
    rows = []
    for item in _parse(xml_text).iter("STOCKITEM"):
        name = item.get("NAME") or _text(item, "NAME")
        qty = _number(_text(item, "CLOSINGBALANCE"))
        value = _number(_text(item, "CLOSINGVALUE"))
        if not name or qty is None:
            continue
        if value is not None:  # Tally shows stock value with a debit sign; follow the quantity's sign instead
            value = abs(value) * (-1 if qty < 0 else 1)
        rows.append({"item": name, "closing_qty": f"{qty:g}", "closing_value": "" if value is None else f"{value:.2f}"})
    return rows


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
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    out = {"idempotency_key": f"{report_type}:{day}:{sha[:32]}", "sha256": sha, "row_count": str(len(rows)),
           "agent_version": VERSION}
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


def _post(mis_url: str, api_key: str, path: str, body: bytes, content_type: str) -> dict:
    return _send(mis_url, path, body, content_type, _auth(mis_url, api_key))


def report_run(cfg, ok: bool, error: str = "") -> None:
    """Best effort: a run's outcome is only for MIS's health view, so a failure to report it is ignored."""
    body = json.dumps({"ok": ok, "error": error[:500] or None, "agent_version": VERSION}).encode()
    try:
        _post(cfg["mis"]["url"], cfg["mis"]["api_key"], "/connector/heartbeat", body, "application/json")
    except (ConnectionError, Rejected):
        pass


def upload(mis_url: str, api_key: str, report_type: str, day: str, name: str, data: bytes,
           extra: dict | None = None) -> dict:
    boundary = uuid.uuid4().hex
    parts = []
    for field, value in (("report_type", report_type), ("business_date", day), *(extra or {}).items()):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 f"Content-Type: text/csv\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return _post(mis_url, api_key, "/connector/submissions", b"".join(parts), f"multipart/form-data; boundary={boundary}")


def send_or_queue(cfg, report_type: str, day: str, data: bytes, control_field: str | None = None) -> str:
    name = f"{report_type}_{day}.csv"
    m = manifest(report_type, day, data, control_field)
    try:
        r = upload(cfg["mis"]["url"], cfg["mis"]["api_key"], report_type, day, name, data, m)
        return f"{report_type} {day}: {'already received' if r.get('duplicate') else 'sent'}, {r.get('processing')}"
    except ConnectionError as e:
        OUTBOX.mkdir(exist_ok=True)
        stem = f"{time.strftime('%Y%m%d-%H%M%S')}_{report_type}_{day}"
        (OUTBOX / f"{stem}.csv").write_bytes(data)
        (OUTBOX / f"{stem}.json").write_text(json.dumps({"report_type": report_type, "date": day, "manifest": m}))
        return f"{report_type} {day}: MIS not reachable ({e}); saved to outbox, will retry"


def flush_outbox(cfg) -> list[str]:
    out = []
    for meta in sorted(OUTBOX.glob("*.json")) if OUTBOX.exists() else []:
        info, data = json.loads(meta.read_text()), meta.with_suffix(".csv").read_bytes()
        try:
            upload(cfg["mis"]["url"], cfg["mis"]["api_key"], info["report_type"], info["date"], meta.stem + ".csv", data,
                   info.get("manifest"))
        except ConnectionError:
            out.append(f"outbox: still offline, {meta.stem} kept")
            break
        except Rejected as e:
            FAILED.mkdir(exist_ok=True)
            meta.with_suffix(".csv").replace(FAILED / (meta.stem + ".csv"))
            meta.replace(FAILED / meta.name)
            out.append(f"outbox: {meta.stem} refused by MIS ({e}); moved to failed/")
            continue
        meta.with_suffix(".csv").unlink()
        meta.unlink()
        out.append(f"outbox: {meta.stem} sent")
    return out


# ---------- command line ----------

def load_config(path: Path = HERE / "tally_agent.ini", decrypt: bool = True) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read(path, encoding="utf-8"):
        raise SystemExit(f"Missing {path.name}: copy tally_agent.ini.example and fill it in")
    if decrypt:
        cfg["mis"]["api_key"] = unprotect(cfg["mis"].get("api_key", ""))
    return cfg


def protect_file(path: Path = HERE / "tally_agent.ini") -> bool:
    cfg = load_config(path, decrypt=False)
    key = cfg["mis"].get("api_key", "")
    if not key or key.startswith("dpapi:"):
        return False
    cfg["mis"]["api_key"] = "dpapi:" + base64.b64encode(_dpapi(key.encode(), True)).decode()
    with path.open("w", encoding="utf-8") as f:
        cfg.write(f)
    return True


def main(argv: list[str]) -> int:
    args = list(argv)
    dry = "--dry-run" in args
    if dry:
        args.remove("--dry-run")
    day = dt.date.today()
    if "--date" in args:
        i = args.index("--date")
        day = dt.date.fromisoformat(args[i + 1])
        del args[i:i + 2]
    command = args[0] if args else "run"
    if command == "protect":
        print("API key encrypted for this Windows account" if protect_file() else "Nothing to encrypt")
        return 0
    cfg = load_config()
    tally, company = cfg["tally"].get("url", "http://localhost:9000"), cfg["tally"].get("company", "")

    if command == "check":
        ask_tally(tally, _envelope("MISStockItems", STOCK_TDL, day, company))
        print("Tally: OK")
        try:
            upload(cfg["mis"]["url"], cfg["mis"]["api_key"], "__check__", str(day), "check.csv", b"x\n")
        except Rejected as e:
            print("MIS: reachable, key " + ("OK" if e.args[0].startswith("403") else f"problem: {e}"))
        except ConnectionError as e:
            print(f"MIS: not reachable ({e})")
        return 0

    jobs = {"sales": ("tally_sales", "amount", lambda: to_csv(sales_rows(ask_tally(tally, _envelope("MISSalesVouchers", SALES_TDL, day, company)), day),
                                                     ["voucher_no", "party", "amount"])),
            "stock": ("tally_stock", "closing_value", lambda: to_csv(stock_rows(ask_tally(tally, _envelope("MISStockItems", STOCK_TDL, day, company))),
                                                     ["item", "closing_qty", "closing_value"]))}
    chosen = ["sales", "stock"] if command == "run" else [command]
    if any(c not in jobs for c in chosen):
        print(__doc__)
        return 2
    if dry:
        for c in chosen:
            sys.stdout.write(jobs[c][2]().decode("utf-8"))
        return 0
    try:
        for line in flush_outbox(cfg):
            print(line)
        for c in chosen:
            report_type, control_field, build = jobs[c]
            print(send_or_queue(cfg, report_type, str(day), build(), control_field))
    except BaseException as e:  # Tally closed (SystemExit), file refused, a bug: MIS shows it, then it is raised as before
        report_run(cfg, False, str(e) or type(e).__name__)
        raise
    report_run(cfg, True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
