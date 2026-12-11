"""The text of the book must be well-formed, split into chapters and navigable."""
import re
import sys
import zipfile
from pathlib import Path
from xml.dom import minidom

import pytest
from helpers import build_pdf

from pdf2epub import cli, pdf2md


@pytest.fixture
def convert(tmp_path, monkeypatch):
    """Convert a PDF whose extracted markdown is the given text."""

    def run(markdown_text):
        def fake_convert(input_path, output_dir, max_pages=None, start_page=None, **kwargs):
            output_dir.mkdir(parents=True)
            (output_dir / "book.md").write_text(markdown_text, encoding="utf-8")

        monkeypatch.setattr(pdf2md, "convert_pdf", fake_convert)
        monkeypatch.setattr("builtins.input", lambda prompt="": "")
        pdf = build_pdf(tmp_path / "book.pdf", Title="My Book")
        monkeypatch.setattr(sys, "argv", ["pdf2epub", str(pdf)])
        cli.main()
        return Book(tmp_path / "book.epub")

    return run


class Book:
    def __init__(self, path: Path):
        with zipfile.ZipFile(path) as epub:
            self.files = {name: epub.read(name) for name in epub.namelist()}
        # Every XML file has to parse, or readers reject the book
        for name, data in self.files.items():
            if name.endswith((".xhtml", ".opf", ".ncx", ".xml")):
                minidom.parseString(data)
        self.opf = self.files["OPS/package.opf"].decode()
        self.toc = self.files["OPS/TOC.xhtml"].decode()
        self.ncx = self.files["OPS/toc.ncx"].decode()
        self.chapters = {
            name.removeprefix("OPS/"): data.decode()
            for name, data in sorted(self.files.items())
            if re.fullmatch(r"OPS/s\d{5}\.xhtml", name)
        }
        self.text = "".join(self.chapters.values())

    def toc_titles(self):
        return re.findall(r"<a href=\"[^\"]*\">([^<]*)</a>", self.toc)


@pytest.mark.parametrize("markdown_text, expected", [
    ("| a | b |\n|---|---|\n| x<br>y | z |\n", "x<br/>y"),
    ("a&nbsp;b &copy;\n", "a\xa0b \xa9"),
    ("one <br> two <em>never closed\n", "never closed"),
    ("A List<String> and a < b.\n", "List&lt;String&gt; and a &lt; b"),
    ("Control\x0ccharacter\n", "Controlcharacter"),
    ("`a<b` and\n\n```\nif x < y && z:\n```\n", "a&lt;b"),
], ids=["table-break", "entities", "unclosed", "stray-angle", "control-char", "code"])
def test_awkward_content_stays_well_formed(convert, markdown_text, expected):
    assert expected in convert(markdown_text).text


@pytest.mark.parametrize("formula", ["x<y", "a & b", r"\begin{matrix} a_1 & b_2 \\ c & d \end{matrix}"])
def test_formulas_become_mathml_and_are_declared(convert, formula):
    book = convert(f"Let ${formula}$ and\n\n$$ {formula} $$\n")

    assert book.text.count("<math") == 2
    assert "$" not in book.text
    assert "&amp;lt" not in book.text and "<mi>&amp;</mi><mi>l</mi>" not in book.text
    assert re.search(r'<item [^>]*href="s00000.xhtml"[^>]*properties="mathml"', book.opf) \
        or re.search(r'<item [^>]*properties="mathml"[^>]*href="s00000.xhtml"', book.opf)


@pytest.mark.parametrize("markdown_text", [
    "It costs $5 or $10 today.",
    "Prices: $5, $6 and $ 7.",
    r"An escaped \$x\$ sign.",
    "Code `$a$` stays.",
    "```\necho $HOME $PATH\n```",
    "    indented $a$ code",
])
def test_dollar_signs_that_are_not_formulas(convert, markdown_text):
    book = convert(markdown_text + "\n")

    assert "<math" not in book.text
    assert "$" in book.text


CHAPTERS = """Preface text.

# First

See [the detail](#page-3-0) and a note[^1].

## Sub

<span id="page-3-0"></span>Detail.

### Deeper

# Second

[missing](#page-9-9) link.

[^1]: The note.
"""


def test_book_is_split_at_headings(convert):
    book = convert(CHAPTERS)

    assert len(book.chapters) == 4
    for name in book.chapters:
        assert f'href="{name}"' in book.opf
    assert book.opf.count("<itemref") == 5  # title page and four chapters


def test_table_of_contents_follows_the_headings(convert):
    book = convert(CHAPTERS)

    assert book.toc_titles() == ["First", "Sub", "Deeper", "Second"]
    # nested by heading level
    assert re.search(r"First</a>\s*<ol>.*Sub</a>\s*<ol>.*Deeper</a>", book.toc, re.DOTALL)
    assert re.findall(r"<text>([^<]*)</text>", book.ncx)[1:] == ["First", "Sub", "Deeper", "Second"]
    assert '<meta name="dtb:depth" content="3"/>' in book.ncx
    for target in re.findall(r'<a href="([^"]*)"', book.toc):
        name, anchor = target.split("#")
        assert f'id="{anchor}"' in book.chapters[name]


def test_links_follow_their_target_into_another_file(convert):
    book = convert(CHAPTERS)
    ids = {anchor: name for name, text in book.chapters.items() for anchor in re.findall(r' id="([^"]+)"', text)}

    links = [href for text in book.chapters.values() for href in re.findall(r'<a [^>]*href="([^"]+)"', text)]

    assert f"{ids['page-3-0']}#page-3-0" in links
    assert len(links) == 3  # the detail, the footnote and its way back
    for href in links:
        name, anchor = href.split("#")
        assert ids[anchor] == name
    assert "missing" in book.text


def test_book_without_headings_has_one_entry(convert):
    book = convert("Just text.\n")

    assert len(book.chapters) == 1
    assert book.toc_titles() == ["My Book"]


def test_very_long_text_is_split(convert):
    book = convert("\n\n".join(["word " * 200] * 400) + "\n")

    assert len(book.chapters) > 1
    assert max(len(text) for text in book.chapters.values()) < 260_000


def test_every_chapter_has_a_title_and_the_book_language(convert):
    book = convert(CHAPTERS)

    for text in book.chapters.values():
        assert re.search(r"<title>[^<]+</title>", text)
        assert 'xml:lang="en"' in text
