"""Saved paper layouts: mark the boxes of a company's invoice or memo form once; later photos of that form are read
by the OCR service (OpenCV + Tesseract, OCR_URL, docker service "ocr") from those boxes, with no AI and no cost.

A photo is matched against every saved layout (feature matching), straightened onto the best one, and its boxes are
read. The result is a draft like the AI reader's: the same checks run, and the sender confirms before it is saved.
"""
import base64
import json
import os
import urllib.error
import urllib.request

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError, model_validator

from . import audit
from .db import tx
from .deps import User, require
from .files import FileGone, load, store
from .portal import STAFF, as_uuid

router = APIRouter(prefix="/layouts")
MAX_SAMPLE = 5 * 1024 * 1024
Box = list[float]


class FieldBox(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    box: Box = Field(min_length=4, max_length=4)
    after: str | None = Field(None, max_length=40)   # the value follows this printed label on the line
    before: str | None = Field(None, max_length=40)  # ... and ends before this one


class Column(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    x0: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)


class Table(BaseModel):
    box: Box = Field(min_length=4, max_length=4)
    columns: list[Column] = Field(min_length=1, max_length=20)
    stop_words: list[str] = Field(default_factory=list, max_length=10)  # the table ends at a line with one of these
    stop_column: str | None = None   # the number on that line, in this column ...
    stop_field: str | None = None    # ... goes to this field (e.g. the memo's written total)


class Spec(BaseModel):
    fields: list[FieldBox] = Field(default_factory=list, max_length=30)
    table: Table | None = None
    first_row_only: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def boxes_inside(self):
        for b in [f.box for f in self.fields] + ([self.table.box] if self.table else []):
            x, y, w, h = b
            if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 - x + 1e-6 and 0 < h <= 1 - y + 1e-6):
                raise ValueError("a box must lie inside the page (fractions of its width and height)")
        if not self.fields and not self.table:
            raise ValueError("mark at least one box")
        return self


def _spec(raw: str, cur, report_type: str) -> dict:
    try:
        spec = Spec.model_validate_json(raw)
    except ValidationError as e:
        raise HTTPException(422, f"Layout: {e.errors()[0]['msg']}")
    cur.execute("SELECT fields FROM report_types WHERE code = %s", (report_type,))
    rt = cur.fetchone()
    if not rt:
        raise HTTPException(422, "Unknown report type")
    names = {f["name"] for f in rt["fields"]}
    used = {f.name for f in spec.fields} | ({c.name for c in spec.table.columns} if spec.table else set()) | \
        ({spec.table.stop_field} if spec.table and spec.table.stop_field else set())
    unknown = sorted(used - names)
    if unknown:
        raise HTTPException(422, f"Not fields of {report_type}: {', '.join(unknown)}")
    return spec.model_dump(exclude_none=True)


def _image(data: bytes) -> None:
    if not (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or data[8:12] == b"WEBP"):
        raise HTTPException(422, "The sample must be a PNG, JPEG or WebP picture")
    if len(data) > MAX_SAMPLE:
        raise HTTPException(422, "The sample is larger than 5 MB")


@router.get("")
def list_layouts(user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT id, name, report_type, spec, created_at FROM layouts ORDER BY name")
        return cur.fetchall()


@router.get("/{layout_id}/sample")
def sample(layout_id: str, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT sample_sha256 FROM layouts WHERE id = %s", (as_uuid(layout_id, "layout"),))
        row = cur.fetchone()
    if not row:
        raise HTTPException(404, "Not found")
    try:
        return Response(load(user.tenant_id, row["sample_sha256"]), media_type="image/*",
                        headers={"Cache-Control": "private, max-age=3600"})
    except FileGone:
        raise HTTPException(404, "Sample file is gone")


@router.post("", status_code=201)
def create(name: str = Form(..., min_length=1, max_length=80), report_type: str = Form(...), spec: str = Form(...),
           sample_file: UploadFile = File(..., alias="sample"), user: User = Depends(require(*STAFF))):
    data = sample_file.file.read(MAX_SAMPLE + 1)
    _image(data)
    with tx(user.tenant_id, user.id) as cur:
        clean = _spec(spec, cur, report_type)
        cur.execute("SELECT 1 FROM layouts WHERE name = %s", (name,))
        if cur.fetchone():
            raise HTTPException(409, "A layout with this name already exists")
        sha = store(user.tenant_id, data)
        cur.execute("INSERT INTO layouts (tenant_id, name, report_type, sample_sha256, spec, created_by)"
                    " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                    (user.tenant_id, name, report_type, sha, json.dumps(clean), user.id))
        layout_id = cur.fetchone()["id"]
        audit.record(cur, user.tenant_id, user.id, "layout.created", f"layout:{layout_id}",
                     {"name": name, "report_type": report_type, "sample": sha})
    return {"id": str(layout_id)}


class SpecIn(BaseModel):
    spec: dict


@router.put("/{layout_id}")
def update(layout_id: str, body: SpecIn, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("SELECT report_type FROM layouts WHERE id = %s", (as_uuid(layout_id, "layout"),))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Not found")
        clean = _spec(json.dumps(body.spec), cur, row["report_type"])
        cur.execute("UPDATE layouts SET spec = %s WHERE id = %s", (json.dumps(clean), layout_id))
        audit.record(cur, user.tenant_id, user.id, "layout.changed", f"layout:{layout_id}", {"spec": clean})
    return {"id": layout_id}


@router.delete("/{layout_id}")
def delete(layout_id: str, user: User = Depends(require(*STAFF))):
    with tx(user.tenant_id, user.id) as cur:
        cur.execute("DELETE FROM layouts WHERE id = %s RETURNING name", (as_uuid(layout_id, "layout"),))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Not found")
        audit.record(cur, user.tenant_id, user.id, "layout.deleted", f"layout:{layout_id}", {"name": row["name"]})
    return {"deleted": True}


@router.post("/{layout_id}/try")
def try_layout(layout_id: str, photo: UploadFile = File(...), user: User = Depends(require(*STAFF))):
    """Read a photo with this one layout only, to check the boxes while marking them. Nothing is stored."""
    data = photo.file.read(MAX_SAMPLE + 1)
    _image(data)
    with tx(user.tenant_id, user.id) as cur:
        found = layouts_for(cur, user.tenant_id, only=as_uuid(layout_id, "layout"))
    if not found:
        raise HTTPException(404, "Not found")
    return read_photo(data, found)


# ---------- used by the chat reader ----------

def enabled() -> bool:
    return bool(os.environ.get("OCR_URL"))


def layouts_for(cur, tenant_id, only=None) -> list[dict]:
    """Saved layouts with their sample pictures and field types, ready for the OCR service."""
    cur.execute("SELECT l.id, l.name, l.report_type, l.sample_sha256, l.spec, rt.fields FROM layouts l"
                " JOIN report_types rt ON rt.code = l.report_type" + (" WHERE l.id = %s" if only else ""),
                (only,) if only else ())
    out = []
    for r in cur.fetchall():
        try:
            sample_bytes = load(tenant_id, r["sample_sha256"])
        except FileGone:
            continue
        out.append({"id": str(r["id"]), "name": r["name"], "report_type": r["report_type"], "sample": sample_bytes,
                    "spec": r["spec"], "kinds": {f["name"]: f.get("type", "text") for f in r["fields"]}})
    return out


def read_photo(photo: bytes, layouts: list[dict]) -> dict:
    """The OCR service's reading of one photo: {"template": layout id or None, "rows", "unclear"}."""
    body = json.dumps({"photo": base64.b64encode(photo).decode(),
                       "templates": [{"id": t["id"], "sample": base64.b64encode(t["sample"]).decode(),
                                      "spec": t["spec"], "kinds": t["kinds"]} for t in layouts]}).encode()
    req = urllib.request.Request(os.environ["OCR_URL"].rstrip("/") + "/read", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise HTTPException(422 if e.code == 422 else 502, "Layout reader: " + e.read().decode(errors="replace")[:200])
    except (urllib.error.URLError, OSError):
        raise HTTPException(502, "The layout reader is not running")
