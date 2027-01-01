"""Turns an uploaded file into text and text into chunks. Scanned PDF pages go through OCR."""

import asyncio
import io
import re
from collections.abc import Awaitable, Callable

import pypdfium2
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
# A page with less text than this and at least one image is treated as scanned.
_MIN_PAGE_TEXT = 20
_MAX_PIXELS = 25_000_000
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff\ud800-\udfff]")
TESSERACT_LANGUAGES = "eng+hin+tam"

ReadPage = Callable[[bytes], Awaitable[str]]


class ExtractionError(Exception):
    """The file holds no text that can be used. The message is shown to the Admin."""


def clean_text(text: str) -> str:
    return _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    chunks: list[str] = []
    start = 0
    while start < len(text):
        piece = text[start : start + size]
        if piece.strip():
            chunks.append(piece)
        if start + size >= len(text):
            break
        start += size - overlap
    return chunks


def _docx_text(data: bytes) -> str:
    document = Document(io.BytesIO(data))

    def table_lines(table: Table) -> list[str]:
        lines = []
        for row in table.rows:
            cells = []
            for cell in row.cells:
                if not cells or cells[-1] != cell.text.strip():
                    cells.append(cell.text.strip())
            lines.append(" | ".join(cells))
        return lines

    lines: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            lines.append(block.text)
        elif isinstance(block, Table):
            lines.extend(table_lines(block))
    return "\n".join(lines)


def _pdf_pages(data: bytes) -> list[tuple[str, bool]]:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    pages = []
    for page in reader.pages:
        text = clean_text(page.extract_text() or "")
        scanned = False
        if len(text) < _MIN_PAGE_TEXT:
            try:
                scanned = len(page.images) > 0
            except Exception:  # an image pypdf cannot decode is still an image
                scanned = True
        pages.append((text, scanned))
    return pages


def render_page(data: bytes, index: int, dpi: int = 200) -> bytes:
    """One PDF page as a PNG, reduced when the page is unusually large."""
    with pypdfium2.PdfDocument(data) as document:
        page = document[index]
        width, height = page.get_size()
        scale = dpi / 72
        if width * height * scale * scale > _MAX_PIXELS:
            scale = (_MAX_PIXELS / (width * height)) ** 0.5
        image = page.render(scale=scale).to_pil().convert("L")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _tesseract(png: bytes) -> str:
    import pytesseract
    from PIL import Image

    return pytesseract.image_to_string(Image.open(io.BytesIO(png)), lang=TESSERACT_LANGUAGES, timeout=120)


async def read_page_with_tesseract(png: bytes) -> str:
    return await asyncio.to_thread(_tesseract, png)


async def extract_text(data: bytes, kind: str, read_page: ReadPage) -> str:
    try:
        if kind == "docx":
            text = await asyncio.to_thread(_docx_text, data)
        elif kind == "pdf":
            pages = await asyncio.to_thread(_pdf_pages, data)
        else:
            text = data.decode("utf-8-sig")
    except Exception as exc:
        raise ExtractionError("The file could not be read.") from exc
    if kind == "pdf":
        texts = []
        for index, (page_text, scanned) in enumerate(pages):
            if scanned:
                page_text = await read_page(await asyncio.to_thread(render_page, data, index)) or page_text
            texts.append(page_text)
        text = "\n".join(texts)
    cleaned = clean_text(text)
    if not cleaned:
        raise ExtractionError("No readable text was found in the file.")
    return cleaned
