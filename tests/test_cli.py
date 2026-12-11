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
