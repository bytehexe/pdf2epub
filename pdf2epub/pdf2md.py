from pathlib import Path
import sys
import json
from PIL import Image
import io

def get_default_input_dir() -> Path:
    """
    Get default input directory (./input) relative to current working directory.
    Creates it if it doesn't exist.
    """
    input_dir = Path.cwd() / 'input'
    input_dir.mkdir(exist_ok=True)
    return input_dir


# Longest side of a picture in the book, in pixels
MAX_DIMENSION = 1800

# PNG is exact, so it may be this much larger than the JPEG and still be chosen
PNG_PREFERENCE = 1.5


def encode_image(image: Image.Image) -> tuple[bytes, str]:
    """
    Compress an image once, in the format that suits it: lossless PNG for
    diagrams and screenshots, JPEG where that is much smaller, as for photos.

    Returns the encoded data and the file extension.
    """
    if image.mode not in ("RGB", "L"):
        # Flatten transparency onto white, like the page it came from
        image = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image).convert("RGB")
    ratio = MAX_DIMENSION / max(image.size)
    if ratio < 1:
        size = tuple(max(1, round(side * ratio)) for side in image.size)
        image = image.resize(size, Image.Resampling.LANCZOS)

    png, jpeg = io.BytesIO(), io.BytesIO()
    image.save(png, "PNG", optimize=True)
    image.save(jpeg, "JPEG", quality=90, optimize=True)
    if png.tell() <= jpeg.tell() * PNG_PREFERENCE:
        return png.getvalue(), ".png"
    return jpeg.getvalue(), ".jpeg"


def save_images(images: dict, image_dir: Path) -> dict[str, str]:
    """
    Save the images marker-pdf extracted.

    Args:
        images: Dictionary of images from marker-pdf conversion where keys are filenames
        image_dir: Directory to save images to

    Returns:
        The names of the files whose format, and so extension, changed.
    """
    renamed = {}
    if not images:
        print("No images found in document")
        return renamed

    image_dir.mkdir(exist_ok=True)
    saved_count = 0

    for filename, image in images.items():
        try:
            data, extension = encode_image(image)
            path = (image_dir / filename).with_suffix(extension)
            path.write_bytes(data)
            saved_count += 1
            if path.name != filename:
                renamed[filename] = path.name
        except Exception as e:
            print(f"Error saving image {filename}: {str(e)}")

    if saved_count > 0:
        print(f"Successfully saved {saved_count} images to: {image_dir}")
    else:
        print("No valid images were found to save")
    return renamed

# A first page with at most this many characters is a cover or title page
TITLE_PAGE_MAX_CHARS = 600


def is_title_page(document) -> bool:
    """
    Whether the first page of marker's document only repeats the cover. Text
    inside pictures and running heads doesn't count, as it isn't part of the
    book's text.
    """
    from marker.schema import BlockTypes

    ignored = (BlockTypes.Picture, BlockTypes.Figure, BlockTypes.PageHeader, BlockTypes.PageFooter)
    page = document.pages[0]
    blocks = [page.get_block(block_id) for block_id in page.structure or []]
    text = " ".join(
        block.raw_text(document)
        for block in blocks
        if not block.removed and block.block_type not in ignored
    )
    return len(" ".join(text.split())) <= TITLE_PAGE_MAX_CHARS


def convert_pdf(
    input_path: str,
    output_dir: Path,
    max_pages: int = None,
    start_page: int = None,
    drop_title_page: bool = False,
) -> None:
    """
    Convert a single PDF file to markdown format with enhanced image handling.
    """
    try:
        from marker.models import create_model_dict
        from marker.converters.pdf import PdfConverter

        models = create_model_dict()

        # Build page_range config. marker-pdf 1.x requires an explicit list of
        # page indices; there is no "start to end" shorthand. If start_page is
        # given without max_pages we cannot construct the range without knowing
        # the document's page count, so we warn and process all pages instead.
        config = {}
        if max_pages is not None:
            s = start_page or 0
            config["page_range"] = list(range(s, s + max_pages))
        elif start_page is not None:
            print(
                "Warning: --start-page requires --max-pages in marker-pdf 1.x "
                "(no open-ended page range is supported). Processing all pages."
            )

        converter = PdfConverter(config=config, artifact_dict=models)
        document = converter.build_document(input_path)

        # Only page 1 of the PDF can be the title page, and never the only page
        pages = document.pages
        if drop_title_page and len(pages) > 1 and pages[0].page_id == 0 and is_title_page(document):
            print("Leaving out the title page, as the cover shows it")
            document.pages = pages[1:]

        rendered = converter.resolve_dependencies(converter.renderer)(document)

        full_text = rendered.markdown
        images = rendered.images
        metadata = rendered.metadata

        # All output will go to the output directory
        output_dir.mkdir(parents=True, exist_ok=True)

        # Save the images first, as that decides their file names
        if images:
            renamed = save_images(images, output_dir / "images")
            for old, new in renamed.items():
                full_text = full_text.replace(f"]({old})", f"]({new})")

        # Save markdown content
        md_output = output_dir / f"{Path(input_path).stem}.md"
        md_output.write_text(full_text, encoding='utf-8')
        print(f"Markdown saved to: {md_output}")

        # Save metadata as JSON
        meta_output = output_dir / f"{Path(input_path).stem}_metadata.json"
        with open(meta_output, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, indent=2)
        print(f"Metadata saved to: {meta_output}")

    except Exception as e:
        print(f"Error converting {input_path}: {str(e)}", file=sys.stderr)
        raise

    
PDF_SUFFIXES = (".pdf", ".PDF")

def add_pdfs_to_queue(input_path: Path) -> list[Path]:
    """
    Add PDF files to the processing queue.
    If input_path is a directory, add all PDFs in it.
    If input_path is a file, add just that file.
    """
    queue = []
    
    if input_path.is_dir():
        pdfs = sorted(p for p in input_path.iterdir() if p.suffix in PDF_SUFFIXES and p.is_file())
        if not pdfs:
            print(f"No PDF files found in directory: {input_path}", file=sys.stderr)
            sys.exit(1)
        queue.extend(pdfs)
    else:
        if not input_path.is_file():
            print(f"Error: Input file does not exist: {input_path}", file=sys.stderr)
            sys.exit(1)
        if input_path.suffix not in PDF_SUFFIXES:
            print(f"Error: Input file must end in .pdf or .PDF: {input_path}", file=sys.stderr)
            sys.exit(1)
        queue.append(input_path)
        
    return queue
