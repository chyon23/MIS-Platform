"""Checks on uploaded files and unchanged raw storage, addressed by sha256."""
import hashlib
import io
import os
import socket
import struct
import zipfile
from pathlib import Path

MAX_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
MAX_UNZIPPED = 100 * 1024 * 1024   # zip-bomb guard for xlsx
OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
# Old .xls keeps VBA in an OLE storage named _VBA_PROJECT (UTF-16 in the directory).
XLS_VBA = "_VBA_PROJECT".encode("utf-16-le")
# Parts of an .xlsx that carry code: VBA, Excel 4.0 macro sheets, ActiveX controls.
XLSX_CODE_PARTS = ("vbaproject.bin", "xl/macrosheets/", "xl/activex/")


class FileRejected(ValueError):
    pass


class ScannerUnavailable(RuntimeError):
    """The virus scanner is configured but did not answer: refuse for now (fail closed), never skip the scan."""


def virus_scan(data: bytes) -> None:
    """Scan with ClamAV (clamd INSTREAM) when CLAMD_HOST is set; no-op otherwise."""
    host = os.environ.get("CLAMD_HOST")
    if not host:
        return
    try:
        with socket.create_connection((host, int(os.environ.get("CLAMD_PORT", "3310"))), timeout=30) as s:
            s.sendall(b"zINSTREAM\0")
            for i in range(0, len(data), 64 * 1024):
                chunk = data[i:i + 64 * 1024]
                s.sendall(struct.pack(">I", len(chunk)) + chunk)
            s.sendall(struct.pack(">I", 0))
            reply = b""
            while not reply.endswith(b"\0"):
                part = s.recv(4096)
                if not part:
                    break
                reply += part
    except OSError as e:
        raise ScannerUnavailable(f"Virus scanner not reachable: {e}") from e
    text = reply.rstrip(b"\0").decode(errors="replace")
    if text.endswith("FOUND"):
        raise FileRejected("The file was flagged by the virus scanner and was not accepted")
    if not text.endswith("OK"):
        raise ScannerUnavailable(f"Virus scanner error: {text[:120]}")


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
                if any(part in n.lower() for n in names for part in XLSX_CODE_PARTS):
                    raise FileRejected("Files with macros are not accepted; save as a normal .xlsx")
                if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                    raise FileRejected("The Excel file is too large when unpacked")
        except zipfile.BadZipFile:
            raise FileRejected("This is not a valid Excel file")
        virus_scan(data)
        return "xlsx"
    if ext == ".xls":
        if not data.startswith(OLE_MAGIC):
            raise FileRejected("This is not a valid .xls file")
        if XLS_VBA in data:
            raise FileRejected("Files with macros are not accepted; save as a normal .xlsx")
        # shortcut: Excel 4.0 (XLM) macro sheets inside .xls are not detected here; the virus scanner covers known ones
        virus_scan(data)
        return "xls"
    if ext == ".csv":
        if b"\x00" in data:
            raise FileRejected("This is not a text CSV file")
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise FileRejected("CSV must be saved as UTF-8 (Excel: Save As > CSV UTF-8)")
        virus_scan(data)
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


class FileGone(Exception):
    """The raw file was deleted under the company's retention period."""


def load(tenant_id, digest: str) -> bytes:
    path = storage_root() / str(tenant_id) / digest
    if not path.exists():
        raise FileGone()
    return path.read_bytes()


def delete(tenant_id, digest: str) -> bool:
    path = storage_root() / str(tenant_id) / digest
    if path.exists():
        path.unlink()
        return True
    return False
