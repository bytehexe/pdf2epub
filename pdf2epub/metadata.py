"""Derive EPUB metadata from a PDF file."""
import hashlib
import re
import uuid
from datetime import date
from pathlib import Path

import pypdfium2

from .language import detect_language

# Enough text to tell the language, without reading all of a long book
LANGUAGE_SAMPLE_PAGES = 20


def _parse_pdf_date(value: str) -> str:
    """Turn a PDF date (D:YYYYMMDD...) into YYYY-MM-DD, or "" if it isn't one."""
    match = re.match(r"(?:D:)?(\d{4})(\d{2})(\d{2})", value)
    if not match:
        return ""
    try:
        return date(*map(int, match.groups())).isoformat()
    except ValueError:
        return ""


def _sample_text(document: pypdfium2.PdfDocument) -> str:
    """Text of pages spread over the whole document."""
    step = max(1, len(document) // LANGUAGE_SAMPLE_PAGES)
    pages = range(0, len(document), step)[:LANGUAGE_SAMPLE_PAGES]
    return "\n".join(document[number].get_textpage().get_text_bounded() for number in pages)


def read_pdf_metadata(pdf_path: Path) -> dict[str, str]:
    """
    Return the Dublin Core fields the PDF provides. Missing fields are left out.
    The creation date of the PDF stands in for the publication date, and the
    language is guessed from the text.
    """
    try:
        document = pypdfium2.PdfDocument(pdf_path)
        try:
            info = document.get_metadata_dict()
            language = detect_language(_sample_text(document))
        finally:
            document.close()
    except pypdfium2.PdfiumError as e:
        print(f"Warning: Could not read metadata from {pdf_path.name}: {e}")
        return {}

    fields = {
        "dc:title": info.get("Title", "").strip(),
        "dc:creator": info.get("Author", "").strip(),
        "dc:date": _parse_pdf_date(info.get("CreationDate", "")),
        "dc:language": language,
    }
    return {key: value for key, value in fields.items() if value}


def make_identifier(pdf_path: Path) -> str:
    """
    Unique book identifier derived from the PDF's content, so that converting
    the same file again yields the same book for reading apps.
    """
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    return f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'sha256:' + digest)}"
