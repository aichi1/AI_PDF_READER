"""Tests for PDF upload endpoint and PyMuPDF text extraction.

These tests exercise:
1. The POST /api/pdfs/upload endpoint (file save + DB insert + 202 response)
2. The pdf_parser.extract_page_text function with a real PDF
"""

import io
import os
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

# ---------------------------------------------------------------------------
# Test 1: PDF upload endpoint
# ---------------------------------------------------------------------------


@pytest.fixture
def _setup_test_env(tmp_path):
    """Patch settings and prepare a fresh SQLite database for each test."""
    db_path = str(tmp_path / "test.db")
    pdf_dir = str(tmp_path / "pdfs")
    os.makedirs(pdf_dir, exist_ok=True)

    # Patch settings before importing the app
    with patch("config.settings") as mock_settings:
        mock_settings.database_path = db_path
        mock_settings.pdf_storage_path = pdf_dir
        mock_settings.openai_api_key = ""
        mock_settings.weaviate_url = "http://localhost:8080"
        mock_settings.monthly_budget_usd = 20.0
        mock_settings.default_model = "gpt-4o-mini"
        mock_settings.rag_top_k = 5
        mock_settings.chunk_size = 800
        mock_settings.chunk_overlap = 100
        mock_settings.available_models = ["gpt-4o", "gpt-4o-mini"]

        # Create tables
        conn = sqlite3.connect(db_path)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS pdfs (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                title TEXT,
                upload_at TEXT NOT NULL,
                total_pages INTEGER NOT NULL,
                file_size_bytes INTEGER DEFAULT 0,
                indexed INTEGER DEFAULT 0
            )"""
        )
        conn.commit()
        conn.close()

        yield {
            "db_path": db_path,
            "pdf_dir": pdf_dir,
        }


def _make_minimal_pdf() -> bytes:
    """Create a minimal valid PDF in memory using PyMuPDF.

    If PyMuPDF is not installed, falls back to a hand-crafted minimal PDF.
    """
    try:
        import fitz

        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), "Hello, PDF World!", fontsize=12)
        pdf_bytes = doc.tobytes()
        doc.close()
        return pdf_bytes
    except ImportError:
        # Fallback: minimal PDF that most parsers accept
        return (
            b"%PDF-1.0\n"
            b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/MediaBox[0 0 595 842]/Parent 2 0 R>>endobj\n"
            b"xref\n0 4\n"
            b"0000000000 65535 f \n"
            b"0000000009 00000 n \n"
            b"0000000058 00000 n \n"
            b"0000000115 00000 n \n"
            b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n190\n%%EOF"
        )


class TestPdfUploadEndpoint:
    """Test suite for the /api/pdfs/upload endpoint."""

    def test_upload_valid_pdf(self, _setup_test_env):
        """Uploading a valid PDF returns 202 with correct metadata."""
        from fastapi.testclient import TestClient
        from main import app

        client = TestClient(app)

        pdf_bytes = _make_minimal_pdf()
        response = client.post(
            "/api/pdfs/upload",
            files={"file": ("test_doc.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
            data={"title": "Test Document"},
        )

        assert response.status_code == 202
        body = response.json()
        assert body["filename"] == "test_doc.pdf"
        assert body["title"] == "Test Document"
        assert body["indexed"] is False
        assert body["index_status"] == "pending"
        assert body["page_count"] >= 1
        assert body["file_size_bytes"] > 0
        assert "pdf_id" in body
        assert "created_at" in body

        # Verify the file was written to disk
        pdf_path = Path(_setup_test_env["pdf_dir"]) / f"{body['pdf_id']}.pdf"
        assert pdf_path.exists()

    def test_upload_invalid_file_rejected(self, _setup_test_env):
        """Uploading a non-PDF file returns 400 INVALID_PDF."""
        from fastapi.testclient import TestClient
        from main import app

        client = TestClient(app)

        response = client.post(
            "/api/pdfs/upload",
            files={"file": ("not_a_pdf.txt", io.BytesIO(b"just text"), "text/plain")},
        )

        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Test 2: PyMuPDF text extraction
# ---------------------------------------------------------------------------


class TestPdfParser:
    """Test suite for pdf_parser text extraction."""

    def test_extract_page_text(self):
        """extract_page_text returns text from a generated PDF."""
        import fitz

        from services.pdf_parser import extract_page_text

        # Create a PDF with known content
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        # Insert text in the middle of the page (not in header/footer zone)
        page.insert_text((72, 421), "テスト本文テキスト", fontsize=14)
        page.insert_text((72, 450), "Second line of content", fontsize=12)

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            doc.save(f.name)
            doc.close()
            temp_path = f.name

        try:
            text = extract_page_text(temp_path, page_num=1)
            # The text should contain our inserted content
            assert "テスト本文テキスト" in text
            assert "Second line" in text
        finally:
            os.unlink(temp_path)

    def test_extract_page_text_invalid_page(self):
        """extract_page_text raises ValueError for out-of-range page."""
        import fitz

        from services.pdf_parser import extract_page_text

        doc = fitz.open()
        doc.new_page()

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            doc.save(f.name)
            doc.close()
            temp_path = f.name

        try:
            with pytest.raises(ValueError, match="out of range"):
                extract_page_text(temp_path, page_num=99)
        finally:
            os.unlink(temp_path)

    def test_page_number_removal(self):
        """Standalone page numbers are removed from extracted text."""
        from services.pdf_parser import _remove_page_numbers

        text = "Some content\n42\nMore content\n"
        result = _remove_page_numbers(text)
        assert "42" not in result.split("\n")
        assert "Some content" in result
        assert "More content" in result

    def test_unicode_normalization(self):
        """NFKC normalization converts fullwidth characters."""
        from services.pdf_parser import _normalize_unicode

        # Fullwidth 'A' (U+FF21) should become regular 'A'
        result = _normalize_unicode("\uff21\uff22\uff23")
        assert result == "ABC"
