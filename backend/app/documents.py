"""Validation and document extraction. Limit expansion before parsing Office archives."""

import csv
import io
import re
import threading
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any

from .config import settings
from .contracts import Split

MIME = {
    "pdf": {"application/pdf"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    "pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
    "xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    "html": {"text/html"},
    "csv": {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"},
    "txt": {"text/plain"},
    "md": {"text/plain", "text/x-markdown", "text/markdown"},
}
OFFICE = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}
PDF_LOCK = threading.Lock()


class InvalidFile(ValueError):
    """Safe validation message for the user."""


@dataclass(frozen=True)
class Section:
    text: str
    location: str
    page: int | None = None


def validate(filename: str, mime: str, data: bytes) -> str:
    if not filename or len(filename) > 255 or re.search(r"[\x00-\x1f/\\]", filename):
        raise InvalidFile("Invalid filename")
    kind = PurePath(filename).suffix.lower()[1:]
    if kind not in MIME:
        raise InvalidFile("Unsupported file extension")
    if mime.split(";")[0].strip().lower() not in MIME[kind] | {"", "application/octet-stream"}:
        raise InvalidFile("MIME type does not match the extension")
    if not data:
        raise InvalidFile("Empty file")
    if len(data) > settings.upload_mb * 1024**2:
        raise InvalidFile("Upload too large")
    if kind == "pdf":
        if not data.startswith(b"%PDF-"):
            raise InvalidFile("Missing PDF signature")
    elif kind in OFFICE:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                files = archive.infolist()
                if len(files) > 5000 or sum(f.file_size for f in files) > 80 * 1024**2:
                    raise InvalidFile("Office archive exceeds expansion limits")
                if (
                    OFFICE[kind] not in archive.namelist()
                    or "[Content_Types].xml" not in archive.namelist()
                ):
                    raise InvalidFile("Office archive does not match extension")
                for f in files:
                    if (
                        f.flag_bits & 1
                        or f.filename.lower().endswith("vbaproject.bin")
                        or ".." in f.filename.split("/")
                    ):
                        raise InvalidFile("Unsafe or encrypted Office archive")
        except zipfile.BadZipFile as err:
            raise InvalidFile("Invalid Office archive") from err
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as err:
            raise InvalidFile("Text documents must use UTF-8") from err
        if "\x00" in text or data.startswith((b"%PDF-", b"PK\x03\x04")):
            raise InvalidFile("Binary file disguised as text")
    return kind


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]", "", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def slide_text(buffer: io.BytesIO, properties: dict[str, Any]) -> Iterator[Section]:
    """Resolve slide order from OOXML relationships. Never open embedded media."""
    from xml.etree.ElementTree import ParseError

    from defusedxml.common import DefusedXmlException
    from defusedxml.ElementTree import fromstring

    rel_id = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    try:
        with zipfile.ZipFile(buffer) as archive:
            deck = fromstring(archive.read("ppt/presentation.xml"), forbid_dtd=True)
            rels = fromstring(archive.read("ppt/_rels/presentation.xml.rels"), forbid_dtd=True)
            targets = {
                rel.attrib["Id"]: rel.attrib["Target"].removeprefix("/ppt/")
                for rel in rels
                if rel.get("Type", "").endswith("/slide")
                and rel.get("TargetMode", "Internal") == "Internal"
            }
            slides = deck.findall("./{*}sldIdLst/{*}sldId")
            properties["slides"] = len(slides)
            seen = set()
            for page, slide in enumerate(slides, 1):
                target = targets[slide.attrib[rel_id]]
                if not re.fullmatch(r"slides/[A-Za-z0-9_-]+\.xml", target) or target in seen:
                    raise InvalidFile("Invalid or repeated slide reference")
                seen.add(target)
                root = fromstring(archive.read("ppt/" + target), forbid_dtd=True)
                # Paragraphs include text in grouped shapes and table cells. Keep
                # adjacent formatting runs together, preserving source slide order.
                lines = [
                    "".join(run.text or "" for run in para.findall(".//{*}t"))
                    for para in root.findall(".//{*}p")
                ]
                yield Section("\n".join(filter(None, lines)), f"Slide {page}", page)
    except (KeyError, DefusedXmlException, ParseError) as error:
        raise InvalidFile("Invalid slide relationships or unsafe XML") from error


def sections(kind: str, data: bytes, properties: dict[str, Any]) -> Iterator[Section]:
    buffer = io.BytesIO(data)
    if kind == "pdf":
        import pymupdf

        # MuPDF cannot service concurrent calls from different Python threads.
        with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass or len(pdf) > 1500:
                raise InvalidFile("Encrypted or oversized PDF")
            properties.update(pages=len(pdf), title=pdf.metadata.get("title", "")[:250])
            for i, page in enumerate(pdf, 1):
                text = page.get_text("text", sort=True)
                if not text.strip() and settings.ocr_language:
                    ocr = page.get_textpage_ocr(language=settings.ocr_language, full=True)
                    text = page.get_text("text", textpage=ocr)
                yield Section(text, f"Page {i}", i)
    elif kind == "docx":
        from docx import Document
        from docx.text.paragraph import Paragraph

        doc = Document(buffer)
        properties.update(title=doc.core_properties.title, author=doc.core_properties.author)
        label = "Document"
        pending: list[str] = []
        for block in doc.iter_inner_content():
            if isinstance(block, Paragraph):
                if block.style and block.style.name.startswith("Heading"):
                    if pending:
                        yield Section("\n\n".join(pending), label)
                        pending = []
                    label = block.text[:200]
                pending.append(block.text)
            else:
                pending.extend(" | ".join(cell.text for cell in row.cells) for row in block.rows)
        if pending:
            yield Section("\n\n".join(pending), label)
    elif kind == "pptx":
        yield from slide_text(buffer, properties)
    elif kind == "xlsx":
        import openpyxl

        book = openpyxl.load_workbook(buffer, read_only=True, data_only=True, keep_links=False)
        try:
            properties["sheets"] = book.sheetnames
            for sheet in book:
                if (sheet.max_column or 0) > 512 or (sheet.max_row or 0) > 50000:
                    raise InvalidFile("Worksheet exceeds row or column limits")
                for i, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    yield Section(
                        " | ".join(str(cell) for cell in row if cell is not None),
                        f"{sheet.title} · row {i}",
                    )
        finally:
            book.close()
    else:
        raw = data.decode("utf-8-sig")
        if kind == "csv":
            for i, cells in enumerate(csv.reader(io.StringIO(raw)), 1):
                yield Section(" | ".join(cells), f"Row {i}")
        elif kind == "html":
            from bs4 import BeautifulSoup

            html = BeautifulSoup(raw, "html.parser")
            for tag in html(["script", "style", "noscript", "iframe", "svg", "template"]):
                tag.decompose()
            yield Section(html.get_text("\n", strip=True), "HTML")
        elif kind == "md":
            for part in re.split(r"(?m)(?=^#{1,6}\s)", raw):
                yield Section(
                    part, part.split("\n")[0][:160] if part.startswith("#") else "Markdown"
                )
        else:
            yield Section(raw, "Text")


def split(section: Section, config: Split) -> Iterator[Section]:
    """Bounded, monotone windows. Token units are Unicode words and punctuation."""
    text = clean(section.text)
    if not text:
        return
    size = config.chunk_size
    if config.strategy == "token":
        starts = [m.start() for m in re.finditer(r"\w{1,64}|[^\s\w]", text)]
        starts.append(len(text))
        for i in range(0, len(starts) - 1, size - config.overlap):
            end = min(i + size, len(starts) - 1)
            yield Section(text[starts[i] : starts[end]].strip(), section.location, section.page)
            if end == len(starts) - 1:
                return
    else:
        breaks = {"fixed": [], "paragraph": ["\n\n"], "recursive": ["\n\n", "\n", ". ", " "]}
        start = 0
        while start < len(text):
            end = start + size
            if end < len(text):
                for sep in breaks[config.strategy]:
                    point = text.rfind(sep, start + max(size // 2, config.overlap + 1), end)
                    if point != -1:
                        end = point + len(sep)
                        break
            piece = text[start:end].strip()
            if piece:
                yield Section(piece, section.location, section.page)
            if end >= len(text):
                return
            start = end - config.overlap


def parse(filename: str, data: bytes, config: Split) -> tuple[list[Section], dict[str, Any]]:
    kind = validate(filename, "", data)
    properties: dict[str, Any] = {"format": kind}
    total = 0
    expanded = 0
    output: list[Section] = []
    for section in sections(kind, data, properties):
        total += len(section.text)
        if total > settings.max_characters:
            raise InvalidFile("Extracted text exceeds the configured character limit")
        for piece in split(section, config):
            expanded += len(piece.text)
            if expanded > settings.max_characters * 3 or len(output) >= 10000:
                raise InvalidFile("Too many chunks. Increase chunk size or reduce overlap")
            output.append(piece)
    if not output:
        raise InvalidFile("No readable text. For scanned PDFs enable OCR")
    properties.update(characters=total)
    return output, properties
