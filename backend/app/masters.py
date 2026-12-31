"""Master data uploaded from Excel/CSV: SKUs (product list), monthly branch and DSR targets, and parties (shops)
with their credit limit.
A file is saved only if it has no blocking errors; rows are added or updated, never deleted.
"""
import datetime as dt
import io
import re
from typing import Literal

import xlsxwriter
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response

from . import audit
from .db import tx
from .deps import User, current_user, require
from .files import MAX_BYTES, FileRejected, check_file, store
from .parse import BN_DIGITS, Unreadable, apply_mapping, code_norm, issue, norm_header, read_sheet, to_date
from .portal import STAFF

router = APIRouter(prefix="/masters")

KINDS = {
    "skus": {
        "fields": [{"name": "code", "label": "Code", "type": "text", "required": True},
                   {"name": "name", "label": "Name", "type": "text", "required": True},
                   {"name": "category", "label": "Category", "type": "text"},
                   {"name": "unit_price", "label": "Unit price", "type": "number", "min": 0},
                   {"name": "reorder_level", "label": "Reorder level", "type": "number", "min": 0}],
        "example": ["A100", "Miniket rice 5kg", "Rice", 450, 20],
    },
    "targets": {
        "fields": [{"name": "branch_code", "label": "Branch code", "type": "text", "required": True},
                   {"name": "month", "label": "Month", "type": "text", "required": True},
                   {"name": "amount", "label": "Target amount", "type": "number", "required": True, "min": 0}],
        "example": ["D01", "2027-01", 2500000],
    },
    "dsr_targets": {
        "fields": [{"name": "branch_code", "label": "Branch code", "type": "text", "required": True},
                   {"name": "dsr", "label": "DSR", "type": "text", "required": True},
                   {"name": "month", "label": "Month", "type": "text", "required": True},
                   {"name": "amount", "label": "Target amount", "type": "number", "required": True, "min": 0}],
        "example": ["D01", "Rasel", "2027-01", 450000],
    },
    "parties": {
        "fields": [{"name": "branch_code", "label": "Branch code", "type": "text", "required": True},
                   {"name": "party", "label": "Party", "type": "text", "required": True},
                   {"name": "credit_limit", "label": "Credit limit", "type": "number", "min": 0}],
        "example": ["D01", "Rahim Store", 50000],
    },
    "beat_plans": {
        "fields": [{"name": "branch_code", "label": "Branch code", "type": "text", "required": True},
                   {"name": "dsr", "label": "DSR", "type": "text", "required": True},
                   {"name": "weekday", "label": "Day", "type": "text", "required": True},
                   {"name": "party", "label": "Party", "type": "text", "required": True}],
        "example": ["D01", "Rasel", "Sat", "Rahim Store"],
    },
    "schemes": {
        "fields": [{"name": "code", "label": "Scheme code", "type": "text", "required": True},
                   {"name": "name", "label": "Name", "type": "text", "required": True},
                   {"name": "sku", "label": "SKU", "type": "text", "required": True},
                   {"name": "buy_qty", "label": "Buy qty", "type": "number", "required": True, "min": 0},
                   {"name": "free_qty", "label": "Free qty", "type": "number", "required": True, "min": 0},
                   {"name": "starts", "label": "From", "type": "date", "required": True},
                   {"name": "ends", "label": "To", "type": "date", "required": True},
                   {"name": "claim_rate", "label": "Claim per free unit", "type": "number", "min": 0}],
        "example": ["SC-JAN", "Buy 10 get 1", "A100", 10, 1, "2027-01-01", "2027-01-31", ""],
    },
}
KEYS = {"skus": ["code"], "targets": ["branch_code", "month"], "dsr_targets": ["branch_code", "dsr", "month"],
        "parties": ["branch_code", "party"], "beat_plans": ["branch_code", "dsr", "weekday", "party"], "schemes": ["code"]}
Kind = Literal["skus", "targets", "dsr_targets", "parties", "beat_plans", "schemes"]
# ISO weekday from what people write: 1-7, English or Bangla day names (Friday = 5)
WEEKDAYS = {**{str(i): i for i in range(1, 8)},
            **{d: i + 1 for i, names in enumerate([("mon", "monday", "সোম", "সোমবার"), ("tue", "tuesday", "মঙ্গল", "মঙ্গলবার"),
                ("wed", "wednesday", "বুধ", "বুধবার"), ("thu", "thursday", "বৃহস্পতি", "বৃহস্পতিবার"),
                ("fri", "friday", "শুক্র", "শুক্রবার"), ("sat", "saturday", "শনি", "শনিবার"),
                ("sun", "sunday", "রবি", "রবিবার")]) for d in names}}


def name_norm(text: str) -> str:
    """How a party or DSR name is compared: trimmed, single spaces, case-folded."""
    return " ".join(str(text or "").split()).casefold()


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def parse_month(text: str) -> dt.date:
    """'2027-01', '01/2027', 'Jan 2027' or any full date -> first day of that month."""
    t = str(text).translate(BN_DIGITS).strip()
    for pattern, order in ((r"(\d{4})[-/.](\d{1,2})", "ym"), (r"(\d{1,2})[-/.](\d{4})", "my")):
        m = re.fullmatch(pattern, t)
        if m:
            y, mo = (m.group(1), m.group(2)) if order == "ym" else (m.group(2), m.group(1))
            return dt.date(int(y), int(mo), 1)
    for fmt in ("%b %Y", "%B %Y"):
        try:
            return dt.datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    return to_date(t).replace(day=1)


@router.get("/{kind}/template")
def template(kind: Kind, user: User = Depends(require(*STAFF))):
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet(kind)
    bold = wb.add_format({"bold": True})
    ws.write_row(0, 0, [f["label"] for f in KINDS[kind]["fields"]], bold)
    ws.write_row(1, 0, KINDS[kind]["example"])
    ws.set_column(0, 3, 18)
    wb.close()
    return Response(buf.getvalue(), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{kind}_template.xlsx"'})


@router.post("/{kind}/upload")
def upload(kind: Kind, file: UploadFile = File(...), user: User = Depends(require(*STAFF))):
    data = file.file.read(MAX_BYTES + 1)  # plain def: runs in a worker thread, so DB work does not block the event loop
    try:
        file_kind = check_file(file.filename or "upload", data)
        _, _, rows = read_sheet(file_kind, data)
    except (FileRejected, Unreadable) as e:
        raise HTTPException(422, str(e))
    fields = KINDS[kind]["fields"]
    key = KEYS[kind]
    present = {norm_header(h) for h in (rows[0] if rows else [])}
    columns = {f["name"]: f["label"] for f in fields if f.get("required") or norm_header(f["label"]) in present}
    records, issues, layout_ok = apply_mapping(rows, 1, columns, fields, key)

    with tx(user.tenant_id, user.id) as cur:
        if layout_ok and kind == "skus":
            seen = {}
            for row, r in records:  # "a100" and "A100" are the same product
                n = code_norm(r["code"] or "")
                if n in seen:
                    issues.append(issue("duplicate", row, "code", r["code"], first_row=seen[n]))
                seen.setdefault(n, row)
        if layout_ok and kind == "schemes":
            cur.execute("SELECT code_norm FROM skus WHERE active")
            known = {r["code_norm"] for r in cur.fetchall()}
            for row, r in records:
                if r["sku"] and code_norm(r["sku"]) not in known:
                    issues.append(issue("unknown_code", row, "sku", r["sku"]))
                if r["starts"] and r["ends"] and r["ends"] < r["starts"]:
                    issues.append(issue("not_date", row, "ends", r["ends"]))
                for f in ("buy_qty", "free_qty"):
                    if r[f] is not None and r[f] <= 0:
                        issues.append(issue("below_min", row, f, r[f], limit=0))
        if layout_ok and kind not in ("skus", "schemes"):
            cur.execute("SELECT id, upper(code) AS code FROM branches")
            branches = {b["code"]: b["id"] for b in cur.fetchall()}
            for row, r in records:
                if r["branch_code"] and code_norm(r["branch_code"]) not in branches:
                    issues.append(issue("unknown_code", row, "branch_code", r["branch_code"]))
                if "weekday" in r:
                    day = WEEKDAYS.get(str(r["weekday"] or "").translate(BN_DIGITS).strip().casefold())
                    if day is None:
                        issues.append(issue("not_weekday", row, "weekday", r["weekday"]))
                    r["weekday"] = day
                if "month" not in r:
                    continue
                try:
                    r["month"] = parse_month(r["month"]) if r["month"] else None
                except ValueError:
                    issues.append(issue("not_month", row, "month", r["month"]))
        if not layout_ok or any(i["severity"] == "block" for i in issues):
            return {"saved": False, "issues": issues}

        inserted = updated = 0
        for _, r in records:
            if kind == "skus":
                cur.execute("""INSERT INTO skus (tenant_id, code, code_norm, name, category, unit_price, reorder_level)
                               VALUES (%s, %s, %s, %s, %s, %s, %s)
                               ON CONFLICT (tenant_id, code_norm) DO UPDATE SET code = EXCLUDED.code,
                                   name = EXCLUDED.name,
                                   -- a column left out of the file keeps its current values
                                   category = CASE WHEN %s THEN EXCLUDED.category ELSE skus.category END,
                                   unit_price = CASE WHEN %s THEN EXCLUDED.unit_price ELSE skus.unit_price END,
                                   reorder_level = CASE WHEN %s THEN EXCLUDED.reorder_level ELSE skus.reorder_level END,
                                   active = true, updated_at = now()
                               RETURNING (xmax = 0) AS inserted""",
                            (user.tenant_id, r["code"].strip(), code_norm(r["code"]), r["name"], r["category"],
                             r["unit_price"], r.get("reorder_level"), "category" in columns, "unit_price" in columns,
                             "reorder_level" in columns))
            elif kind == "dsr_targets":
                cur.execute("""INSERT INTO dsr_targets (tenant_id, branch_id, month, dsr, dsr_norm, amount)
                               VALUES (%s, %s, %s, %s, %s, %s)
                               ON CONFLICT (tenant_id, branch_id, month, dsr_norm) DO UPDATE SET dsr = EXCLUDED.dsr,
                                   amount = EXCLUDED.amount, updated_at = now()
                               RETURNING (xmax = 0) AS inserted""",
                            (user.tenant_id, branches[code_norm(r["branch_code"])], r["month"], " ".join(r["dsr"].split()),
                             name_norm(r["dsr"]), r["amount"]))
            elif kind == "beat_plans":
                cur.execute("""INSERT INTO beat_plans (tenant_id, branch_id, dsr, dsr_norm, weekday, party, party_norm)
                               VALUES (%s, %s, %s, %s, %s, %s, %s)
                               ON CONFLICT (tenant_id, branch_id, dsr_norm, weekday, party_norm) DO UPDATE
                                   SET dsr = EXCLUDED.dsr, party = EXCLUDED.party, updated_at = now()
                               RETURNING (xmax = 0) AS inserted""",
                            (user.tenant_id, branches[code_norm(r["branch_code"])], " ".join(r["dsr"].split()),
                             name_norm(r["dsr"]), r["weekday"], " ".join(r["party"].split()), name_norm(r["party"])))
            elif kind == "schemes":
                cur.execute("""INSERT INTO schemes (tenant_id, code, name, sku, sku_norm, buy_qty, free_qty, starts, ends, claim_rate)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                               ON CONFLICT (tenant_id, code) DO UPDATE SET name = EXCLUDED.name, sku = EXCLUDED.sku,
                                   sku_norm = EXCLUDED.sku_norm, buy_qty = EXCLUDED.buy_qty, free_qty = EXCLUDED.free_qty,
                                   starts = EXCLUDED.starts, ends = EXCLUDED.ends, claim_rate = EXCLUDED.claim_rate,
                                   updated_at = now()
                               RETURNING (xmax = 0) AS inserted""",
                            (user.tenant_id, r["code"].strip(), r["name"], r["sku"].strip(), code_norm(r["sku"]),
                             r["buy_qty"], r["free_qty"], r["starts"], r["ends"], r.get("claim_rate")))
            elif kind == "parties":
                cur.execute("""INSERT INTO parties (tenant_id, branch_id, name, name_norm, credit_limit)
                               VALUES (%s, %s, %s, %s, %s)
                               ON CONFLICT (tenant_id, branch_id, name_norm) DO UPDATE SET name = EXCLUDED.name,
                                   credit_limit = CASE WHEN %s THEN EXCLUDED.credit_limit ELSE parties.credit_limit END,
                                   updated_at = now()
                               RETURNING (xmax = 0) AS inserted""",
                            (user.tenant_id, branches[code_norm(r["branch_code"])], " ".join(r["party"].split()),
                             name_norm(r["party"]), r.get("credit_limit"), "credit_limit" in columns))
            else:
                cur.execute("""INSERT INTO targets (tenant_id, branch_id, month, amount) VALUES (%s, %s, %s, %s)
                               ON CONFLICT (tenant_id, branch_id, month) DO UPDATE SET amount = EXCLUDED.amount,
                                   updated_at = now()
                               RETURNING (xmax = 0) AS inserted""",
                            (user.tenant_id, branches[code_norm(r["branch_code"])], r["month"], r["amount"]))
            if cur.fetchone()["inserted"]:
                inserted += 1
            else:
                updated += 1
        digest = store(user.tenant_id, data)  # keep the uploaded master file, like every other upload
        audit.record(cur, user.tenant_id, user.id, f"master.{kind}_uploaded", f"file:{digest}",
                     {"inserted": inserted, "updated": updated, "file": file.filename})
    return {"saved": True, "inserted": inserted, "updated": updated, "issues": issues}


@router.get("/skus")
def list_skus(q: str = "", user: User = Depends(current_user)):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT count(*) AS n FROM skus WHERE active")
        total = cur.fetchone()["n"]
        cur.execute("SELECT code, name, category, unit_price, reorder_level FROM skus WHERE active"
                    " AND (code_norm LIKE %s OR name ILIKE %s) ORDER BY code_norm LIMIT 200",
                    (f"%{code_norm(q)}%", f"%{q.strip()}%"))
        return {"total": total, "items": cur.fetchall()}


@router.get("/targets")
def list_targets(month: str | None = None, user: User = Depends(current_user)):
    try:
        first = parse_month(month) if month else dt.date.today().replace(day=1)
    except ValueError:
        raise HTTPException(422, "Month must look like 2027-01")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT b.code AS branch_code, b.name AS branch_name, t.amount FROM branches b"
                    " LEFT JOIN targets t ON t.branch_id = b.id AND t.month = %s"
                    " WHERE %s::uuid IS NULL OR b.id = %s::uuid ORDER BY b.code",
                    (first, user.branch_id, user.branch_id))
        return {"month": first.isoformat()[:7], "items": cur.fetchall()}


@router.get("/parties")
def list_parties(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT b.code AS branch_code, p.name, p.credit_limit FROM parties p JOIN branches b ON b.id = p.branch_id"
                    " ORDER BY b.code, p.name_norm LIMIT 500")
        return cur.fetchall()


@router.get("/dsr_targets")
def list_dsr_targets(month: str | None = None, user: User = Depends(require(*STAFF))):
    try:
        first = parse_month(month) if month else dt.date.today().replace(day=1)
    except ValueError:
        raise HTTPException(422, "Month must look like 2027-01")
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT b.code AS branch_code, t.dsr, t.amount FROM dsr_targets t JOIN branches b ON b.id = t.branch_id"
                    " WHERE t.month = %s ORDER BY b.code, t.dsr_norm", (first,))
        return {"month": first.isoformat()[:7], "items": cur.fetchall()}


@router.get("/beat_plans")
def list_beat_plans(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT b.code AS branch_code, p.dsr, p.weekday, count(*) AS shops FROM beat_plans p"
                    " JOIN branches b ON b.id = p.branch_id GROUP BY 1, 2, 3 ORDER BY 1, 2, 3")
        return cur.fetchall()


@router.get("/schemes")
def list_schemes(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT code, name, sku, buy_qty, free_qty, starts, ends, claim_rate FROM schemes ORDER BY starts DESC, code")
        return cur.fetchall()
