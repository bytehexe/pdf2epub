import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest
from helpers import (
    FULL_PAGE_PICTURE,
    IMAGE_SIZE,
    INVISIBLE_TEXT,
    SMALL_PICTURE,
    TEXT,
    build_pdf,
)
from PIL import Image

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
        # marker names extracted images after their page
        (output_dir / "images").mkdir()
        for page in (0, 1):
            Image.new("RGB", (4, 4)).save(output_dir / "images" / f"_page_{page}_Picture_0.jpeg")
        (output_dir / f"{Path(input_path).stem}.md").write_text(
            "# Hello\n\n![](_page_0_Picture_0.jpeg)\n\n![](_page_1_Picture_0.jpeg)\n",
            encoding="utf-8",
        )

    monkeypatch.setattr(pdf2md, "convert_pdf", convert)


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["pdf2epub", *map(str, args)])
    cli.main()


def make_pdf(books, name):
    pdf = books / name
    pdf.write_bytes(b"%PDF-1.4")
    return pdf


def make_pdf_with_info(books, name, **info):
    return build_pdf(books / name, **info)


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
    (books / "first.epub").unlink()  # otherwise it asks before overwriting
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


def test_dotted_file_name_stays_whole(monkeypatch, books, scratch, prompts):
    run(monkeypatch, make_pdf(books, "report.v2.pdf"))

    assert (books / "report.v2.epub").is_file()


@pytest.mark.parametrize("extra", [["out"], ["--skip-epub"], ["--skip-md"]])
def test_removed_arguments_are_rejected(monkeypatch, books, scratch, prompts, extra):
    pdf = make_pdf(books, "book.pdf")

    with pytest.raises(SystemExit) as error:
        run(monkeypatch, pdf, *extra)

    assert error.value.code == 2


def read_epub(path, name):
    with zipfile.ZipFile(path) as epub:
        return epub.read(name)


def convert_page(monkeypatch, books, content):
    run(monkeypatch, build_pdf(books / "book.pdf", content, Title="My Book"))
    return books / "book.epub"


def cover_of(epub):
    return Image.open(io.BytesIO(read_epub(epub, "OPS/images/cover.jpg")))


def title_page(epub):
    return read_epub(epub, "OPS/titlepage.xhtml").decode()


def chapter(epub):
    return read_epub(epub, "OPS/s00000.xhtml").decode()


def assert_declared_as_cover(epub):
    opf = package_opf(epub)
    item = re.search(r'<item [^>]*href="images/cover.jpg"[^>]*>', opf).group(0)
    assert 'properties="cover-image"' in item
    assert 'media-type="image/jpeg"' in item
    item_id = re.search(r'id="([^"]+)"', item).group(1)
    assert re.search(rf'<meta name="cover" content="{item_id}"/>', opf)


@pytest.mark.parametrize("content", [
    FULL_PAGE_PICTURE,
    f"{TEXT} {FULL_PAGE_PICTURE}",
    f"{FULL_PAGE_PICTURE} {INVISIBLE_TEXT}",
], ids=["picture", "text-hidden-below", "ocr-layer"])
def test_picture_page_is_first_page_and_reader_cover(monkeypatch, books, scratch, prompts, content):
    epub = convert_page(monkeypatch, books, content)

    assert_declared_as_cover(epub)
    assert 'src="images/cover.jpg"' in title_page(epub)
    cover = cover_of(epub)
    assert cover.size == IMAGE_SIZE
    red, green, blue = cover.getpixel((10, 15))
    assert red > 240 and green < 15 and blue < 15


@pytest.mark.parametrize("content", [
    TEXT,
    SMALL_PICTURE,
    f"{FULL_PAGE_PICTURE} {TEXT}",
], ids=["text", "small-picture", "text-on-picture"])
def test_other_pages_only_become_the_reader_cover(monkeypatch, books, scratch, prompts, content):
    epub = convert_page(monkeypatch, books, content)

    assert_declared_as_cover(epub)
    assert "<h1>My Book</h1>" in title_page(epub)
    assert "<img" not in title_page(epub)
    assert max(cover_of(epub).size) == 2560
    assert "_page_0_" in chapter(epub)


def test_picture_cover_is_not_repeated_in_the_text(monkeypatch, books, scratch, prompts):
    epub = convert_page(monkeypatch, books, FULL_PAGE_PICTURE)

    assert "_page_0_" not in chapter(epub)
    assert "_page_1_" in chapter(epub)
    assert "_page_0_" not in package_opf(epub)


def test_scanned_page_with_ocr_layer_keeps_its_figures(monkeypatch, books, scratch, prompts):
    epub = convert_page(monkeypatch, books, f"{FULL_PAGE_PICTURE} {INVISIBLE_TEXT}")

    assert "_page_0_" in chapter(epub)


@pytest.mark.parametrize("question, element, wrong, right", [
    ("Language", "dc:language", ["German", "d", "de_DE"], "de-CH"),
    ("Publication Date", "dc:date", ["yesterday", "07.03.2019", "2019-02-30", "2019-13"], "2019-03"),
    ("Publication Date", "dc:date", ["19"], "2019"),
])
def test_wrongly_formatted_answers_are_asked_again(monkeypatch, books, scratch, question, element, wrong, right):
    answers = iter([*wrong, right])
    asked = []

    def answer(prompt=""):
        if not prompt.startswith(question):
            return ""
        asked.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)

    run(monkeypatch, make_pdf(books, "book.pdf"))

    assert len(asked) == len(wrong) + 1
    assert f"<{element}>{right}</{element}>" in package_opf(books / "book.epub")
