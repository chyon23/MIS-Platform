"""Checks on uploaded files and unchanged raw storage, addressed by sha256."""
import hashlib
import io
import os
import zipfile
from pathlib import Path

MAX_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
MAX_UNZIPPED = 100 * 1024 * 1024   # zip-bomb guard for xlsx
OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")


class FileRejected(ValueError):
    pass


def check_file(name: str, data: bytes) -> str:
    """Return the file kind ('xlsx', 'xls', 'csv') or raise FileRejected with a reason users can act on."""
    ext = Path(name).suffix.lower()
    if len(data) == 0:
        raise FileRejected("The file is empty")
    if len(data) > MAX_BYTES:
        raise FileRejected(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    if ext == ".xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()
                if "[Content_Types].xml" not in names:
                    raise FileRejected("This is not a valid Excel file")
                if any(n.lower().endswith("vbaproject.bin") for n in names):
                    raise FileRejected("Files with macros are not accepted; save as a normal .xlsx")
                if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                    raise FileRejected("The Excel file is too large when unpacked")
        except zipfile.BadZipFile:
            raise FileRejected("This is not a valid Excel file")
        return "xlsx"
    if ext == ".xls":
        # shortcut: old .xls can still hold macros; scan with a parser/antivirus in the upload-hardening package
        if not data.startswith(OLE_MAGIC):
            raise FileRejected("This is not a valid .xls file")
        return "xls"
    if ext == ".csv":
        if b"\x00" in data:
            raise FileRejected("This is not a text CSV file")
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise FileRejected("CSV must be saved as UTF-8 (Excel: Save As > CSV UTF-8)")
        return "csv"
    raise FileRejected("Only .xlsx, .xls and .csv files are accepted")


def storage_root() -> Path:
    return Path(os.environ.get("STORAGE_DIR", Path(__file__).resolve().parents[2] / "storage"))


def store(tenant_id, data: bytes) -> str:
    """Write bytes once under storage/<tenant>/<sha256>. The path never uses user input."""
    digest = hashlib.sha256(data).hexdigest()
    folder = storage_root() / str(tenant_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / digest
    if not path.exists():
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        os.replace(tmp, path)
    return digest


def load(tenant_id, digest: str) -> bytes:
    return (storage_root() / str(tenant_id) / digest).read_bytes()
