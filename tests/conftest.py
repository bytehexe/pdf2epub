import sys
import types
from types import SimpleNamespace

import pytest


class FakePage:
    """A page as marker analyses it: blocks of (type name, text)."""

    def __init__(self, page_id, blocks):
        from marker.schema import BlockTypes

        self.page_id = page_id
        self.blocks = [
            SimpleNamespace(block_type=BlockTypes[kind], removed=False, raw_text=lambda document, t=text: t)
            for kind, text in blocks
        ]
        self.structure = list(range(len(self.blocks)))

    def get_block(self, index):
        return self.blocks[index]


@pytest.fixture
def fake_marker(monkeypatch):
    """
    Stand in for marker, which needs several GB of models. Set the pages it
    finds and the pictures it extracts; the markdown lists the rendered pages.
    """
    marker = SimpleNamespace(pages=[], images={}, markdown=None)

    def render(document):
        markdown = marker.markdown or "\n\n".join(f"Text of page {p.page_id}." for p in document.pages)
        return SimpleNamespace(markdown=markdown, images=dict(marker.images), metadata={})

    class Converter:
        renderer = None

        def __init__(self, **kwargs):
            pass

        def build_document(self, path):
            return SimpleNamespace(pages=list(marker.pages))

        def resolve_dependencies(self, cls):
            return render

    models = types.ModuleType("marker.models")
    models.create_model_dict = dict
    converters = types.ModuleType("marker.converters.pdf")
    converters.PdfConverter = Converter
    monkeypatch.setitem(sys.modules, "marker.models", models)
    monkeypatch.setitem(sys.modules, "marker.converters.pdf", converters)
    return marker
