"""
The other tests replace marker with a fake. This one checks that the real one
can be imported and offers what pdf2md calls, without loading any models.
"""
import marker.converters
from marker.converters.pdf import PdfConverter
from marker.renderers.markdown import MarkdownRenderer
from marker.schema import BlockTypes
from marker.schema.blocks import Text


def test_marker_offers_what_the_conversion_uses(monkeypatch):
    # creating a converter would otherwise download a font
    monkeypatch.setattr(marker.converters, "download_font", lambda: None)
    models = ("layout_model", "recognition_model", "table_rec_model", "detection_model", "ocr_error_model")

    converter = PdfConverter(artifact_dict=dict.fromkeys(models))

    assert converter.renderer is MarkdownRenderer
    assert callable(converter.build_document) and callable(converter.resolve_dependencies)
    assert "removed" in Text.model_fields
    assert all(BlockTypes[name] for name in ("Picture", "Figure", "PageHeader", "PageFooter"))
