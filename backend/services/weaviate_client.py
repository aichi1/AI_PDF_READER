"""Weaviate connection management and collection initialization.

Manages the PdfChunk collection with:
- Properties: pdf_id (str), page_num (int), chunk_index (int), source_filename (str), document (text)
- Cosine similarity (Weaviate default)
- No vectorizer module — vectors are provided externally via OpenAI Embeddings
"""

from __future__ import annotations

import logging
from typing import Optional

import weaviate
import weaviate.classes as wvc
from weaviate.classes.config import Property, DataType, Configure

from config import settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = "PdfChunk"

_client: Optional[weaviate.WeaviateClient] = None


def get_client() -> weaviate.WeaviateClient:
    """Get or create a Weaviate client connection.

    Connects to the Weaviate instance specified by config.settings.weaviate_url.
    Uses weaviate.connect_to_local() for Docker-based deployments.
    """
    global _client

    if _client is not None and _client.is_connected():
        return _client

    # Parse host and port from weaviate_url
    url = settings.weaviate_url
    # Remove protocol prefix
    host = url.replace("http://", "").replace("https://", "")
    port = 8080
    if ":" in host:
        host, port_str = host.rsplit(":", 1)
        port = int(port_str)

    _client = weaviate.connect_to_local(host=host, port=port)
    logger.info("Connected to Weaviate at %s:%d", host, port)
    return _client


def ensure_collection() -> None:
    """Create the PdfChunk collection if it does not already exist.

    Schema:
    - document: text (the chunk text content)
    - pdf_id: text (UUID of the source PDF)
    - page_num: int (1-based page number)
    - chunk_index: int (chunk index within the page, 0-based)
    - source_filename: text (original PDF filename)

    Vector: externally provided (no vectorizer module).
    Distance metric: cosine (Weaviate default).
    """
    client = get_client()

    if client.collections.exists(COLLECTION_NAME):
        logger.info("Collection '%s' already exists", COLLECTION_NAME)
        return

    client.collections.create(
        name=COLLECTION_NAME,
        vectorizer_config=Configure.Vectorizer.none(),
        properties=[
            Property(
                name="document",
                data_type=DataType.TEXT,
                description="Chunk text content",
            ),
            Property(
                name="pdf_id",
                data_type=DataType.TEXT,
                description="UUID of the source PDF",
            ),
            Property(
                name="page_num",
                data_type=DataType.INT,
                description="1-based page number",
            ),
            Property(
                name="chunk_index",
                data_type=DataType.INT,
                description="Chunk index within the page (0-based)",
            ),
            Property(
                name="source_filename",
                data_type=DataType.TEXT,
                description="Original PDF filename",
            ),
        ],
    )
    logger.info("Created collection '%s'", COLLECTION_NAME)


def get_collection():
    """Return the PdfChunk collection object for queries and inserts."""
    client = get_client()
    return client.collections.get(COLLECTION_NAME)


def close_client() -> None:
    """Close the Weaviate client connection."""
    global _client
    if _client is not None:
        try:
            _client.close()
        except Exception:
            pass
        _client = None
        logger.info("Weaviate client closed")
