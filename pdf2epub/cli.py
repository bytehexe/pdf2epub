import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

import torch

from . import mark2epub, pdf2md
from .cover import make_cover
from .metadata import make_identifier, read_pdf_metadata
                


def get_epub_path(pdf_path: Path) -> Path:
    """The EPUB of a PDF is written next to it."""
    return pdf_path.parent / f"{pdf_path.stem}.epub"


def confirm_overwrite(path: Path) -> bool:
    """Ask before replacing an existing file. Anything but yes means no."""
    answer = input(f"{path} already exists. Overwrite? [y/N]: ")
    return answer.strip().lower() in ("y", "yes")


def convert_to_epub_file(pdf_path: Path, metadata: dict, max_pages: int, start_page: int) -> Path:
    """
    Convert one PDF into an EPUB next to it. Intermediate files live in a
    temporary directory that is removed afterwards.
    """
    epub_path = get_epub_path(pdf_path)
    # Copied next to the target first, so that the final rename is atomic.
    # The process ID keeps the name from clashing with someone else's file.
    partial_path = epub_path.with_name(f".{epub_path.name}.{os.getpid()}.part")

    with tempfile.TemporaryDirectory(prefix="pdf2epub-") as temp_dir:
        work_dir = Path(temp_dir) / pdf_path.stem
        temp_epub = Path(temp_dir) / epub_path.name

        # The cover comes first, as it decides whether page 1 can be left out
        cover = make_cover(pdf_path)

        print("Converting PDF to Markdown...")
        pdf2md.convert_pdf(str(pdf_path), work_dir, max_pages, start_page, drop_title_page=cover is not None)

        print("Converting Markdown to EPUB...")
        mark2epub.convert_to_epub(work_dir, temp_epub, metadata, cover)

        try:
            shutil.copyfile(temp_epub, partial_path)
            os.replace(partial_path, epub_path)
        finally:
            partial_path.unlink(missing_ok=True)

    return epub_path


def main():
    if torch.cuda.is_available():
        print("CUDA is available. Using GPU for processing.")
    elif torch.backends.mps.is_available():
        print("MPS is available. Using Apple Silicon for processing.")
    else:
        print("CUDA is not available. Using CPU for processing.")
        
    parser = argparse.ArgumentParser(
        description='Convert PDF files to EPUB. Each EPUB is written next to its PDF.'
    )
    parser.add_argument(
        'input_path',
        nargs='?',
        type=str,
        help='Path to input PDF file or directory (default: ./input/*.pdf)'
    )
    parser.add_argument(
        '--max-pages',
        type=int,
        default=None,
        help='Maximum number of pages to process'
    )
    parser.add_argument(
        '--start-page',
        type=int,
        default=None,
        help='Page number to start from'
    )
    args = parser.parse_args()
    
    # Get input path
    input_path = Path(args.input_path) if args.input_path else pdf2md.get_default_input_dir()
    
    # Get queue of PDFs to process
    queue = pdf2md.add_pdfs_to_queue(input_path)
    print(f"Found {len(queue)} PDF files to process")
    
    failed = []

    # Ask all questions first, so the slow conversions run unattended
    jobs = []
    targets = set()
    for pdf_path in queue:
        print(f"\nQuestions for: {pdf_path.name}")
        try:
            epub_path = get_epub_path(pdf_path)
            if epub_path in targets:
                raise ValueError(f"{epub_path.name} is already made from another PDF in this run")
            targets.add(epub_path)
            if epub_path.exists() and not confirm_overwrite(epub_path):
                print(f"Skipped: {pdf_path.name}")
                continue
            metadata = mark2epub.get_metadata_from_user(
                read_pdf_metadata(pdf_path), make_identifier(pdf_path)
            )
            jobs.append((pdf_path, metadata))
        except Exception as e:
            print(f"Error processing {pdf_path.name}: {str(e)}", file=sys.stderr)
            failed.append(pdf_path.name)

    for pdf_path, metadata in jobs:
        print(f"\nProcessing: {pdf_path.name}")
        
        try:
            epub_path = convert_to_epub_file(pdf_path, metadata, args.max_pages, args.start_page)
            print(f"EPUB saved to: {epub_path}")
        except Exception as e:
            print(f"Error processing {pdf_path.name}: {str(e)}", file=sys.stderr)
            failed.append(pdf_path.name)

    if failed:
        print(
            f"\nFailed to process {len(failed)} of {len(queue)} PDF file(s):",
            file=sys.stderr,
        )
        for name in failed:
            print(f"  - {name}", file=sys.stderr)
        sys.exit(1)

if __name__ == '__main__':
    main()