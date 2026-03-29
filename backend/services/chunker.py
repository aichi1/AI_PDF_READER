"""Page-based text chunking for RAG pipeline.

Strategy:
- 1 page = 1 chunk (default)
- Long pages (>2000 tokens) are sub-split with RecursiveCharacterTextSplitter-like logic
  (chunk_size=800 chars, overlap=100 chars)
- Each chunk includes metadata: pdf_id, page_num, chunk_index, source_filename
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Separators for recursive splitting, ordered by priority
_SEPARATORS = ["\n\n", "\n", "。", ".", " ", ""]


@dataclass
class Chunk:
    """A single text chunk with metadata."""

    text: str
    pdf_id: str
    page_num: int
    chunk_index: int
    source_filename: str
    char_count: int = field(init=False)

    def __post_init__(self) -> None:
        self.char_count = len(self.text)

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "pdf_id": self.pdf_id,
            "page_num": self.page_num,
            "chunk_index": self.chunk_index,
            "source_filename": self.source_filename,
            "char_count": self.char_count,
        }


def estimate_tokens(text: str) -> int:
    """Approximate token count.

    Heuristic:
    - English-dominant text: len(text) / 4
    - Japanese-dominant text: len(text) / 2
    We detect Japanese by checking if >30% of characters are CJK.
    """
    if not text:
        return 0
    cjk_count = sum(1 for ch in text if _is_cjk(ch))
    ratio = cjk_count / len(text) if text else 0
    if ratio > 0.3:
        # Japanese-dominant
        return max(1, len(text) // 2)
    else:
        # English-dominant
        return max(1, len(text) // 4)


def _is_cjk(ch: str) -> bool:
    """Check if a character is in CJK Unified Ideographs or common Japanese ranges."""
    cp = ord(ch)
    return (
        (0x4E00 <= cp <= 0x9FFF)      # CJK Unified Ideographs
        or (0x3040 <= cp <= 0x309F)    # Hiragana
        or (0x30A0 <= cp <= 0x30FF)    # Katakana
        or (0xFF00 <= cp <= 0xFFEF)    # Fullwidth Forms
    )


def chunk_pages(
    pages: list[dict],
    pdf_id: str,
    source_filename: str,
    max_tokens: int = 2000,
    chunk_size: int = 800,
    chunk_overlap: int = 100,
) -> list[Chunk]:
    """Split page texts into chunks.

    Args:
        pages: List of dicts with keys "page_num" and "text" (from pdf_parser.extract_all_pages).
        pdf_id: UUID of the PDF.
        source_filename: Original filename of the PDF.
        max_tokens: Token threshold above which a page is sub-split.
        chunk_size: Character size for sub-chunks.
        chunk_overlap: Character overlap between sub-chunks.

    Returns:
        List of Chunk objects, ordered by (page_num, chunk_index).
    """
    all_chunks: list[Chunk] = []

    for page in pages:
        page_num: int = page["page_num"]
        text: str = page["text"]

        if not text or not text.strip():
            continue

        token_count = estimate_tokens(text)

        if token_count <= max_tokens:
            # Page fits in one chunk
            all_chunks.append(
                Chunk(
                    text=text,
                    pdf_id=pdf_id,
                    page_num=page_num,
                    chunk_index=0,
                    source_filename=source_filename,
                )
            )
        else:
            # Sub-split long page
            sub_texts = _recursive_split(text, chunk_size, chunk_overlap)
            for idx, sub_text in enumerate(sub_texts):
                all_chunks.append(
                    Chunk(
                        text=sub_text,
                        pdf_id=pdf_id,
                        page_num=page_num,
                        chunk_index=idx,
                        source_filename=source_filename,
                    )
                )

    return all_chunks


def _recursive_split(
    text: str,
    chunk_size: int,
    chunk_overlap: int,
    separators: list[str] | None = None,
) -> list[str]:
    """Split text recursively using a hierarchy of separators.

    Mimics LangChain's RecursiveCharacterTextSplitter behavior.
    """
    if separators is None:
        separators = list(_SEPARATORS)

    if not text:
        return []

    if len(text) <= chunk_size:
        return [text]

    # Find the best separator that actually exists in the text
    separator = ""
    remaining_separators = []
    for i, sep in enumerate(separators):
        if sep == "":
            separator = sep
            remaining_separators = []
            break
        if sep in text:
            separator = sep
            remaining_separators = separators[i + 1 :]
            break

    # Split by the chosen separator
    if separator:
        splits = text.split(separator)
    else:
        # Character-level split as last resort
        splits = list(text)

    # Merge splits into chunks of appropriate size
    chunks: list[str] = []
    current_chunk: list[str] = []
    current_length = 0

    for split_text in splits:
        piece = split_text
        piece_len = len(piece)

        if current_length + piece_len + (len(separator) if current_chunk else 0) > chunk_size:
            if current_chunk:
                merged = separator.join(current_chunk)
                if merged.strip():
                    chunks.append(merged)

                # Handle overlap: keep trailing pieces that fit within overlap size
                overlap_chunk: list[str] = []
                overlap_len = 0
                for prev_piece in reversed(current_chunk):
                    if overlap_len + len(prev_piece) + len(separator) > chunk_overlap:
                        break
                    overlap_chunk.insert(0, prev_piece)
                    overlap_len += len(prev_piece) + len(separator)

                current_chunk = overlap_chunk
                current_length = overlap_len

            # If a single piece is too large, recursively split it
            if piece_len > chunk_size and remaining_separators:
                sub_chunks = _recursive_split(
                    piece, chunk_size, chunk_overlap, remaining_separators
                )
                # Add sub-chunks — first one may merge with overlap
                for sc in sub_chunks:
                    if current_length + len(sc) + (len(separator) if current_chunk else 0) > chunk_size:
                        if current_chunk:
                            merged = separator.join(current_chunk)
                            if merged.strip():
                                chunks.append(merged)
                        current_chunk = [sc]
                        current_length = len(sc)
                    else:
                        current_chunk.append(sc)
                        current_length += len(sc) + (len(separator) if len(current_chunk) > 1 else 0)
                continue

        current_chunk.append(piece)
        current_length += piece_len + (len(separator) if len(current_chunk) > 1 else 0)

    # Don't forget the last chunk
    if current_chunk:
        merged = separator.join(current_chunk)
        if merged.strip():
            chunks.append(merged)

    return chunks
