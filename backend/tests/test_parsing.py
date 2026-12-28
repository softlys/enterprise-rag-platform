from io import BytesIO
from zipfile import ZipFile

import pymupdf
import pytest
from docx import Document
from openpyxl import Workbook
from pptx import Presentation

from app.contracts import Split
from app.documents import InvalidFile, Section, parse, split, validate


def save(document):
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_office_and_pdf_structure():
    doc = Document()
    doc.add_heading("Rotations", 1)
    doc.add_paragraph("Support rotates monthly.")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "May"
    sections, properties = parse("roster.docx", save(doc), Split())
    assert properties["format"] == "docx"
    assert sections[0].location == "Rotations" and "May" in sections[0].text
    slides = Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[0])
    slide.shapes.title.text = "Incident response"
    sections, _ = parse("response.pptx", save(slides), Split())
    assert sections == [Section("Incident response", "Slide 1", 1)]
    workbook = Workbook()
    workbook.active.title = "Stock"
    workbook.active.append(["Key", "Count"])
    workbook.active.append(["Locks", 8])
    sections, _ = parse("stock.xlsx", save(workbook), Split())
    assert sections[1].location == "Stock · row 2"
    assert "8" in sections[1].text
    pdf = pymupdf.open()
    for label in ["first", "second"]:
        pdf.new_page().insert_text((60, 60), label)
    sections, properties = parse("document.pdf", pdf.tobytes(), Split())
    pdf.close()
    assert sections[1] == Section("second", "Page 2", 2)
    assert properties["pages"] == 2


@pytest.mark.parametrize(
    ("filename", "payload", "expected"),
    [
        ("data.txt", b"Hello\r\n\r\nworld", "Hello\n\nworld"),
        ("notes.md", b"# Scope\n\nZone A", "# Scope\n\nZone A"),
        ("menu.csv", b"Beans,12\nRice,18", "Beans | 12"),
        ("news.html", b"<script>bad()</script><p>Welcome</p>", "Welcome"),
    ],
)
def test_text_formats(filename, payload, expected):
    sections, _ = parse(filename, payload, Split())
    assert sections[0].text == expected


@pytest.mark.parametrize("strategy", ["fixed", "recursive", "paragraph", "token"])
def test_split_keeps_location_and_progress(strategy):
    source = Section("alpha beta gamma. " * 50 + "last", "Chapter 5", 7)
    output = list(split(source, Split(strategy=strategy, chunk_size=64, overlap=16)))
    assert 1 < len(output) < 40
    assert all(c.location == "Chapter 5" and c.page == 7 for c in output)
    assert output[-1].text.endswith("last")
    if strategy == "fixed":
        assert output[0].text[-16:].strip() == output[1].text[:16].strip()


def test_archive_and_content_mismatch():
    for name, mime, raw in [
        ("raw.csv", "image/gif", b"records"),
        ("image.txt", "text/plain", b"\x00"),
        ("../ok.md", "text/markdown", b"text"),
        ("broken.docx", "", b"PK"),
        ("wrong.pptx", "", save(Document())),
        ("empty.txt", "", b""),
    ]:
        with pytest.raises(InvalidFile):
            validate(name, mime, raw)
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for path in ["word/document.xml", "[Content_Types].xml", "word/vbaProject.bin"]:
            archive.writestr(path, b"secret")
    with pytest.raises(InvalidFile):
        validate("infected.docx", "", data.getvalue())


def test_slide_relationship_order_and_table_text():
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[0])
    first.shapes.title.text = "Originally first"
    second = deck.slides.add_slide(deck.slide_layouts[6])
    second.shapes.add_table(1, 1, 0, 0, 500, 500).table.cell(0, 0).text = "Service owner"
    # Reordering a slide does not rename its underlying XML part.
    order = deck.slides._sldIdLst
    order.insert(0, order[-1])
    chunks, props = parse("review.pptx", save(deck), Split())
    assert props["slides"] == 2
    assert [(p.page, p.text) for p in chunks] == [(1, "Service owner"), (2, "Originally first")]


@pytest.mark.parametrize("unsafe", ["external", "doctype"])
def test_slide_references_are_local_and_xml_is_restricted(unsafe):
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "Safety"
    modified = BytesIO()
    with ZipFile(BytesIO(save(deck))) as original, ZipFile(modified, "w") as archive:
        for path in original.namelist():
            contents = original.read(path)
            if unsafe == "external" and path.endswith("/presentation.xml.rels"):
                contents = contents.replace(
                    b'Target="slides/', b'TargetMode="External" Target="slides/'
                )
            if unsafe == "doctype" and path.endswith("/slide1.xml"):
                contents = b"<!DOCTYPE slide><slide/>"
            archive.writestr(path, contents)
    with pytest.raises(InvalidFile, match="Invalid slide"):
        parse("slides.pptx", modified.getvalue(), Split())
