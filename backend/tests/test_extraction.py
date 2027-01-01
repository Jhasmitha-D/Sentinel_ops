import asyncio
import io
import struct
import zipfile

import pytest
from docx import Document
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageDraw, ImageFont

from app.guardrails import artifact_scanner
from app.guardrails.artifact_scanner import check_upload, read_limited
from app.services.extraction import ExtractionError, chunk_text, extract_text, read_page_with_tesseract
from app.services.malware import ScannerUnavailable, scan_bytes

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("Leave policy")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Annual leave", "24 days"
    document.add_paragraph("छुट्टी के नियम")
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def scanned_pdf(text: str = "Annual leave is 24 days") -> bytes:
    image = Image.new("RGB", (1240, 400), "white")
    ImageDraw.Draw(image).text((60, 120), text, fill="black", font=ImageFont.load_default(60))
    output = io.BytesIO()
    image.save(output, format="PDF", resolution=150)
    return output.getvalue()


async def no_ocr(_png: bytes) -> str:
    raise AssertionError("OCR must not run")


async def test_word_text_and_tables():
    checked = check_upload(docx_bytes(), "policy.docx", DOCX)
    assert await extract_text(checked.data, checked.kind, no_ocr) == (
        "Leave policy\nAnnual leave | 24 days\nछुट्टी के नियम"
    )


async def test_text_and_markdown():
    for name, mime in (("a.txt", "text/plain"), ("a.md", "text/markdown")):
        checked = check_upload("# विषय\x07".encode(), name, mime)
        assert await extract_text(checked.data, checked.kind, no_ocr) == "# विषय"


async def test_scanned_pdf_is_read_with_tesseract():
    checked = check_upload(scanned_pdf(), "scan.pdf", "application/pdf")
    assert "24 days" in await extract_text(checked.data, checked.kind, read_page_with_tesseract)


async def test_a_page_without_text_is_an_error():
    async def empty(_png: bytes) -> str:
        return ""

    with pytest.raises(ExtractionError):
        await extract_text(scanned_pdf(" "), "pdf", empty)


@pytest.mark.parametrize(
    ("data", "name", "mime"),
    [
        (b"MZ not a pdf", "a.pdf", "application/pdf"),
        (b"%PDF-1.7 broken", "a.pdf", "application/pdf"),
        (b"PK\x03\x04 broken", "a.docx", DOCX),
        (b"hello", "a.exe", "text/plain"),
        (b"hello", "a.txt", "application/pdf"),
        (b"\xff\xfe\x00", "a.txt", "text/plain"),
        (b"a\x00b", "a.txt", "text/plain"),
        (docx_bytes(), "a.pdf", "application/pdf"),
    ],
)
def test_wrong_or_damaged_files_are_refused(data, name, mime):
    with pytest.raises(HTTPException) as error:
        check_upload(data, name, mime)
    assert error.value.status_code == 400


def test_zip_bombs_and_long_pdfs_are_refused(monkeypatch):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "x")
        archive.writestr("word/document.xml", b"0" * (51 * 1024 * 1024))
    with pytest.raises(HTTPException, match="too large"):
        check_upload(output.getvalue(), "a.docx", DOCX)
    monkeypatch.setattr(artifact_scanner, "MAX_PAGES", 0)
    with pytest.raises(HTTPException, match="pages"):
        check_upload(scanned_pdf(), "a.pdf", "application/pdf")


async def test_reading_stops_at_the_limit():
    class Endless(io.BytesIO):
        served = 0

        def read(self, size=-1):
            self.served += size
            return b"x" * size

    source = Endless()
    with pytest.raises(HTTPException) as error:
        await read_limited(UploadFile(source), limit=1024 * 1024)
    assert error.value.status_code == 413
    assert source.served <= 1024 * 1024 + 64 * 1024


def test_chunks_overlap_and_cover_the_text():
    text = "".join(chr(97 + i % 26) for i in range(2000))
    chunks = chunk_text(text)
    assert [len(c) for c in chunks] == [800, 800, 600]
    assert chunks[0][-100:] == chunks[1][:100]
    assert chunk_text("short") == ["short"]


async def fake_clamd(answer: bytes | None = None):
    """A server that speaks the clamd protocol and detects the standard test file."""

    async def serve(reader, writer):
        assert await reader.readexactly(10) == b"zINSTREAM\0"
        data = b""
        while size := struct.unpack("!I", await reader.readexactly(4))[0]:
            data += await reader.readexactly(size)
        found = b"stream: Eicar-Test-Signature FOUND\0" if EICAR in data else b"stream: OK\0"
        writer.write(answer or found)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    return server, f"127.0.0.1:{server.sockets[0].getsockname()[1]}"


async def test_malware_scanner_verdicts():
    server, address = await fake_clamd()
    async with server:
        assert await scan_bytes(b"clean" * 50_000, address)
        assert not await scan_bytes(EICAR, address)
    with pytest.raises(ScannerUnavailable):
        await scan_bytes(b"x", address, wait_seconds=2)
    server, address = await fake_clamd(b"INSTREAM size limit exceeded. ERROR\0")
    async with server:
        with pytest.raises(ScannerUnavailable):
            await scan_bytes(b"x", address)
