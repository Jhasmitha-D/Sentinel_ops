"""Checks uploaded files and cleans document text before a model sees it."""

import hashlib
import io
import zipfile
from dataclasses import dataclass

from fastapi import HTTPException, UploadFile, status
from pypdf import PdfReader

from app.guardrails.patterns import RETRIEVED_PATTERNS, fold

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PAGES = 200
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
REMOVED = "[REMOVED-INJECTION-PAYLOAD]"

_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_EXTENSIONS = {"pdf": "pdf", "docx": "docx", "txt": "txt", "text": "txt", "md": "md", "markdown": "md"}
_GENERIC = {"", "application/octet-stream"}
_MIME = {
    "pdf": {"application/pdf"},
    "docx": {_DOCX},
    "txt": {"text/plain"},
    "md": {"text/markdown", "text/x-markdown", "text/plain"},
}
CONTENT_TYPES = {"pdf": "application/pdf", "docx": _DOCX, "txt": "text/plain", "md": "text/markdown"}


@dataclass(frozen=True)
class CheckedUpload:
    data: bytes
    kind: str
    sha256: str


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


async def read_limited(file: UploadFile, limit: int = MAX_UPLOAD_BYTES) -> bytes:
    """Read at most the limit, and stop as soon as it is passed."""
    data = bytearray()
    while chunk := await file.read(64 * 1024):
        data += chunk
        if len(data) > limit:
            raise HTTPException(status_code=413, detail="The file is larger than 5 MB.")
    if not data:
        raise _bad("The file is empty.")
    return bytes(data)


def check_zip_size(data: bytes) -> zipfile.ZipFile:
    """Open a zip only if its contents are small, measuring the real size and not the declared one."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        entries = archive.infolist()
        if len(entries) > MAX_ZIP_ENTRIES or sum(e.file_size for e in entries) > MAX_UNZIPPED_BYTES:
            raise _bad("The document is too large when unzipped.")
        total = 0
        for entry in entries:
            with archive.open(entry) as stream:
                while block := stream.read(256 * 1024):
                    total += len(block)
                    if total > MAX_UNZIPPED_BYTES:
                        raise _bad("The document is too large when unzipped.")
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError, ValueError) as exc:
        raise _bad("The Word document is damaged or protected.") from exc
    return archive


def check_upload(data: bytes, filename: str, content_type: str) -> CheckedUpload:
    """Confirm that the name, the declared type and the content agree, and that limits are met."""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    kind = _EXTENSIONS.get(extension)
    declared = (content_type or "").split(";")[0].strip().lower()
    if kind is None or (declared not in _GENERIC and declared not in _MIME[kind]):
        raise _bad("Only PDF, Word (.docx), text and Markdown files are accepted.")
    if kind == "pdf":
        if not data.startswith(b"%PDF-"):
            raise _bad("The file is not a PDF.")
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted and not reader.decrypt(""):
                raise _bad("The PDF is password protected.")
            pages = len(reader.pages)
        except HTTPException:
            raise
        except Exception as exc:
            raise _bad("The PDF is damaged.") from exc
        if not 1 <= pages <= MAX_PAGES:
            raise _bad(f"The PDF must have between 1 and {MAX_PAGES} pages.")
    elif kind == "docx":
        if not data.startswith(b"PK\x03\x04"):
            raise _bad("The file is not a Word document.")
        names = {entry.filename for entry in check_zip_size(data).infolist()}
        if "word/document.xml" not in names or "[Content_Types].xml" not in names:
            raise _bad("The file is not a Word document.")
        if any(name.lower().endswith("vbaproject.bin") for name in names):
            raise _bad("Word documents with macros are not accepted.")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise _bad("Text files must use UTF-8.") from exc
        if "\x00" in text or not text.strip():
            raise _bad("The file has no readable text.")
    return CheckedUpload(data, kind, hashlib.sha256(data).hexdigest())


def sanitize_retrieved_chunk(text: str) -> tuple[str, bool]:
    """Remove injected instructions from document text, in every supported language."""
    folded = fold(text)
    flagged = False
    for pattern in RETRIEVED_PATTERNS:
        folded, count = pattern.subn(REMOVED, folded)
        flagged = flagged or count > 0
    return (folded, True) if flagged else (text, False)
