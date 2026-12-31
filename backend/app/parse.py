"""Read branch files, map their columns to standard fields, and validate. Pure functions, no database.

Row numbers are the row numbers the user sees in Excel (1-based), so every issue and every
stored row can be traced back to the source file.
"""
import csv
import datetime as dt
import io
import math
import re

from python_calamine import CalamineError, CalamineWorkbook

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
# Whole-cell match only, so products like "Total Care Shampoo" are never skipped.
TOTAL_ROW = re.compile(r"\s*((grand|sub)\s*)?total\s*:?\s*|\s*(সর্ব)?মোট\s*:?\s*", re.I)
MAX_ISSUES = 200


class Unreadable(ValueError):
    pass


def code_norm(code) -> str:
    """How product and branch codes are compared: trimmed, upper-case."""
    return str(code).strip().upper()


def norm_header(value) -> str:
    return re.sub(r"[\s_\-.:]+", " ", str(value).translate(BN_DIGITS)).strip().lower()


def read_sheet(kind: str, data: bytes, sheet: str | None = None) -> tuple[list[str], str, list[list]]:
    """Return (sheet names, chosen sheet, rows). rows[0] is Excel row 1."""
    if kind == "csv":
        text = data.decode("utf-8-sig")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return ["csv"], "csv", [row for row in csv.reader(io.StringIO(text), dialect)]
    try:
        wb = CalamineWorkbook.from_filelike(io.BytesIO(data))
        names = wb.sheet_names
        chosen = sheet if sheet in names else names[0]
        return names, chosen, wb.get_sheet_by_name(chosen).to_python(skip_empty_area=False)
    except (CalamineError, IndexError, ValueError) as e:
        raise Unreadable(f"The file could not be read: {e}") from e


def is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def to_number(value):
    if isinstance(value, bool):
        raise ValueError
    if isinstance(value, (int, float)):
        return _finite(float(value))
    text = re.sub(r"\s+", "", str(value).translate(BN_DIGITS)).replace("\u2212", "-")  # \s covers NBSP from web copies
    text = re.sub(r"(?i)^(tk\.?|bdt|৳)|(tk\.?|bdt|৳|টাকা)$|/[-=]$", "", text).replace(",", "")  # 500 Tk, 12500/-
    negative = text.startswith("(") and text.endswith(")")  # accounting style (1,200)
    return _finite(-float(text[1:-1]) if negative else float(text))


def _finite(x: float) -> float:
    if not math.isfinite(x):  # 'nan', 'inf' in a cell are not numbers; the database would refuse them later
        raise ValueError
    return x


DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d.%m.%y",
                "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y")


def to_date(value) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = str(value).translate(BN_DIGITS).strip()
    for fmt in DATE_FORMATS:  # Bangladesh writes day before month
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError


def convert(value, ftype: str):
    if ftype == "number":
        return to_number(value)
    if ftype == "integer":
        n = to_number(value)
        if n != int(n):
            raise ValueError
        return int(n)
    if ftype == "date":
        return to_date(value).isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # Excel stores codes like 1001 as 1001.0
    return str(value).translate(BN_DIGITS).strip() if isinstance(value, str) else str(value)


def suggest(headers: list, fields: list[dict]) -> dict:
    """Exact match on normalised header text against field name or label."""
    by_norm = {norm_header(h): str(h) for h in headers if not is_blank(h)}
    out = {}
    for f in fields:
        for candidate in (f["name"], f.get("label") or ""):
            if norm_header(candidate) in by_norm:
                out[f["name"]] = by_norm[norm_header(candidate)]
                break
    return out


def rows_from_one(issues: list[dict]) -> list[dict]:
    """The checks count the header as row 1. A chat report has no header the sender ever saw: its first row is row 1."""
    return [{**i, "row": i["row"] - 1} if isinstance(i.get("row"), int) else i for i in issues]


def issue(code: str, row=None, field=None, value=None, severity="block", **params) -> dict:
    out = {"code": code, "severity": severity, "row": row, "field": field}
    if value is not None:
        out["value"] = str(int(value) if isinstance(value, float) and value.is_integer() else value)[:60]  # 760, not 760.0
    return out | params


def apply_mapping(rows: list[list], header_row: int, columns: dict, fields: list[dict],
                  key_fields: list[str], lookups: dict[str, set] | None = None,
                  rules: list[dict] | None = None) -> tuple[list[tuple[int, dict]], list[dict], bool]:
    """Return (records as (excel_row, data), issues, layout_ok). layout_ok=False means the mapping no longer fits.
    lookups: master code sets, e.g. {"sku": {"A100", ...}}; a field with "lookup": "sku" must be in it.
    rules: cross-field checks, e.g. {"type": "product", "fields": ["qty", "price"], "equals": "amount"}."""
    lookups = lookups or {}
    for f in fields:
        if f.get("lookup") and not lookups.get(f["lookup"]):
            issues_note = [issue("lookup_empty", field=f["name"], severity="info", master=f["lookup"])]
            break
    else:
        issues_note = []
    if header_row > len(rows):
        return [], [issue("header_row_missing", row=header_row)], False
    header = [norm_header(h) for h in rows[header_row - 1]]
    index = {}
    issues = []
    for field, source in columns.items():
        if source in (None, ""):
            continue
        try:
            index[field] = header.index(norm_header(source))
        except ValueError:
            issues.append(issue("column_missing", field=field, value=source))
    if issues:
        return [], issues, False

    spec = {f["name"]: f for f in fields}
    records, seen = [], {}
    for excel_row, raw in enumerate(rows[header_row:], start=header_row + 1):
        cells = {f: raw[i] if i < len(raw) else None for f, i in index.items()}
        if all(is_blank(v) for v in cells.values()):
            continue
        if any(isinstance(v, str) and TOTAL_ROW.fullmatch(v) for v in raw):
            # branch files often end with a total line; totals are recomputed, never trusted
            issues.append(issue("total_row_skipped", excel_row, severity="info"))
            continue
        record = {}
        for name, f in spec.items():
            value = cells.get(name)
            sev = f.get("severity", "block")
            if is_blank(value):
                if f.get("required"):
                    issues.append(issue("required", excel_row, name, severity=sev))
                record[name] = None
                continue
            try:
                record[name] = convert(value, f.get("type", "text"))
            except (ValueError, TypeError, OverflowError):
                issues.append(issue(f"not_{f.get('type', 'text')}", excel_row, name, value, sev))
                record[name] = None
                continue
            master = lookups.get(f.get("lookup") or "")
            if master and code_norm(record[name]) not in master:
                issues.append(issue("unknown_code", excel_row, name, value, sev, master=f["lookup"]))
            if f.get("type") in ("number", "integer"):
                if f.get("min") is not None and record[name] < f["min"]:
                    issues.append(issue("below_min", excel_row, name, value, sev, limit=f["min"]))
                if f.get("max") is not None and record[name] > f["max"]:
                    issues.append(issue("above_max", excel_row, name, value, sev, limit=f["max"]))
        for rule in rules or []:
            if rule.get("type") == "product":
                factors = [record.get(n) for n in rule["fields"]]
                total = record.get(rule["equals"])
                if None not in factors and total is not None:
                    expected = 1.0
                    for x in factors:
                        expected *= x
                    if abs(expected - total) > max(1.0, 0.01 * abs(total)):  # rounding and paisa allowed
                        issues.append(issue("product_mismatch", excel_row, rule["equals"], total,
                                            rule.get("severity", "warn"), expected=round(expected, 2),
                                            factors="×".join(rule["fields"])))
            elif rule.get("type") == "sum":
                parts = [record.get(n) for n in rule["fields"]]
                total = record.get(rule["equals"])
                if None not in parts and total is not None and abs(sum(parts) - total) > 0.01:
                    issues.append(issue("sum_mismatch", excel_row, rule["equals"], total, rule.get("severity", "warn"),
                                        expected=round(sum(parts), 2), factors="+".join(rule["fields"])))
            elif rule.get("type") == "lte":
                small, big = record.get(rule["fields"][0]), record.get(rule["equals"])
                if small is not None and big is not None and small > big:
                    issues.append(issue("above_field", excel_row, rule["fields"][0], small, rule.get("severity", "warn"),
                                        other=rule["equals"], limit=big))
        if key_fields:
            key = tuple(record.get(k) for k in key_fields)
            if all(k is not None for k in key):
                if key in seen:
                    issues.append(issue("duplicate", excel_row, ",".join(key_fields), "/".join(map(str, key)),
                                        first_row=seen[key]))
                else:
                    seen[key] = excel_row
        records.append((excel_row, record))
    for rule in rules or []:
        if rule.get("type") == "group_total":
            issues += _group_totals(records, rule)
    if not records:
        issues.append(issue("no_rows"))
    return records, (issues_note + issues)[:MAX_ISSUES], True


def _group_totals(records: list[tuple[int, dict]], rule: dict) -> list[dict]:
    """group_total: fields = [value, group]; per group (e.g. one memo) the values must add up to the total written
    in `equals` (e.g. memo_total) on any of its rows. Groups without a written total are not checked."""
    value, group = rule["fields"]
    groups: dict = {}
    for excel_row, rec in records:
        if rec.get(group) is not None:
            g = groups.setdefault(rec[group], {"row": excel_row, "sum": 0.0, "total": None})
            g["sum"] += rec.get(value) or 0
            if g["total"] is None and rec.get(rule["equals"]) is not None:
                g["total"], g["row"] = rec[rule["equals"]], excel_row
    return [issue("group_total_mismatch", g["row"], rule["equals"], g["total"], rule.get("severity", "warn"),
                  expected=round(g["sum"], 2), group=key)
            for key, g in groups.items()
            if g["total"] is not None and abs(g["sum"] - g["total"]) > max(1.0, 0.005 * abs(g["total"]))]


# Text for issue codes, used in emails (the UI has its own copy).
ISSUE_TEXT = {
    "en": {
        "required": "is empty", "not_number": "is not a number", "not_integer": "is not a whole number",
        "not_date": "is not a date (use DD/MM/YYYY)", "not_text": "is not text", "below_min": "is below {limit}",
        "above_max": "is above {limit}", "duplicate": "is repeated (first on row {first_row})",
        "column_missing": "column not found", "header_row_missing": "header row not found",
        "no_rows": "the file has no data rows", "unreadable": "the file could not be read",
        "total_row_skipped": "total row skipped", "unknown_code": "is not in the {master} list",
        "product_mismatch": "does not match {factors} = {expected}", "lookup_empty": "{master} list is empty, not checked",
        "not_month": "is not a month (use 2027-01)",
        "not_weekday": "is not a day of the week (Sat, Sunday, শনি ... or 1-7)",
        "group_total_mismatch": "lines of {group} add up to {expected}",
        "seen_before": "was already sent on {date} ({branch})",
    },
    "bn": {
        "required": "খালি", "not_number": "সংখ্যা নয়", "not_integer": "পূর্ণসংখ্যা নয়",
        "not_date": "তারিখ নয় (DD/MM/YYYY লিখুন)", "not_text": "লেখা নয়", "below_min": "{limit}-এর কম",
        "above_max": "{limit}-এর বেশি", "duplicate": "একাধিকবার আছে (প্রথম সারি {first_row})",
        "column_missing": "কলাম পাওয়া যায়নি", "header_row_missing": "হেডার সারি পাওয়া যায়নি",
        "no_rows": "ফাইলে কোনো ডেটা সারি নেই", "unreadable": "ফাইলটি পড়া যায়নি",
        "total_row_skipped": "মোট-এর সারি বাদ দেওয়া হয়েছে", "unknown_code": "{master} তালিকায় নেই",
        "product_mismatch": "{factors} = {expected}-এর সাথে মেলে না", "lookup_empty": "{master} তালিকা খালি, যাচাই হয়নি",
        "not_month": "মাস নয় (2027-01 লিখুন)",
        "not_weekday": "সপ্তাহের দিন নয় (শনি, রবি ... বা 1-7 লিখুন)",
        "group_total_mismatch": "{group}-এর লাইনগুলোর যোগফল {expected}",
        "seen_before": "আগেই পাঠানো হয়েছে, {date} ({branch})",
    },
}


def describe(i: dict, lang: str) -> str:
    text = ISSUE_TEXT[lang].get(i["code"], i["code"]).format(**{k: v for k, v in i.items() if k not in ("code",)})
    where = []
    if i.get("row"):
        where.append(("Row " if lang == "en" else "সারি ") + str(i["row"]))
    if i.get("field"):
        where.append(i["field"])
    value = f' "{i["value"]}"' if i.get("value") else ""
    return f"{', '.join(where)}{value}: {text}" if where else text
