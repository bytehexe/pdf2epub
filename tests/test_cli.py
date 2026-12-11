import re
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

from pdf2epub import cli, pdf2md


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    """Redirect the system temp directory so leftovers are visible."""
    path = tmp_path / "scratch"
    path.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(path))
    return path


@pytest.fixture
def books(tmp_path):
    path = tmp_path / "books"
    path.mkdir()
    return path


@pytest.fixture
def prompts(monkeypatch):
    """Accept every metadata default and record what was asked."""
    asked = []

    def answer(prompt=""):
        asked.append(prompt)
        return "n" if "review" in prompt else ""

    monkeypatch.setattr("builtins.input", answer)
    return asked


@pytest.fixture(autouse=True)
def fake_conversion(monkeypatch):
    """Stand in for marker-pdf, which needs several GB of models."""

    def convert(input_path, output_dir, max_pages=None, start_page=None):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / f"{Path(input_path).stem}.md").write_text("# Hello\n", encoding="utf-8")

    monkeypatch.setattr(pdf2md, "convert_pdf", convert)


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["pdf2epub", *map(str, args)])
    cli.main()


def make_pdf(books, name):
    pdf = books / name
    pdf.write_bytes(b"%PDF-1.4")
    return pdf


def make_pdf_with_info(books, name, **info):
    """Write a minimal but valid one-page PDF with a document information dictionary."""
    entries = " ".join(f"/{key} ({value})" for key, value in info.items())
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] >>",
        f"<< {entries} >>",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 4 0 R >>\n"
    out += f"startxref\n{xref}\n%%EOF\n"
    pdf = books / name
    pdf.write_bytes(out.encode("ascii"))
    return pdf


def package_opf(epub_path):
    with zipfile.ZipFile(epub_path) as epub:
        return epub.read("OPS/package.opf").decode()


def identifier(epub_path):
    return re.search(r"<dc:identifier[^>]*>([^<]+)<", package_opf(epub_path)).group(1)


def test_pdf_metadata_is_the_default(monkeypatch, books, scratch, prompts):
    pdf = make_pdf_with_info(
        books, "book.pdf",
        Title="A Real Title", Author="Ada Writer", CreationDate="D:20190307101500+01'00'",
    )

    run(monkeypatch, pdf)

    opf = package_opf(books / "book.epub")
    assert ">A Real Title</dc:title>" in opf
    assert ">Ada Writer</dc:creator>" in opf
    assert ">2019-03-07</dc:date>" in opf
    assert "Title [A Real Title]: " in prompts


def test_missing_or_unusable_pdf_metadata_keeps_the_usual_defaults(monkeypatch, books, scratch, prompts):
    run(monkeypatch, make_pdf_with_info(books, "book.pdf", CreationDate="yesterday"))

    opf = package_opf(books / "book.epub")
    assert ">Untitled Document</dc:title>" in opf
    assert ">Unknown Author</dc:creator>" in opf
    assert re.search(r"<dc:date>\d{4}-\d{2}-\d{2}</dc:date>", opf)


def test_identifier_is_generated_and_stable_per_pdf(monkeypatch, books, scratch, prompts):
    first = make_pdf_with_info(books, "first.pdf", Title="One")
    second = make_pdf_with_info(books, "second.pdf", Title="Two")

    run(monkeypatch, first)
    original = identifier(books / "first.epub")
    run(monkeypatch, first)
    run(monkeypatch, second)

    assert original.startswith("urn:uuid:")
    assert identifier(books / "first.epub") == original
    assert identifier(books / "second.epub") != original
    assert not [p for p in prompts if "Identifier" in p]


def test_all_questions_come_before_any_conversion(monkeypatch, books, scratch):
    events = []
    convert = pdf2md.convert_pdf

    def record_conversion(*args, **kwargs):
        events.append("convert")
        convert(*args, **kwargs)

    def record_question(prompt=""):
        events.append("ask")
        return ""

    monkeypatch.setattr(pdf2md, "convert_pdf", record_conversion)
    monkeypatch.setattr("builtins.input", record_question)
    make_pdf(books, "one.pdf")
    make_pdf(books, "two.pdf")

    run(monkeypatch, books)

    assert events[-2:] == ["convert", "convert"]
    assert events.count("convert") == 2


def test_leaves_only_the_epub_next_to_the_pdf(monkeypatch, books, scratch, prompts):
    run(monkeypatch, make_pdf(books, "book.pdf"))

    assert sorted(p.name for p in books.iterdir()) == ["book.epub", "book.pdf"]
    assert zipfile.is_zipfile(books / "book.epub")
    assert list(scratch.iterdir()) == []


def test_does_not_offer_a_markdown_review(monkeypatch, books, scratch, prompts):
    run(monkeypatch, make_pdf(books, "book.pdf"))

    assert not [p for p in prompts if "review" in p]


def test_failure_keeps_existing_epub_and_removes_temp_files(monkeypatch, books, scratch):
    pdf = make_pdf(books, "book.pdf")
    (books / "book.epub").write_bytes(b"previous")

    def fail(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", fail)

    with pytest.raises(SystemExit):
        run(monkeypatch, pdf)

    assert (books / "book.epub").read_bytes() == b"previous"
    assert sorted(p.name for p in books.iterdir()) == ["book.epub", "book.pdf"]
    assert list(scratch.iterdir()) == []


def test_dotted_file_name_stays_whole_in_table_of_contents(monkeypatch, books, scratch, prompts):
    run(monkeypatch, make_pdf(books, "report.v2.pdf"))

    with zipfile.ZipFile(books / "report.v2.epub") as epub:
        assert ">report.v2</a>" in epub.read("OPS/TOC.xhtml").decode()
        assert "<text>report.v2</text>" in epub.read("OPS/toc.ncx").decode()
        assert "OPS/s00000-report.v2.xhtml" in epub.namelist()


@pytest.mark.parametrize("extra", [["out"], ["--skip-epub"], ["--skip-md"]])
def test_removed_arguments_are_rejected(monkeypatch, books, scratch, prompts, extra):
    pdf = make_pdf(books, "book.pdf")

    with pytest.raises(SystemExit) as error:
        run(monkeypatch, pdf, *extra)

    assert error.value.code == 2
