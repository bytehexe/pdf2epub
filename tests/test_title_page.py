"""The cover is the first page; a title page in the text would repeat it."""
import sys
import zipfile

import pytest
from conftest import FakePage
from helpers import TEXT, build_pdf

from pdf2epub import cli

TITLE = [("SectionHeader", "A Book"), ("Text", "By somebody")]
ABSTRACT = [("SectionHeader", "A Paper"), ("Text", "word " * 150)]
BODY = [("Text", "word " * 150)]


@pytest.fixture
def convert(tmp_path, monkeypatch, fake_marker):
    def run(*pages, pdf=None):
        fake_marker.pages = [FakePage(number, blocks) for number, blocks in pages]
        monkeypatch.setattr("builtins.input", lambda prompt="": "")
        pdf = pdf or build_pdf(tmp_path / "book.pdf", TEXT)
        monkeypatch.setattr(sys, "argv", ["pdf2epub", str(pdf)])
        cli.main()
        with zipfile.ZipFile(tmp_path / "book.epub") as epub:
            return epub.read("OPS/titlepage.xhtml").decode(), epub.read("OPS/s00000.xhtml").decode()

    return run


def test_title_page_is_left_out(convert):
    title_page, text = convert((0, TITLE), (1, BODY))

    assert 'src="images/cover.jpg"' in title_page
    assert "<h1>" not in title_page
    assert "page 0" not in text and "page 1" in text


def test_text_inside_pictures_and_running_heads_does_not_count(convert):
    cover = [("Picture", "x " * 500), ("PageHeader", "y " * 500), ("PageFooter", "z " * 500)]

    _, text = convert((0, cover), (1, BODY))

    assert "page 0" not in text


def test_first_page_with_real_text_stays(convert):
    title_page, text = convert((0, ABSTRACT), (1, BODY))

    assert 'src="images/cover.jpg"' in title_page
    assert "page 0" in text and "page 1" in text


def test_only_page_stays(convert):
    _, text = convert((0, TITLE))

    assert "page 0" in text


def test_later_start_page_stays(convert):
    _, text = convert((3, TITLE), (4, BODY))

    assert "page 3" in text


def test_without_a_cover_the_title_page_is_generated_and_nothing_is_dropped(convert, tmp_path):
    broken = tmp_path / "book.pdf"
    broken.write_bytes(b"%PDF-1.4")

    title_page, text = convert((0, TITLE), (1, BODY), pdf=broken)

    assert "<h1>Untitled Document</h1>" in title_page
    assert "page 0" in text
