import pytest

from pdf2epub.metadata import read_pdf_metadata

from helpers import build_pdf

TEXTS = {
    "en": [
        "The book is about the history of the city and its people.",
        "This is the story that we want to tell with all of the details.",
        "Many of the houses are old, and they are known for this.",
    ],
    "de": [
        "Der Hund ist nicht in dem Haus, und die Katze ist auf der Wiese.",
        "Das ist eine Geschichte von einem Mann, der sich mit den Tieren versteht.",
        "Wir werden das auch noch sehen, aber nicht heute und nicht hier.",
    ],
    "fr": [
        "Le chien est dans la maison et le chat est sur le toit avec les enfants.",
        "Une histoire qui commence dans une ville que tout le monde connait.",
        "Ce n'est pas la fin, mais les gens du village sont partis pour la nuit.",
    ],
}


def write_text(path, lines):
    content = "".join(f"BT /F1 4 Tf 5 {80 - 6 * i} Td ({line}) Tj ET\n" for i, line in enumerate(lines))
    return build_pdf(path, content.replace("n'est", "n\\'est"))


@pytest.mark.parametrize("language", TEXTS)
def test_language_is_detected_from_the_text(tmp_path, language):
    pdf = write_text(tmp_path / "book.pdf", TEXTS[language])

    assert read_pdf_metadata(pdf)["dc:language"] == language


@pytest.mark.parametrize("lines", [
    [],
    ["The end"],
    ["Lorem ipsum dolor sit amet, consectetur adipiscing elit."] * 3,
    TEXTS["en"] + TEXTS["de"],
], ids=["no text", "too little", "other language", "mixed"])
def test_no_language_is_guessed_when_unsure(tmp_path, lines):
    pdf = write_text(tmp_path / "book.pdf", lines)

    assert "dc:language" not in read_pdf_metadata(pdf)
