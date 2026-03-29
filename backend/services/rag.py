"""RAG service — embedding, indexing, and vector search.

Provides the complete RAG pipeline:
- embed_chunks(): OpenAI Embeddings API batch calls (text-embedding-3-small, 1536 dims)
- upsert_chunks(): Insert/update chunks in Weaviate PdfChunk collection
- search(): Vector search with pdf_id filter, top_k=5
- index_pdf(): Full pipeline — extract text -> chunk -> embed -> upsert
- delete_index(): Remove all chunks for a PDF from Weaviate
- build_search_query(): Construct search query from page context + question
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from functools import lru_cache
from typing import Any

import openai

from config import settings
from services.chunker import Chunk, chunk_pages
from services.pdf_parser import extract_all_pages
from services.weaviate_client import (
    ensure_collection,
    get_collection,
    COLLECTION_NAME,
    get_client,
)

try:
    import weaviate.classes as wvc
except ImportError:
    wvc = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# Embedding model configuration
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536
EMBEDDING_BATCH_SIZE = 100

# Async OpenAI client (lazy initialization)
_async_client: openai.AsyncOpenAI | None = None


def _get_async_client() -> openai.AsyncOpenAI:
    """Get or create the async OpenAI client."""
    global _async_client
    if _async_client is None:
        _async_client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
    return _async_client


# ---------------------------------------------------------------------------
# Embedding cache
# ---------------------------------------------------------------------------


@lru_cache(maxsize=500)
def _cached_embedding(text_hash: str) -> tuple[float, ...]:
    """Cache wrapper — stores embeddings keyed by text hash.

    Note: This is populated by embed_with_cache(), not called directly
    with the OpenAI API. The actual embedding computation happens in
    embed_chunks() and results are stored here.
    """
    # This should not be called directly; it's a cache store.
    # If called without a prior cache entry, return empty (shouldn't happen).
    raise KeyError(f"No cached embedding for hash {text_hash}")


_embedding_store: dict[str, list[float]] = {}


def _text_hash(text: str) -> str:
    """Compute MD5 hash of text for cache key."""
    return hashlib.md5(text.encode()).hexdigest()


def get_cached_embedding(text: str) -> list[float] | None:
    """Retrieve a cached embedding for the given text, or None if not cached."""
    h = _text_hash(text)
    return _embedding_store.get(h)


def store_embedding_cache(text: str, embedding: list[float]) -> None:
    """Store an embedding in the cache."""
    h = _text_hash(text)
    _embedding_store[h] = embedding


# ---------------------------------------------------------------------------
# Embedding
# ---------------------------------------------------------------------------


async def embed_chunks(
    texts: list[str],
    batch_size: int = EMBEDDING_BATCH_SIZE,
) -> list[list[float]]:
    """Generate embeddings for a list of texts using OpenAI Embeddings API.

    Args:
        texts: List of text strings to embed.
        batch_size: Number of texts per API call (max 2048, default 100 for safety).

    Returns:
        List of embedding vectors (each 1536 dimensions).
    """
    if not texts:
        return []

    client = _get_async_client()
    all_embeddings: list[list[float]] = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]

        # Check cache for each text in the batch
        uncached_indices: list[int] = []
        uncached_texts: list[str] = []
        batch_embeddings: list[list[float] | None] = [None] * len(batch)

        for j, text in enumerate(batch):
            cached = get_cached_embedding(text)
            if cached is not None:
                batch_embeddings[j] = cached
            else:
                uncached_indices.append(j)
                uncached_texts.append(text)

        # Call API only for uncached texts
        if uncached_texts:
            response = await client.embeddings.create(
                model=EMBEDDING_MODEL,
                input=uncached_texts,
            )
            for k, emb_data in enumerate(response.data):
                idx = uncached_indices[k]
                embedding = emb_data.embedding
                batch_embeddings[idx] = embedding
                # Store in cache
                store_embedding_cache(batch[idx], embedding)

        all_embeddings.extend(e for e in batch_embeddings if e is not None)

    return all_embeddings


async def embed_single(text: str) -> list[float]:
    """Embed a single text string (with cache support).

    Convenience wrapper around embed_chunks for single-text use cases
    such as search query embedding.
    """
    cached = get_cached_embedding(text)
    if cached is not None:
        return cached

    result = await embed_chunks([text])
    return result[0]


# ---------------------------------------------------------------------------
# Weaviate operations
# ---------------------------------------------------------------------------


async def upsert_chunks(
    pdf_id: str,
    chunks: list[Chunk],
    embeddings: list[list[float]],
) -> int:
    """Insert or update chunks in the Weaviate PdfChunk collection.

    Each chunk gets a deterministic UUID based on pdf_id + page_num + chunk_index
    so re-indexing the same PDF overwrites existing chunks.

    Args:
        pdf_id: UUID of the source PDF.
        chunks: List of Chunk objects.
        embeddings: Corresponding embedding vectors.

    Returns:
        Number of chunks upserted.
    """
    if len(chunks) != len(embeddings):
        raise ValueError(
            f"chunks ({len(chunks)}) and embeddings ({len(embeddings)}) must have same length"
        )

    ensure_collection()
    collection = get_collection()

    count = 0
    with collection.batch.dynamic() as batch:
        for chunk, embedding in zip(chunks, embeddings):
            # Deterministic UUID for idempotent upserts
            chunk_uuid = _deterministic_uuid(
                pdf_id, chunk.page_num, chunk.chunk_index
            )

            properties = {
                "document": chunk.text,
                "pdf_id": chunk.pdf_id,
                "page_num": chunk.page_num,
                "chunk_index": chunk.chunk_index,
                "source_filename": chunk.source_filename,
            }

            batch.add_object(
                properties=properties,
                vector=embedding,
                uuid=chunk_uuid,
            )
            count += 1

    logger.info("Upserted %d chunks for pdf_id=%s", count, pdf_id)
    return count


def _deterministic_uuid(pdf_id: str, page_num: int, chunk_index: int) -> str:
    """Generate a deterministic UUID5 from chunk identifiers."""
    name = f"{pdf_id}_p{page_num}_c{chunk_index}"
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, name))


async def search(
    query: str,
    pdf_id: str,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Perform vector search on PdfChunk collection.

    Args:
        query: Search query text (will be embedded).
        pdf_id: Filter results to this PDF only.
        top_k: Maximum number of results to return.

    Returns:
        List of dicts with keys: text, page_num, chunk_index, source_filename, score.
    """
    ensure_collection()
    collection = get_collection()

    # Embed the query
    query_embedding = await embed_single(query)

    # Search with pdf_id filter
    results = collection.query.near_vector(
        near_vector=query_embedding,
        limit=top_k,
        filters=wvc.query.Filter.by_property("pdf_id").equal(pdf_id),
        return_metadata=wvc.query.MetadataQuery(distance=True),
    )

    search_results: list[dict[str, Any]] = []
    for obj in results.objects:
        props = obj.properties
        search_results.append(
            {
                "text": props.get("document", ""),
                "page_num": props.get("page_num", 0),
                "chunk_index": props.get("chunk_index", 0),
                "source_filename": props.get("source_filename", ""),
                "score": 1.0 - (obj.metadata.distance or 0.0),  # cosine similarity
            }
        )

    return search_results


async def delete_index(pdf_id: str) -> int:
    """Delete all chunks for a given PDF from Weaviate.

    Args:
        pdf_id: UUID of the PDF whose chunks should be deleted.

    Returns:
        Number of chunks deleted.
    """
    ensure_collection()
    collection = get_collection()

    # Use batch delete with filter
    result = collection.data.delete_many(
        where=wvc.query.Filter.by_property("pdf_id").equal(pdf_id),
    )

    deleted_count = result.successful if hasattr(result, "successful") else 0
    logger.info("Deleted %d chunks for pdf_id=%s", deleted_count, pdf_id)
    return deleted_count


# ---------------------------------------------------------------------------
# Search query construction
# ---------------------------------------------------------------------------


def build_search_query(current_page_text: str, user_question: str) -> str:
    """Construct a search query from current page context and user question.

    Strategy: Use the first 200 characters of the current page as context
    summary, combined with the user's question. This provides semantic
    grounding without diluting the embedding focus.

    Args:
        current_page_text: Full text of the page the user is currently viewing.
        user_question: The user's question.

    Returns:
        Combined query string for embedding.
    """
    page_summary = current_page_text[:200].strip()
    return f"{page_summary}\n\n{user_question}"


# ---------------------------------------------------------------------------
# Full indexing pipeline
# ---------------------------------------------------------------------------


async def index_pdf(pdf_id: str) -> int:
    """Execute the full RAG indexing pipeline for a PDF.

    Pipeline steps:
    1. Update index_status to 'in_progress'
    2. Extract text from all pages (PyMuPDF)
    3. Chunk pages (page-based with sub-splitting for long pages)
    4. Generate embeddings (OpenAI)
    5. Upsert chunks to Weaviate
    6. Update index_status to 'done' (or 'failed' on error)

    Args:
        pdf_id: UUID of the PDF to index.

    Returns:
        Number of chunks indexed.

    Raises:
        Exception: Re-raises any error after updating status to 'failed'.
    """
    from db.connection import get_connection
    from pathlib import Path

    pdf_path = str(Path(settings.pdf_storage_path) / f"{pdf_id}.pdf")

    # Update status to in_progress
    _update_index_status(pdf_id, "in_progress")

    try:
        # Step 1: Extract text from all pages
        print(f"[RAG] Step 1: Extracting text from {pdf_path}", flush=True)
        pages = extract_all_pages(pdf_path)
        print(f"[RAG] Extracted {len(pages)} pages", flush=True)

        # Step 2: Get source filename from DB
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT filename FROM pdfs WHERE id = ?", (pdf_id,)
            ).fetchone()
            source_filename = row["filename"] if row else "unknown.pdf"
        finally:
            conn.close()

        # Step 3: Chunk pages
        print(f"[RAG] Step 3: Chunking {len(pages)} pages", flush=True)
        chunks = chunk_pages(
            pages=pages,
            pdf_id=pdf_id,
            source_filename=source_filename,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        print(f"[RAG] Created {len(chunks)} chunks", flush=True)

        if not chunks:
            print(f"[RAG] No chunks generated, marking done", flush=True)
            _update_index_status(pdf_id, "done", chunk_count=0)
            return 0

        # Step 4: Generate embeddings
        print(f"[RAG] Step 4: Embedding {len(chunks)} chunks", flush=True)
        texts = [c.text for c in chunks]
        embeddings = await embed_chunks(texts)
        print(f"[RAG] Embedding complete: {len(embeddings)} vectors", flush=True)

        # Step 5: Upsert to Weaviate
        print(f"[RAG] Step 5: Upserting to Weaviate", flush=True)
        count = await upsert_chunks(pdf_id, chunks, embeddings)

        # Step 6: Update status to done
        _update_index_status(pdf_id, "done", chunk_count=count)
        print(f"[RAG] DONE: {count} chunks indexed for pdf_id={pdf_id}", flush=True)
        return count

    except Exception as e:
        print(f"[RAG] FAILED for pdf_id={pdf_id}: {e}", flush=True)
        import traceback
        traceback.print_exc()
        _update_index_status(pdf_id, "failed")
        raise


def _update_index_status(
    pdf_id: str,
    status: str,
    chunk_count: int | None = None,
) -> None:
    """Update the index_status in the SQLite pdfs table.

    Status mapping to indexed column:
    - pending: 0
    - in_progress: 0
    - done: 1
    - failed: -1
    """
    from db.connection import get_connection
    from datetime import datetime, timezone

    status_to_flag = {
        "pending": 0,
        "in_progress": 0,
        "done": 1,
        "failed": -1,
    }

    indexed_flag = status_to_flag.get(status, 0)

    conn = get_connection()
    try:
        if status == "done":
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """UPDATE pdfs
                   SET indexed = ?, index_status = ?, indexed_at = ?,
                       index_chunk_count = ?
                   WHERE id = ?""",
                (indexed_flag, status, now, chunk_count or 0, pdf_id),
            )
        else:
            conn.execute(
                """UPDATE pdfs
                   SET indexed = ?, index_status = ?
                   WHERE id = ?""",
                (indexed_flag, status, pdf_id),
            )
        conn.commit()
    finally:
        conn.close()
