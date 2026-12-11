"""Only PDFs are converted, and no file is overwritten without asking."""
import sys
from pathlib import Path

import pytest
from helpers import build_pdf

from pdf2epub import cli, pdf2md


@pytest.fixture
def converted(monkeypatch):
    """Record which PDFs reach the conversion."""
    names = []

    def fake_convert(input_path, output_dir, max_pages=None, start_page=None, **kwargs):
        names.append(Path(input_path).name)
        output_dir.mkdir(parents=True)
        (output_dir / "book.md").write_text("Text.\n", encoding="utf-8")

    monkeypatch.setattr(pdf2md, "convert_pdf", fake_convert)
    return names


@pytest.fixture
def ask(monkeypatch):
    """Answer the overwrite question with ask.answer and accept all defaults."""

    def answer(prompt=""):
        answer.prompts.append(prompt)
        return answer.answer if "Overwrite" in prompt else ""

    answer.prompts = []
    answer.answer = ""
    monkeypatch.setattr("builtins.input", answer)
    return answer


def run(monkeypatch, path):
    monkeypatch.setattr(sys, "argv", ["pdf2epub", str(path)])
    cli.main()


@pytest.mark.parametrize("name", ["book.pdf", "book.PDF"])
def test_pdf_files_are_accepted(monkeypatch, tmp_path, converted, ask, name):
    run(monkeypatch, build_pdf(tmp_path / name))

    assert converted == [name]


@pytest.mark.parametrize("name", ["book.txt", "book.Pdf", "book", "book.pdf.bak"])
def test_other_files_are_refused(monkeypatch, tmp_path, converted, ask, name):
    with pytest.raises(SystemExit) as error:
        run(monkeypatch, build_pdf(tmp_path / name))

    assert error.value.code == 1
    assert converted == [] and ask.prompts == []


def test_directory_includes_upper_case_extension_only(monkeypatch, tmp_path, converted, ask):
    for name in ("a.pdf", "b.PDF", "c.Pdf", "d.txt"):
        build_pdf(tmp_path / name)

    run(monkeypatch, tmp_path)

    assert converted == ["a.pdf", "b.PDF"]


@pytest.mark.parametrize("answer", ["", "n", "N", "no", "whatever"])
def test_existing_epub_is_kept_unless_confirmed(monkeypatch, tmp_path, converted, ask, answer):
    (tmp_path / "book.epub").write_bytes(b"previous")
    ask.answer = answer

    run(monkeypatch, build_pdf(tmp_path / "book.pdf"))  # declining is not an error

    assert (tmp_path / "book.epub").read_bytes() == b"previous"
    assert converted == []
    assert len(ask.prompts) == 1 and ask.prompts[0].endswith("[y/N]: ")


@pytest.mark.parametrize("answer", ["y", "Y", "yes"])
def test_confirmed_overwrite_is_the_first_question(monkeypatch, tmp_path, converted, ask, answer):
    (tmp_path / "book.epub").write_bytes(b"previous")
    ask.answer = answer

    run(monkeypatch, build_pdf(tmp_path / "book.pdf"))

    assert (tmp_path / "book.epub").read_bytes() != b"previous"
    assert "Overwrite" in ask.prompts[0]
    assert len(ask.prompts) > 1


def test_nothing_is_asked_about_overwriting_a_new_file(monkeypatch, tmp_path, converted, ask):
    run(monkeypatch, build_pdf(tmp_path / "book.pdf"))

    assert not [p for p in ask.prompts if "Overwrite" in p]


def test_two_pdfs_never_write_the_same_epub(monkeypatch, tmp_path, converted, ask):
    build_pdf(tmp_path / "book.PDF")
    build_pdf(tmp_path / "book.pdf")

    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path)

    assert len(converted) == 1


def test_unrelated_part_file_is_left_alone(monkeypatch, tmp_path, converted, ask):
    (tmp_path / "book.epub.part").write_bytes(b"someone else's")

    run(monkeypatch, build_pdf(tmp_path / "book.pdf"))

    assert (tmp_path / "book.epub.part").read_bytes() == b"someone else's"
