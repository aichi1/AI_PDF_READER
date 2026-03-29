"""Tests for RAG pipeline components.

Tests cover:
- Chunker: page splitting, long page sub-splitting, token estimation
- Search query construction
- Embedding cache behavior
"""

import pytest

from services.chunker import (
    Chunk,
    chunk_pages,
    estimate_tokens,
    _recursive_split,
    _is_cjk,
)
from services.rag import (
    build_search_query,
    get_cached_embedding,
    store_embedding_cache,
    _text_hash,
    _deterministic_uuid,
    _embedding_store,
)


# ---------------------------------------------------------------------------
# Token estimation tests
# ---------------------------------------------------------------------------


class TestEstimateTokens:
    """Tests for the token estimation heuristic."""

    def test_empty_string(self):
        assert estimate_tokens("") == 0

    def test_english_text(self):
        """English text: ~len/4 tokens."""
        text = "Hello world, this is a test sentence for token estimation."
        tokens = estimate_tokens(text)
        expected = len(text) // 4
        assert tokens == expected

    def test_japanese_text(self):
        """Japanese text: ~len/2 tokens."""
        text = "これはテスト文章です。日本語のトークン数を推定します。"
        tokens = estimate_tokens(text)
        expected = len(text) // 2
        assert tokens == expected

    def test_mixed_text_mostly_english(self):
        """Mixed text with <30% CJK should use English ratio."""
        text = "This is mostly English with a few 日本語 words mixed in for testing purposes."
        tokens = estimate_tokens(text)
        # CJK ratio < 0.3, so English ratio applies
        expected = len(text) // 4
        assert tokens == expected

    def test_single_character(self):
        assert estimate_tokens("a") == 1
        assert estimate_tokens("あ") == 1


class TestIsCjk:
    """Tests for CJK character detection."""

    def test_hiragana(self):
        assert _is_cjk("あ") is True

    def test_katakana(self):
        assert _is_cjk("ア") is True

    def test_kanji(self):
        assert _is_cjk("漢") is True

    def test_ascii(self):
        assert _is_cjk("a") is False
        assert _is_cjk("1") is False


# ---------------------------------------------------------------------------
# Chunker tests
# ---------------------------------------------------------------------------


class TestChunkPages:
    """Tests for page-based chunking."""

    def test_single_short_page(self):
        """A short page produces exactly one chunk."""
        pages = [{"page_num": 1, "text": "Short page text."}]
        chunks = chunk_pages(pages, pdf_id="test-id", source_filename="test.pdf")

        assert len(chunks) == 1
        assert chunks[0].text == "Short page text."
        assert chunks[0].pdf_id == "test-id"
        assert chunks[0].page_num == 1
        assert chunks[0].chunk_index == 0
        assert chunks[0].source_filename == "test.pdf"
        assert chunks[0].char_count == len("Short page text.")

    def test_multiple_pages(self):
        """Multiple short pages produce one chunk each."""
        pages = [
            {"page_num": 1, "text": "Page one content."},
            {"page_num": 2, "text": "Page two content."},
            {"page_num": 3, "text": "Page three content."},
        ]
        chunks = chunk_pages(pages, pdf_id="test-id", source_filename="test.pdf")

        assert len(chunks) == 3
        for i, chunk in enumerate(chunks):
            assert chunk.page_num == i + 1
            assert chunk.chunk_index == 0

    def test_empty_page_skipped(self):
        """Empty pages are skipped."""
        pages = [
            {"page_num": 1, "text": "Has content."},
            {"page_num": 2, "text": ""},
            {"page_num": 3, "text": "   "},
            {"page_num": 4, "text": "Also has content."},
        ]
        chunks = chunk_pages(pages, pdf_id="test-id", source_filename="test.pdf")

        assert len(chunks) == 2
        assert chunks[0].page_num == 1
        assert chunks[1].page_num == 4

    def test_long_page_sub_split(self):
        """A page exceeding max_tokens is split into sub-chunks."""
        # Create a long English text (>2000 tokens ~ >8000 chars)
        long_text = "This is a test sentence. " * 400  # ~10000 chars, ~2500 tokens
        pages = [{"page_num": 1, "text": long_text}]
        chunks = chunk_pages(
            pages,
            pdf_id="test-id",
            source_filename="test.pdf",
            max_tokens=2000,
            chunk_size=800,
            chunk_overlap=100,
        )

        assert len(chunks) > 1
        # All chunks should have the same page_num
        for chunk in chunks:
            assert chunk.page_num == 1
        # chunk_index should be sequential
        for i, chunk in enumerate(chunks):
            assert chunk.chunk_index == i
        # Each chunk should be <= chunk_size (approximately)
        for chunk in chunks:
            assert len(chunk.text) <= 800 + 200  # Allow some flexibility for separator handling

    def test_long_japanese_page_sub_split(self):
        """Japanese page with >2000 tokens (>4000 chars) is sub-split."""
        # Japanese: len/2 tokens, so 4100 chars ~ 2050 tokens (> 2000)
        long_text = "これはテスト文章です。" * 400  # ~4400 chars, ~2200 tokens
        pages = [{"page_num": 1, "text": long_text}]
        chunks = chunk_pages(
            pages,
            pdf_id="test-id",
            source_filename="test.pdf",
            max_tokens=2000,
            chunk_size=800,
            chunk_overlap=100,
        )

        assert len(chunks) > 1

    def test_chunk_metadata(self):
        """Verify chunk metadata is correctly assigned."""
        pages = [{"page_num": 5, "text": "Content on page 5."}]
        chunks = chunk_pages(
            pages, pdf_id="abc-123", source_filename="report.pdf"
        )

        assert len(chunks) == 1
        chunk = chunks[0]
        assert chunk.pdf_id == "abc-123"
        assert chunk.page_num == 5
        assert chunk.chunk_index == 0
        assert chunk.source_filename == "report.pdf"

    def test_chunk_to_dict(self):
        """Test Chunk.to_dict() serialization."""
        chunk = Chunk(
            text="Hello world",
            pdf_id="test-id",
            page_num=1,
            chunk_index=0,
            source_filename="test.pdf",
        )
        d = chunk.to_dict()
        assert d["text"] == "Hello world"
        assert d["pdf_id"] == "test-id"
        assert d["page_num"] == 1
        assert d["chunk_index"] == 0
        assert d["source_filename"] == "test.pdf"
        assert d["char_count"] == 11


# ---------------------------------------------------------------------------
# Recursive split tests
# ---------------------------------------------------------------------------


class TestRecursiveSplit:
    """Tests for the recursive text splitting algorithm."""

    def test_short_text_no_split(self):
        """Text shorter than chunk_size returns as-is."""
        result = _recursive_split("Hello world", chunk_size=800, chunk_overlap=100)
        assert result == ["Hello world"]

    def test_split_by_double_newline(self):
        """Text with paragraph breaks splits on double newlines first."""
        text = "Paragraph 1.\n\nParagraph 2.\n\nParagraph 3."
        result = _recursive_split(text, chunk_size=20, chunk_overlap=0)
        assert len(result) >= 2

    def test_split_preserves_content(self):
        """All original content should appear in the split chunks."""
        text = "A" * 100 + "\n\n" + "B" * 100 + "\n\n" + "C" * 100
        result = _recursive_split(text, chunk_size=120, chunk_overlap=0)
        combined = "".join(result)
        # Content should be preserved (minus separators which may be dropped)
        assert "A" * 100 in combined or all(
            "A" * 50 in chunk for chunk in result if "A" in chunk
        )

    def test_empty_text(self):
        result = _recursive_split("", chunk_size=800, chunk_overlap=100)
        assert result == []


# ---------------------------------------------------------------------------
# Search query construction tests
# ---------------------------------------------------------------------------


class TestBuildSearchQuery:
    """Tests for search query construction."""

    def test_basic_query(self):
        """Query combines page summary and question."""
        page_text = "This is the content of the current page about statistics."
        question = "What is the mean?"
        result = build_search_query(page_text, question)
        assert "This is the content" in result
        assert "What is the mean?" in result
        assert "\n\n" in result

    def test_long_page_truncated(self):
        """Page text longer than 200 chars is truncated."""
        long_page = "A" * 500
        question = "Test question?"
        result = build_search_query(long_page, question)
        # The page summary should be at most 200 chars
        parts = result.split("\n\n")
        assert len(parts[0]) <= 200

    def test_short_page(self):
        """Short page text is used as-is."""
        page_text = "Short."
        question = "Why?"
        result = build_search_query(page_text, question)
        assert result == "Short.\n\nWhy?"

    def test_japanese_query(self):
        """Works with Japanese text."""
        page_text = "これはテストページです。統計学の基礎について説明しています。"
        question = "平均とは何ですか？"
        result = build_search_query(page_text, question)
        assert "テストページ" in result
        assert "平均とは何ですか？" in result


# ---------------------------------------------------------------------------
# Embedding cache tests
# ---------------------------------------------------------------------------


class TestEmbeddingCache:
    """Tests for the embedding caching mechanism."""

    def setup_method(self):
        """Clear cache before each test."""
        _embedding_store.clear()

    def test_store_and_retrieve(self):
        """Store an embedding and retrieve it."""
        text = "test text for caching"
        embedding = [0.1, 0.2, 0.3]
        store_embedding_cache(text, embedding)
        result = get_cached_embedding(text)
        assert result == embedding

    def test_cache_miss(self):
        """Non-cached text returns None."""
        result = get_cached_embedding("never cached text")
        assert result is None

    def test_different_texts_different_hashes(self):
        """Different texts produce different cache entries."""
        store_embedding_cache("text A", [1.0, 2.0])
        store_embedding_cache("text B", [3.0, 4.0])
        assert get_cached_embedding("text A") == [1.0, 2.0]
        assert get_cached_embedding("text B") == [3.0, 4.0]

    def test_text_hash_deterministic(self):
        """Same text always produces the same hash."""
        h1 = _text_hash("hello")
        h2 = _text_hash("hello")
        assert h1 == h2

    def test_text_hash_different_inputs(self):
        """Different texts produce different hashes."""
        h1 = _text_hash("hello")
        h2 = _text_hash("world")
        assert h1 != h2


# ---------------------------------------------------------------------------
# Deterministic UUID tests
# ---------------------------------------------------------------------------


class TestDeterministicUuid:
    """Tests for deterministic UUID generation."""

    def test_same_input_same_uuid(self):
        """Same inputs produce the same UUID."""
        u1 = _deterministic_uuid("pdf-1", 1, 0)
        u2 = _deterministic_uuid("pdf-1", 1, 0)
        assert u1 == u2

    def test_different_input_different_uuid(self):
        """Different inputs produce different UUIDs."""
        u1 = _deterministic_uuid("pdf-1", 1, 0)
        u2 = _deterministic_uuid("pdf-1", 1, 1)
        u3 = _deterministic_uuid("pdf-2", 1, 0)
        assert u1 != u2
        assert u1 != u3
