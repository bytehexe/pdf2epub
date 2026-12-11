import os
from xml.dom import minidom
import zipfile
import sys
from PIL import Image
import regex as re
from pathlib import Path
from datetime import date, datetime, timezone
import uuid
from typing import Dict, Optional
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

from .cover import Cover
from .xhtml import TocEntry, build_book

def get_user_input(prompt: str, default: str = "") -> str:
    """Get user input with a default value."""
    user_input = input(f"{prompt} [{default}]: ").strip()
    return user_input if user_input else default

def is_language_code(value: str) -> bool:
    """A language tag such as "en", "de-CH" or "zh-Hans"."""
    return re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", value) is not None

def is_publication_date(value: str) -> bool:
    """A date as YYYY, YYYY-MM or YYYY-MM-DD."""
    if not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", value):
        return False
    try:
        date(*(int(part) for part in (value + "-01-01").split("-")[:3]))
    except ValueError:
        return False
    return True

# Answers that would make the book invalid are asked again
FORMAT_CHECKS = {
    "dc:language": (is_language_code, "Please enter a language code such as en, de or de-CH."),
    "dc:date": (is_publication_date, "Please enter a date as YYYY-MM-DD, YYYY-MM or YYYY."),
}

def get_metadata_from_user(defaults: Optional[Dict] = None, identifier: Optional[str] = None) -> Dict:
    """
    Interactively collect metadata from the user.

    Args:
        defaults: Dublin Core fields to offer instead of the generic defaults
        identifier: Unique book identifier; a random one is generated if omitted
    """
    defaults = defaults or {}
    print("\nPlease provide the following metadata for your EPUB (press Enter to use default value):")
    
    fields = {
        "dc:title": ("Title", "Untitled Document"),
        "dc:creator": ("Author(s)", "Unknown Author"),
        "dc:language": ("Language (e.g., en, de, fr)", "en"),
        "dc:rights": ("Rights", "All rights reserved"),
        "dc:publisher": ("Publisher", "PDF2EPUB"),
        "dc:date": ("Publication Date (YYYY-MM-DD)", datetime.now().strftime("%Y-%m-%d")),
    }
    
    updated_metadata = {"dc:identifier": identifier or f"urn:uuid:{uuid.uuid4()}"}
    for key, (prompt, default) in fields.items():
        value = get_user_input(prompt, defaults.get(key, default))
        if key in FORMAT_CHECKS:
            is_valid, hint = FORMAT_CHECKS[key]
            while not is_valid(value):
                print(hint)
                value = get_user_input(prompt, defaults.get(key, default))
        updated_metadata[key] = value
        
    return {
        "metadata": updated_metadata,
        "default_css": ["style.css"],
        "chapters": [],
        "cover_image": None
    }

def build_image_lookup(images_dir: Path) -> dict:
    """Build a {lowercase_name: actual_path} map for O(1) case-insensitive lookups."""
    lookup = {}
    try:
        for entry in images_dir.iterdir():
            lookup[entry.name.lower()] = entry
    except FileNotFoundError:
        pass
    return lookup

def process_markdown_for_images(markdown_text: str, work_dir: Path) -> tuple[str, list[str]]:
    """Process markdown content to find image references."""
    image_pattern = r'!\[(.*?)\]\((.*?)\)'
    images_found = []
    modified_text = markdown_text
    images_dir = work_dir / 'images'
    lookup = build_image_lookup(images_dir)

    for match in re.finditer(image_pattern, markdown_text):
        alt_text, image_path = match.groups()
        img_path = Path(image_path.strip())

        actual = lookup.get(img_path.name.lower())
        if actual is not None:
            images_found.append(actual.name)
            new_ref = f'![{alt_text}](images/{actual.name})'
            modified_text = modified_text.replace(match.group(0), new_ref)
        else:
            print(f"Warning: Image not found: {images_dir / img_path.name}")

    return modified_text, images_found

def copy_and_optimize_image(src_path: Path, dest_path: Path, max_dimension: int = 1800) -> None:
    """Copy image to destination path with optimization for EPUB."""
    try:
        with Image.open(src_path) as img:
            if img.mode == 'RGBA':
                img = img.convert('RGB')
                
            ratio = min(max_dimension / max(img.size[0], img.size[1]), 1.0)
            new_size = tuple(int(dim * ratio) for dim in img.size)
            
            if ratio < 1.0:
                img = img.resize(new_size, Image.Resampling.LANCZOS)
            
            if src_path.suffix.lower() in ['.jpg', '.jpeg']:
                img.save(dest_path, 'JPEG', quality=85, optimize=True)
            elif src_path.suffix.lower() == '.png':
                img.save(dest_path, 'PNG', optimize=True)
            else:
                dest_path = dest_path.with_suffix('.jpg')
                img.save(dest_path, 'JPEG', quality=85, optimize=True)
                
    except Exception as e:
        print(f"Error processing image {src_path}: {e}")
        raise

def update_package_manifest(doc: minidom.Document, image_filenames: list[str], 
                          manifest: minidom.Element) -> None:
    """
    Update package manifest with image items, ensuring proper media types.
    """
    for i, image_filename in enumerate(image_filenames):
        item = doc.createElement('item')
        item.setAttribute('id', f"image-{i:05d}")
        item.setAttribute('href', f"images/{image_filename}")
        
        # Set appropriate media type based on file extension
        ext = Path(image_filename).suffix.lower()
        if ext in ['.jpg', '.jpeg']:
            media_type = 'image/jpeg'
        elif ext == '.png':
            media_type = 'image/png'
        elif ext == '.gif':
            media_type = 'image/gif'
        else:
            print(f"Warning: Unsupported image type {ext} for {image_filename}")
            continue
            
        item.setAttribute('media-type', media_type)
        manifest.appendChild(item)
        
# Images marker extracted from the first page are named "_page_0_..."
FIRST_PAGE_IMAGE_REF = r'!\[[^\]]*\]\(_page_0_[^)]*\)'

def get_all_filenames(the_dir, extensions=[]):
    if not os.path.exists(the_dir):
        return []
    all_files = [x for x in os.listdir(the_dir)]
    all_files = [x for x in all_files if x.split(".")[-1] in extensions]
    return all_files

def get_packageOPF_XML(parts=[], image_filenames=[], css_filenames=[], description_data=None, language="en"):
    doc = minidom.Document()

    package = doc.createElement('package')
    package.setAttribute('xmlns',"http://www.idpf.org/2007/opf")
    package.setAttribute('version',"3.0")
    package.setAttribute('xml:lang', language)
    package.setAttribute("unique-identifier","pub-id")

    ## Now building the metadata

    metadata = doc.createElement('metadata')
    metadata.setAttribute('xmlns:dc', 'http://purl.org/dc/elements/1.1/')

    for k,v in description_data["metadata"].items():
        if len(v):
            x = doc.createElement(k)
            for metadata_type,id_label in [("dc:title","title"),("dc:creator","creator"),("dc:identifier","pub-id")]:
                if k==metadata_type:
                    x.setAttribute('id',id_label)
            x.appendChild(doc.createTextNode(v))
            metadata.appendChild(x)

    # Required by EPUB 3: dcterms:modified timestamp
    modified_meta = doc.createElement('meta')
    modified_meta.setAttribute('property', 'dcterms:modified')
    modified_meta.appendChild(doc.createTextNode(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
    metadata.appendChild(modified_meta)


    ## Now building the manifest

    manifest = doc.createElement('manifest')

    ## TOC.xhtml file for EPUB 3
    x = doc.createElement('item')
    x.setAttribute('id',"toc")
    x.setAttribute('properties',"nav")
    x.setAttribute('href',"TOC.xhtml")
    x.setAttribute('media-type',"application/xhtml+xml")
    manifest.appendChild(x)

    ## Ensure retrocompatibility by also providing a TOC.ncx file
    x = doc.createElement('item')
    x.setAttribute('id',"ncx")
    x.setAttribute('href',"toc.ncx")
    x.setAttribute('media-type',"application/x-dtbncx+xml")
    manifest.appendChild(x)

    x = doc.createElement('item')
    x.setAttribute('id',"titlepage")
    x.setAttribute('href',"titlepage.xhtml")
    x.setAttribute('media-type',"application/xhtml+xml")
    manifest.appendChild(x)

    for i, part in enumerate(parts):
        x = doc.createElement('item')
        x.setAttribute('id',"s{:05d}".format(i))
        x.setAttribute('href', part.name)
        x.setAttribute('media-type',"application/xhtml+xml")
        if part.has_math:
            x.setAttribute('properties', "mathml")
        manifest.appendChild(x)

    for i,image_filename in enumerate(image_filenames):
        x = doc.createElement('item')
        x.setAttribute('id',"image-{:05d}".format(i))
        x.setAttribute('href', "images/{}".format(quote(image_filename)))
        ext = Path(image_filename).suffix.lower()
        if ext == '.gif':
            x.setAttribute('media-type',"image/gif")
        elif ext in ['.jpg', '.jpeg']:
            x.setAttribute('media-type',"image/jpeg")
        elif ext == '.png':
            x.setAttribute('media-type',"image/png")
        if image_filename==description_data["cover_image"]:
            x.setAttribute('properties',"cover-image")

            ## Ensure compatibility by also providing a meta tag in the metadata
            y = doc.createElement('meta')
            y.setAttribute('name',"cover")
            y.setAttribute('content',"image-{:05d}".format(i))
            metadata.appendChild(y)
        manifest.appendChild(x)

    for i,css_filename in enumerate(css_filenames):
        x = doc.createElement('item')
        x.setAttribute('id',"css-{:05d}".format(i))
        x.setAttribute('href',"css/{}".format(css_filename))
        x.setAttribute('media-type',"text/css")
        manifest.appendChild(x)

    ## Now building the spine

    spine = doc.createElement('spine')
    spine.setAttribute('toc', "ncx")

    x = doc.createElement('itemref')
    x.setAttribute('idref',"titlepage")
    x.setAttribute('linear',"yes")
    spine.appendChild(x)
    for i,_ in enumerate(parts):
        x = doc.createElement('itemref')
        x.setAttribute('idref',"s{:05d}".format(i))
        x.setAttribute('linear',"yes")
        spine.appendChild(x)

    guide = doc.createElement('guide')
    x = doc.createElement('reference')
    x.setAttribute('type',"cover")
    x.setAttribute('title',"Cover image")
    x.setAttribute('href',"titlepage.xhtml")
    guide.appendChild(x)


    package.appendChild(metadata)
    package.appendChild(manifest)
    package.appendChild(spine)
    package.appendChild(guide)
    doc.appendChild(package)

    return doc.toprettyxml()


def get_container_XML():
    container_data = """<?xml version="1.0" encoding="UTF-8" ?>\n"""
    container_data += """<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n"""
    container_data += """<rootfiles>\n"""
    container_data += """<rootfile full-path="OPS/package.opf" media-type="application/oebps-package+xml"/>\n"""
    container_data += """</rootfiles>\n</container>"""
    return container_data

def get_coverpage_XML(title, authors):
    """Generate a simple cover page with title and optional author input."""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head>
<title>Cover Page</title>
<style type="text/css">
body {{ 
    margin: 0;
    padding: 0;
    height: 100vh;
    display: flex;
    justify-content: center;
    align-items: center;
    font-family: serif;
}}
.cover {{
    padding: 3em;
    text-align: center;
    border: 1px solid #ccc;
    max-width: 80%;
}}
h1 {{
    font-size: 2em;
    margin-bottom: 1em;
    line-height: 1.2;
    color: #333;
}}
p {{
    font-size: 1.2em;
    font-style: italic;
    color: #666;
    line-height: 1.4;
}}
</style>
</head>
<body>
    <div class="cover">
        <h1>{xml_escape(title)}</h1>
        <p>{xml_escape(authors) if authors else ''}</p>
    </div>
</body>
</html>"""

def get_picture_coverpage_XML(title):
    """Cover page that shows the cover image."""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head>
<title>Cover Page</title>
<style type="text/css">
body {{ margin: 0; padding: 0; text-align: center; }}
img {{ max-width: 100%; max-height: 100%; height: auto; }}
</style>
</head>
<body>
    <div><img src="images/cover.jpg" alt="{xml_escape(title, {'"': '&quot;'})}"/></div>
</body>
</html>"""

def build_toc_tree(entries: list[TocEntry]) -> list:
    """Nest the entries by heading level, as (entry, children) pairs."""
    roots = []
    stack = []  # (level, children) of the open entries
    for entry in entries:
        while stack and stack[-1][0] >= entry.level:
            stack.pop()
        children = []
        (stack[-1][1] if stack else roots).append((entry, children))
        stack.append((entry.level, children))
    return roots

def get_TOC_XML(default_css_filenames, entries, language="en"):
    ## Returns the XML data for the TOC.xhtml file

    def render(nodes):
        items = "".join(
            '<li><a href="{}">{}</a>{}</li>\n'.format(
                xml_escape(entry.href), xml_escape(entry.title), render(children) if children else "")
            for entry, children in nodes
        )
        return "<ol>\n{}</ol>".format(items)

    stylesheets = "".join(
        '<link rel="stylesheet" href="css/{}" type="text/css"/>\n'.format(css) for css in default_css_filenames)

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{xml_escape(language)}">
<head>
<title>Contents</title>
{stylesheets}</head>
<body>
<nav epub:type="toc" role="doc-toc" id="toc">
<h2>Contents</h2>
{render(build_toc_tree(entries))}
</nav>
</body>
</html>"""

def get_TOCNCX_XML(entries, uid="", title=""):
    ## Returns the XML data for the TOC.ncx file
    order = 0

    def render(nodes):
        nonlocal order
        result = ""
        for entry, children in nodes:
            order += 1
            result += (
                f'<navPoint id="navpoint-{order}" playOrder="{order}">\n'
                f"<navLabel><text>{xml_escape(entry.title)}</text></navLabel>\n"
                f'<content src="{xml_escape(entry.href)}"/>\n'
                f"{render(children)}</navPoint>\n"
            )
        return result

    def depth(nodes):
        return max((1 + depth(children) for _, children in nodes), default=0)

    tree = build_toc_tree(entries)

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" xml:lang="en" version="2005-1">
<head>
<meta name="dtb:uid" content="{xml_escape(uid)}"/>
<meta name="dtb:depth" content="{depth(tree)}"/>
<meta name="dtb:totalPageCount" content="0"/>
<meta name="dtb:maxPageNumber" content="0"/>
</head>
<docTitle><text>{xml_escape(title)}</text></docTitle>
<navMap>
{render(tree)}</navMap>
</ncx>"""

def get_chapter_XML(body: str, title: str, css_filenames: list[str], language: str = "en") -> str:
    """Wrap the body of a chapter into an XHTML document."""
    stylesheets = "".join(
        f'<link rel="stylesheet" href="css/{css}" type="text/css" media="all"/>' for css in css_filenames)
    language = xml_escape(language, {'"': "&quot;"})
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{language}" xml:lang="{language}">
<head>
<title>{xml_escape(title)}</title>
{stylesheets}
</head>
<body>
{body}
</body>
</html>"""



def convert_to_epub(markdown_dir: Path, epub_path: Path, metadata: Optional[Dict] = None,
                    cover: Optional[Cover] = None) -> None:
    """
    Convert markdown files and images to EPUB format.
    """
    if not markdown_dir.exists():
        raise FileNotFoundError(f"Markdown directory not found: {markdown_dir}")
        
    if not list(markdown_dir.glob('*.md')):
        raise ValueError(f"No markdown files found in: {markdown_dir}")
    
    main([str(markdown_dir), str(epub_path)], metadata, cover)

def main(args, metadata: Optional[Dict] = None, cover: Optional[Cover] = None):
    if len(args) < 2:
        print("\nUsage:\n    python md2epub.py <markdown_directory> <output_file.epub>")
        exit(1)

    work_dir = args[0]
    output_path = args[1]

    images_dir = os.path.join(work_dir, 'images/')
    css_dir = os.path.join(work_dir, 'css/')

    try:
        json_data = metadata or get_metadata_from_user()

        # One chapter per markdown file
        for md_file in sorted(f for f in os.listdir(work_dir) if f.endswith('.md')):
            json_data["chapters"].append({"markdown": md_file, "css": ""})

        # Get title and author
        title = json_data["metadata"].get("dc:title", "Untitled Document")
        authors = json_data["metadata"].get("dc:creator", None)

        all_css_filenames = json_data["default_css"][:]
        language = json_data["metadata"].get("dc:language") or "en"

        all_image_filenames = get_all_filenames(images_dir, extensions=["gif", "jpg", "jpeg", "png"])

        # If the cover is the whole first page, the pictures marker extracted
        # from that page would repeat it. A page with text is a scan whose
        # pictures belong to the text, so those stay.
        drop_first_page_images = bool(cover and cover.is_picture and not cover.has_text)
        if drop_first_page_images:
            all_image_filenames = [f for f in all_image_filenames if not f.startswith("_page_0_")]

        # First process all chapters and images
        images_dir = Path(work_dir) / 'images'
        epub_images_dir = Path(work_dir) / 'epub_images'
        processed_images = {}  # Store processed image data
        all_referenced_images = set()

        print("\nProcessing chapters and collecting image references...")
        contents = []
        for chapter in json_data["chapters"]:
            content = (Path(work_dir) / chapter["markdown"]).read_text(encoding='utf-8')
            if drop_first_page_images:
                content = re.sub(FIRST_PAGE_IMAGE_REF, '', content)
            content, chapter_images = process_markdown_for_images(content, Path(work_dir))
            contents.append(content)
            all_referenced_images.update(chapter_images)
        parts, toc = build_book("\n\n".join(contents), title)

        # Process and optimize images
        print("\nProcessing and optimizing images...")
        if images_dir.exists() and all_referenced_images:
            epub_images_dir.mkdir(exist_ok=True)
            
            for image in all_referenced_images:
                src_path = images_dir / image
                if src_path.exists():
                    try:
                        dest_path = epub_images_dir / image
                        copy_and_optimize_image(src_path, dest_path)
                        
                        # Store processed image data
                        with open(dest_path, "rb") as f:
                            processed_images[image] = f.read()
                    except Exception as e:
                        print(f"Warning: Failed to process image {image}: {e}")
                else:
                    print(f"Warning: Referenced image not found: {src_path}")
            
            # Cleanup temporary directory
            import shutil
            shutil.rmtree(epub_images_dir, ignore_errors=True)

        if cover:
            processed_images["cover.jpg"] = cover.jpeg
            all_image_filenames.append("cover.jpg")
            json_data["cover_image"] = "cover.jpg"

        # Now create the EPUB file with all prepared content
        print("\nCreating EPUB file...")
        with zipfile.ZipFile(output_path, "w") as epub:
            # Write mimetype (must be first and uncompressed)
            epub.writestr("mimetype", "application/epub+zip")

            # Write container.xml
            epub.writestr("META-INF/container.xml", get_container_XML(), zipfile.ZIP_DEFLATED)

            # Write package.opf
            epub.writestr("OPS/package.opf", 
                get_packageOPF_XML(
                    parts=parts,
                    image_filenames=all_image_filenames,
                    css_filenames=all_css_filenames,
                    description_data=json_data,
                    language=language
                ), 
                zipfile.ZIP_DEFLATED
            )

            # Write cover page
            if cover and cover.is_picture:
                coverpage_data = get_picture_coverpage_XML(title)
            else:
                coverpage_data = get_coverpage_XML(title, authors)
            epub.writestr("OPS/titlepage.xhtml", coverpage_data.encode('utf-8'), zipfile.ZIP_DEFLATED)

            # Write the chapters
            print(f"Writing {len(parts)} chapters...")
            for part in parts:
                epub.writestr(
                    f"OPS/{part.name}",
                    get_chapter_XML(part.body, title, all_css_filenames, language).encode('utf-8'),
                    zipfile.ZIP_DEFLATED
                )

            # Write processed images
            if processed_images:
                print(f"Writing {len(processed_images)} processed images...")
                for image_name, image_data in processed_images.items():
                    epub.writestr(f"OPS/images/{image_name}", image_data, zipfile.ZIP_DEFLATED)

            # Write TOC files
            print("Writing table of contents...")
            epub.writestr("OPS/TOC.xhtml", 
                get_TOC_XML(json_data["default_css"], toc, language),
                zipfile.ZIP_DEFLATED
            )
            
            epub.writestr("OPS/toc.ncx",
                get_TOCNCX_XML(
                    toc,
                    uid=json_data["metadata"].get("dc:identifier", ""),
                    title=json_data["metadata"].get("dc:title", "")
                ),
                zipfile.ZIP_DEFLATED
            )

            # Copy remaining images that weren't referenced in markdown
            remaining_images = set(all_image_filenames) - set(processed_images.keys())
            if remaining_images and os.path.exists(images_dir):
                print(f"Writing {len(remaining_images)} additional images...")
                for image in remaining_images:
                    with open(os.path.join(images_dir, image), "rb") as f:
                        epub.writestr(f"OPS/images/{image}", f.read(), zipfile.ZIP_DEFLATED)

            # Copy CSS files; write a default style.css for any that are missing
            default_css_content = b"""body { font-family: serif; line-height: 1.5; margin: 5%; }
h1, h2, h3, h4, h5, h6 { font-family: sans-serif; }
img { max-width: 100%; height: auto; }
pre, code { font-family: monospace; font-size: 0.9em; }
"""
            print(f"Writing {len(all_css_filenames)} CSS files...")
            for css in all_css_filenames:
                css_path = os.path.join(css_dir, css)
                if os.path.exists(css_path):
                    with open(css_path, "rb") as f:
                        epub.writestr(f"OPS/css/{css}", f.read(), zipfile.ZIP_DEFLATED)
                else:
                    epub.writestr(f"OPS/css/{css}", default_css_content, zipfile.ZIP_DEFLATED)

        print(f"\nEPUB creation complete: {output_path}")
        
    except Exception:
        import traceback
        print(f"Error processing {work_dir}:")
        print(traceback.format_exc())
        raise

if __name__ == "__main__":
    main(sys.argv[1:])
