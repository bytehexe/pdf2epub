"""Pictures are compressed once, in the format that suits them."""
import io
import random
import sys
import types
import zipfile
from types import SimpleNamespace

import pytest
from helpers import build_pdf
from PIL import Image, ImageDraw

from pdf2epub import cli


def diagram(size=(600, 400)):
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    for x in range(0, size[0], 25):
        draw.line((x, 0, size[0] - x, size[1] - 1), fill="black")
    return image


def photo(size=(300, 200)):
    """Smooth gradients with grain, which lossless formats can't shrink."""
    noise = random.Random(1)
    image = Image.new("RGB", size)
    image.putdata([
        (x % 200 + noise.randrange(56), y % 200 + noise.randrange(56), noise.randrange(256))
        for y in range(size[1]) for x in range(size[0])
    ])
    return image


@pytest.fixture
def convert(tmp_path, monkeypatch):
    """Convert a PDF in which marker finds the given picture."""

    def run(picture):
        class Converter:
            def __init__(self, **kwargs):
                pass

            def __call__(self, path):
                return SimpleNamespace(
                    markdown="# Title\n\n![](_page_1_Figure_0.jpeg)\n",
                    images={"_page_1_Figure_0.jpeg": picture},
                    metadata={},
                )

        # Stand in for marker, which needs several GB of models
        models = types.ModuleType("marker.models")
        models.create_model_dict = dict
        converters = types.ModuleType("marker.converters.pdf")
        converters.PdfConverter = Converter
        monkeypatch.setitem(sys.modules, "marker.models", models)
        monkeypatch.setitem(sys.modules, "marker.converters.pdf", converters)
        monkeypatch.setattr("builtins.input", lambda prompt="": "")
        pdf = build_pdf(tmp_path / "book.pdf")
        monkeypatch.setattr(sys, "argv", ["pdf2epub", str(pdf)])
        cli.main()

        with zipfile.ZipFile(tmp_path / "book.epub") as epub:
            names = [n for n in epub.namelist() if n.startswith("OPS/images/_page")]
            assert len(names) == 1
            name = names[0].removeprefix("OPS/images/")
            assert f'src="images/{name}"' in epub.read("OPS/s00000.xhtml").decode()
            assert f'href="images/{name}"' in epub.read("OPS/package.opf").decode()
            return name, Image.open(io.BytesIO(epub.read(names[0])))

    return run


def test_line_art_stays_lossless(convert):
    original = diagram()

    name, stored = convert(original.copy())

    assert name == "_page_1_Figure_0.png"
    assert stored.convert("RGB").tobytes() == original.tobytes()


def test_photos_are_stored_as_jpeg(convert):
    name, stored = convert(photo())

    assert name == "_page_1_Figure_0.jpeg"
    assert stored.format == "JPEG"
    # quality 90: the first value of the luminance table is 3, at 75 it is 8
    assert stored.quantization[0][0] == 3


def test_large_pictures_are_scaled_down(convert):
    _, stored = convert(photo((3600, 900)))

    assert stored.size == (1800, 450)
