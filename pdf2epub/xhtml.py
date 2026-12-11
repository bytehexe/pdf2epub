"""
Turn markdown into well-formed XHTML, split into chapter files.

E-book readers reject or garble XHTML that is not well-formed, so the HTML
that markdown produces (which passes raw HTML through) is parsed leniently and
written out again.
"""
import re
from dataclasses import dataclass
from urllib.parse import quote

import latex2mathml.converter
import markdown
from bs4 import BeautifulSoup, Comment, Declaration, Doctype, NavigableString, ProcessingInstruction, Tag

# Headings up to this level start a new file / appear in the table of contents
SPLIT_LEVEL = 2
TOC_LEVEL = 3

# Readers get slow with huge files, so longer chapters are cut between blocks
MAX_PART_LENGTH = 200_000

# "<" that doesn't start one of these is text, e.g. in "a<b" or "List<String>"
HTML_TAGS = (
    "a|abbr|b|big|blockquote|br|caption|cite|code|col|colgroup|dd|del|dfn|div|dl|dt|em|figcaption|figure|"
    "h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|pre|q|s|samp|small|span|strong|sub|sup|table|tbody|td|tfoot|th|"
    "thead|tr|u|ul|var|wbr"
)

TOKENS = re.compile(
    rf"""
    (?P<fence>^[ \t]*(?P<mark>```|~~~)[^\n]*\n.*?^[ \t]*(?P=mark)[ \t]*$)
    | (?P<code>(?P<ticks>`+)(?:(?!\n[ \t]*\n).)+?(?P=ticks))
    | (?P<dollar>\\\$)
    | (?P<display>\$\$(?P<display_tex>(?:(?!\n[ \t]*\n).)+?)\$\$)
    | (?P<inline>\$(?=[^\s$])(?P<inline_tex>(?:\\.|[^$\\\n]|\n(?![ \t]*\n))+?)(?<=\S)\$(?!\d))
    | (?P<angle><(?!/?(?:{HTML_TAGS})(?=[\s/>])|!--|https?:|mailto:))
    """,
    re.MULTILINE | re.DOTALL | re.VERBOSE | re.IGNORECASE,
)

PLACEHOLDER = re.compile("(\\d+)")

# Characters XML does not allow, which OCR sometimes produces
INVALID_CHARS = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")

VALID_NAME = re.compile(r"[A-Za-z_][\w.\-]*\Z")
VALID_ID = re.compile(r"[^\s\"'<>#%]+\Z")


@dataclass
class Part:
    name: str
    body: str
    has_math: bool


@dataclass
class TocEntry:
    level: int
    title: str
    href: str


def _protect(text: str) -> tuple[str, list]:
    """
    Replace formulas and literal "<" and "$" by placeholders, so that markdown
    can't mangle them. Returns the new text and (original, replacement) pairs,
    where the replacement is ("text", str), ("inline", tex) or ("display", tex).
    """
    saved = []

    def store(original, kind, value):
        saved.append((original, kind, value))
        return f"{len(saved) - 1}"

    def replace(match):
        original = match.group(0)
        if match.group("dollar"):
            return store("$", "text", "$")
        if match.group("angle"):
            return store("<", "text", "<")
        for kind in ("display", "inline"):
            if match.group(kind):
                return store(original, kind, match.group(f"{kind}_tex").strip())
        return original  # code stays untouched

    return TOKENS.sub(replace, text), saved


def _math_element(tex: str, display: bool):
    try:
        mathml = latex2mathml.converter.convert(tex, display="block" if display else "inline")
    except Exception:
        return None
    return BeautifulSoup(mathml, "html.parser").find("math")


def _restore(soup: BeautifulSoup, saved: list) -> None:
    """Put the protected pieces back: formulas as MathML, but verbatim in code."""
    def verbatim(text):
        return PLACEHOLDER.sub(lambda m: saved[int(m.group(1))][0], text)

    for tag in soup.find_all(True):
        for name, value in tag.attrs.items():
            if isinstance(value, str):
                tag[name] = verbatim(value)

    for node in [n for n in soup.find_all(string=True) if PLACEHOLDER.search(n)]:
        if node.find_parent(["code", "pre"]):
            node.replace_with(verbatim(node))
            continue

        paragraph = node.parent
        alone = PLACEHOLDER.fullmatch(node.strip())
        if alone and paragraph.name == "p" and len(paragraph.contents) == 1:
            _, kind, value = saved[int(alone.group(1))]
            math = _math_element(value, True) if kind == "display" else None
            if math:
                wrapper = soup.new_tag("div", attrs={"class": "math-display"})
                wrapper.append(math)
                paragraph.replace_with(wrapper)
                continue

        pieces = []
        # split() alternates between surrounding text and placeholder numbers
        for index, piece in enumerate(PLACEHOLDER.split(node)):
            if index % 2 == 0:
                if piece:
                    pieces.append(NavigableString(piece))
                continue
            original, kind, value = saved[int(piece)]
            if kind == "text":
                pieces.append(NavigableString(value))
                continue
            math = _math_element(value, kind == "display")
            if math:
                wrapper = soup.new_tag("span", attrs={"class": f"math-{kind}"})
                wrapper.append(math)
                pieces.append(wrapper)
            else:
                pieces.append(NavigableString(original))
        node.replace_with(*pieces)


def _clean(soup: BeautifulSoup) -> None:
    """Remove what XHTML or the EPUB can't hold."""
    for node in soup.find_all(string=lambda s: isinstance(s, (Comment, Declaration, Doctype, ProcessingInstruction))):
        node.extract()
    for tag in soup.find_all(["script", "style", "iframe"]):
        tag.decompose()

    seen = set()
    for tag in soup.find_all(True):
        for name in list(tag.attrs):
            if not VALID_NAME.match(name):
                del tag[name]
        anchor = tag.get("id")
        if anchor is not None:
            if anchor in seen or not VALID_ID.match(anchor):
                del tag["id"]
            else:
                seen.add(anchor)

    for image in soup.find_all("img"):
        if not image.get("src", "").startswith("images/"):
            image.replace_with(image.get("alt", ""))
            continue
        image["src"] = quote(image["src"])
        image["alt"] = image.get("alt", "")


def _heading_level(node) -> int:
    if isinstance(node, Tag) and re.fullmatch("h[1-6]", node.name):
        return int(node.name[1])
    return 0


def _split(soup: BeautifulSoup) -> list[list]:
    """Group the top-level nodes into parts."""
    parts, current, length = [], [], 0
    for node in list(soup.contents):
        text = str(node)
        starts_chapter = 0 < _heading_level(node) <= SPLIT_LEVEL
        too_long = isinstance(node, Tag) and length + len(text) > MAX_PART_LENGTH
        if (starts_chapter or too_long) and any(str(n).strip() for n in current):
            parts.append(current)
            current, length = [], 0
        current.append(node)
        length += len(text)
    parts.append(current)
    return parts


def build_book(markdown_text: str, title: str) -> tuple[list[Part], list[TocEntry]]:
    """
    Convert the markdown of a whole book into XHTML bodies and a table of contents.

    Args:
        markdown_text: The markdown, with image references below images/
        title: Used for the table of contents if there are no headings
    """
    text, saved = _protect(INVALID_CHARS.sub("", markdown_text))
    html = markdown.markdown(
        text,
        extensions=["codehilite", "tables", "fenced_code", "footnotes"],
        extension_configs={"codehilite": {"guess_lang": False}},
    )
    soup = BeautifulSoup(html, "html.parser")
    _restore(soup, saved)
    _clean(soup)

    groups = _split(soup)
    names = [f"s{index:05d}.xhtml" for index in range(len(groups))]
    elements = [[node for node in group if isinstance(node, Tag)] for group in groups]
    tags = [[tag for node in group for tag in (node, *node.find_all(True))] for group in elements]

    # Table of contents, adding anchors to headings that have none
    toc = []
    used = {tag["id"] for group in tags for tag in group if tag.get("id")}
    for name, group in zip(names, tags):
        for tag in group:
            if not 0 < _heading_level(tag) <= TOC_LEVEL:
                continue
            heading = " ".join(tag.get_text().split())
            if not heading:
                continue
            if not tag.get("id"):
                number = len(toc)
                while f"toc-{number}" in used:
                    number += 1
                tag["id"] = f"toc-{number}"
                used.add(tag["id"])
            toc.append(TocEntry(_heading_level(tag), heading, f"{name}#{quote(tag['id'])}"))
    if not toc:
        toc.append(TocEntry(1, title, names[0]))

    # Links within the book have to name the file their target ended up in
    targets = {tag["id"]: name for name, group in zip(names, tags) for tag in group if tag.get("id")}
    for group in tags:
        for link in group:
            if link.name != "a" or link.get("href") is None:
                continue
            href = link["href"]
            if href.startswith("#") and href[1:] in targets:
                link["href"] = f"{targets[href[1:]]}#{quote(href[1:], safe=':')}"
            elif re.match(r"(https?|mailto):", href):
                link["href"] = quote(href, safe=":/?#[]@!$&'()*+,;=%~")
            else:
                link.unwrap()  # leads nowhere

    parts = []
    for name, group in zip(names, groups):
        body = "".join(
            str(node) if isinstance(node, Tag) else node.output_ready(formatter="minimal")
            for node in group
        )
        parts.append(Part(name, body, "<math" in body))
    return parts, toc
