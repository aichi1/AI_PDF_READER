"""PDF text extraction using PyMuPDF (fitz).

Provides page-by-page text extraction with:
- Header/footer removal (top/bottom 10% of page)
- Page number removal (regex: ^\s*\d+\s*$)
- Unicode normalization (NFKC)
- Figure caption detection
"""

import re
import unicodedata

import fitz  # PyMuPDF

# Pattern to detect standalone page numbers
PAGE_NUMBER_PATTERN = re.compile(r"^\s*\d+\s*$", re.MULTILINE)

# Pattern to detect figure/table captions
CAPTION_PATTERN = re.compile(
    r"^(図|表|Figure|Table|Fig\.)\s*\d+", re.MULTILINE
)


def extract_page_text(
    pdf_path: str,
    page_num: int,
    remove_headers: bool = True,
) -> str:
    """Extract cleaned text from a single page of a PDF.

    Args:
        pdf_path: Path to the PDF file on disk.
        page_num: 1-based page number.
        remove_headers: Whether to strip header/footer regions.

    Returns:
        Cleaned text string for the requested page.

    Raises:
        FileNotFoundError: If pdf_path does not exist.
        ValueError: If page_num is out of range.
    """
    doc = fitz.open(pdf_path)
    try:
        if page_num < 1 or page_num > len(doc):
            raise ValueError(
                f"page_num {page_num} out of range (1-{len(doc)})"
            )
        page = doc[page_num - 1]
        if remove_headers:
            text = _extract_without_header_footer(page)
        else:
            text = page.get_text("text")
        text = _remove_page_numbers(text)
        text = _normalize_unicode(text)
        return text.strip()
    finally:
        doc.close()


def extract_all_pages(pdf_path: str) -> list[dict]:
    """Extract text from every page of a PDF.

    Returns a list of dicts, one per page:
        [{"page_num": 1, "text": "...", "char_count": 123, "has_caption": False}, ...]
    """
    doc = fitz.open(pdf_path)
    try:
        pages = []
        for i in range(len(doc)):
            page = doc[i]
            text = _extract_without_header_footer(page)
            text = _remove_page_numbers(text)
            text = _normalize_unicode(text)
            text = text.strip()
            has_caption = bool(CAPTION_PATTERN.search(text))
            pages.append(
                {
                    "page_num": i + 1,
                    "text": text,
                    "char_count": len(text),
                    "has_caption": has_caption,
                }
            )
        return pages
    finally:
        doc.close()


def get_page_count(pdf_path: str) -> int:
    """Return the total number of pages in a PDF."""
    doc = fitz.open(pdf_path)
    try:
        return len(doc)
    finally:
        doc.close()


def get_pdf_outline(pdf_path: str) -> list[dict]:
    """Extract the table of contents (outline) from a PDF.

    Returns a list of dicts:
        [{"level": 1, "title": "Chapter 1", "page_num": 1}, ...]
    """
    doc = fitz.open(pdf_path)
    try:
        toc = doc.get_toc(simple=True)
        return [
            {"level": level, "title": title, "page_num": page}
            for level, title, page in toc
        ]
    finally:
        doc.close()


def validate_pdf(pdf_path: str) -> bool:
    """Check if a file is a valid PDF that fitz can open.

    Returns True if valid, False otherwise.
    """
    try:
        doc = fitz.open(pdf_path)
        _ = len(doc)
        doc.close()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _extract_without_header_footer(page: fitz.Page) -> str:
    """Extract text blocks excluding the top/bottom 10% of the page."""
    page_rect = page.rect
    page_height = page_rect.height
    threshold_top = page_height * 0.10
    threshold_bottom = page_height * 0.90

    blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
    lines: list[str] = []
    for block in blocks:
        # Skip image blocks (type 1)
        if block.get("type", 0) != 0:
            continue
        bbox = block["bbox"]  # (x0, y0, x1, y1)
        y0 = bbox[1]
        y1 = bbox[3]
        # Keep block only if its center is within the middle 80%
        center_y = (y0 + y1) / 2
        if threshold_top < center_y < threshold_bottom:
            for line_group in block.get("lines", []):
                spans_text = "".join(
                    span["text"] for span in line_group.get("spans", [])
                )
                if spans_text.strip():
                    lines.append(spans_text)
    return "\n".join(lines)


def _remove_page_numbers(text: str) -> str:
    """Remove lines that consist solely of a page number."""
    return PAGE_NUMBER_PATTERN.sub("", text)


def _normalize_unicode(text: str) -> str:
    """Apply NFKC normalization to the text."""
    return unicodedata.normalize("NFKC", text)
