"""Build minimal but valid one-page PDFs."""

PAGE_WIDTH, PAGE_HEIGHT = 200, 300

# A 20x30 pixel red image
IMAGE_SIZE = (20, 30)

FULL_PAGE_PICTURE = f"q {PAGE_WIDTH} 0 0 {PAGE_HEIGHT} 0 0 cm /Im Do Q"
SMALL_PICTURE = "q 40 0 0 60 10 10 cm /Im Do Q"
TEXT = "BT /F1 24 Tf 20 150 Td (Hello) Tj ET"
INVISIBLE_TEXT = "BT /F1 24 Tf 3 Tr 20 150 Td (Hello) Tj ET"


def build_pdf(path, content="", **info):
    width, height = IMAGE_SIZE
    pixels = "ff0000" * (width * height) + ">"
    entries = " ".join(f"/{key} ({value})" for key, value in info.items())
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] /Contents 5 0 R "
        "/Resources << /XObject << /Im 6 0 R >> /Font << /F1 7 0 R >> >> >>",
        f"<< {entries} >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} /ColorSpace /DeviceRGB "
        f"/BitsPerComponent 8 /Filter /ASCIIHexDecode /Length {len(pixels)} >>\nstream\n{pixels}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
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
    path.write_bytes(out.encode("ascii"))
    return path
