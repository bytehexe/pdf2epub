"""Make an EPUB cover image from the first page of a PDF."""
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pypdfium2
import pypdfium2.raw as pdfium_c

# Longest side in pixels, as recommended for Kindle covers
MAX_DIMENSION = 2560

# Share of the page a picture has to fill to count as the page itself
MIN_COVERAGE = 0.9


@dataclass
class Cover:
    jpeg: bytes
    # The page is just a picture: show it as the first page of the book
    is_picture: bool
    # The page carries text, e.g. the hidden layer of a scan with OCR
    has_text: bool


def _is_invisible_text(obj) -> bool:
    return pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw) == pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE


def _coverage(obj, page_box) -> float:
    """Share of the page covered by the object."""
    left, bottom, right, top = obj.get_pos()
    page_left, page_bottom, page_right, page_top = page_box
    width = max(0, min(right, page_right) - max(left, page_left))
    height = max(0, min(top, page_top) - max(bottom, page_bottom))
    return width * height / ((page_right - page_left) * (page_top - page_bottom))


def _find_page_picture(page, objects):
    """
    Return the picture that makes up the page, or None.

    That is a picture filling the page with nothing visible drawn on top of it.
    Whatever was drawn before it is hidden underneath.
    """
    page_box = page.get_bbox()
    picture = None
    for obj in objects:
        if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE and obj.level == 0 and _coverage(obj, page_box) >= MIN_COVERAGE:
            picture = obj
        elif obj.type == pdfium_c.FPDF_PAGEOBJ_FORM:
            continue  # only a container, its contents are listed separately
        elif obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT and _is_invisible_text(obj):
            continue
        else:
            picture = None
    return picture


def _native_scale(picture) -> float:
    """Render scale (pixels per point) that keeps the picture's own resolution."""
    metadata = picture.get_metadata()
    left, bottom, right, top = picture.get_pos()
    return max(metadata.width, metadata.height) / max(right - left, top - bottom)


def make_cover(pdf_path: Path) -> Optional[Cover]:
    """Return the cover for a PDF, or None if its first page can't be read."""
    try:
        document = pypdfium2.PdfDocument(pdf_path)
        try:
            page = document[0]
            objects = list(page.get_objects(max_depth=5))
            picture = _find_page_picture(page, objects)

            scale = MAX_DIMENSION / max(page.get_size())
            if picture is not None:
                scale = min(scale, _native_scale(picture))
            image = page.render(scale=scale).to_pil().convert("RGB")

            has_text = any(obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT for obj in objects)
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=90)
        finally:
            document.close()
    except pypdfium2.PdfiumError as e:
        print(f"Warning: Could not create a cover from {pdf_path.name}: {e}")
        return None

    return Cover(buffer.getvalue(), picture is not None, has_text)
