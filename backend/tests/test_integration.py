"""Integration tests for Phase 5: Bookmark CRUD, Cost tracking, Settings API.

These tests verify end-to-end flows against a real SQLite database
(in-memory or temp file) using the FastAPI TestClient.
"""

import os
import sys
import tempfile
from datetime import datetime, timezone

import pytest

# ---------------------------------------------------------------------------
# Path setup: ensure backend modules are importable
# ---------------------------------------------------------------------------
# The tests run from the project root; backend code lives in outputs/phase-01/backend/
# We inject the path so that 'config', 'db', 'models', 'routers' are importable.
BACKEND_DIR = os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "phase-01", "backend"
)
sys.path.insert(0, os.path.abspath(BACKEND_DIR))

# Also add phase-05 routers directory so overrides can be imported
PHASE5_DIR = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.abspath(PHASE5_DIR))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _temp_database(tmp_path, monkeypatch):
    """Create a fresh temp SQLite database for each test."""
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr("config.settings.database_path", db_path)

    # Run migrations to create tables
    from db.migrations import run_migrations
    run_migrations()

    # Also create the settings table (phase-05 addition)
    from db.connection import get_connection
    conn = get_connection()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    yield db_path


@pytest.fixture
def seed_pdf(tmp_path):
    """Insert a test PDF record into the pdfs table."""
    from db.connection import get_connection

    pdf_id = "pdf_test_001"
    conn = get_connection()
    conn.execute(
        "INSERT INTO pdfs (id, filename, title, upload_at, total_pages, indexed) VALUES (?, ?, ?, ?, ?, ?)",
        (pdf_id, "test.pdf", "Test PDF", "2026-03-29T00:00:00Z", 100, 1),
    )
    conn.commit()
    conn.close()
    return pdf_id


@pytest.fixture
def client():
    """Create a FastAPI TestClient with all routers mounted."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    # Import phase-05 routers (full implementations)
    from routers.bookmark import router as bookmark_router
    from routers.cost import router as cost_router
    from routers.settings import router as settings_router

    app = FastAPI()
    app.include_router(bookmark_router)
    app.include_router(cost_router)
    app.include_router(settings_router)
    return TestClient(app)


# ===========================================================================
# Test: Bookmark CRUD flow
# ===========================================================================


class TestBookmarkCRUD:
    """Test the full bookmark lifecycle: create, read, update, delete."""

    def test_get_bookmark_no_bookmark(self, client, seed_pdf):
        """GET with no bookmark returns null fields."""
        resp = client.get(f"/api/bookmarks/{seed_pdf}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["pdf_id"] == seed_pdf
        assert data["page_num"] is None
        assert data["note"] is None
        assert data["updated_at"] is None

    def test_create_bookmark(self, client, seed_pdf):
        """PUT creates a new bookmark."""
        resp = client.put(
            f"/api/bookmarks/{seed_pdf}",
            json={"page_num": 42, "note": "Chapter 3 start"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["pdf_id"] == seed_pdf
        assert data["page_num"] == 42
        assert data["note"] == "Chapter 3 start"
        assert data["updated_at"] is not None

    def test_update_bookmark_overwrites(self, client, seed_pdf):
        """PUT again overwrites the existing bookmark (UPSERT)."""
        client.put(
            f"/api/bookmarks/{seed_pdf}",
            json={"page_num": 42},
        )
        resp = client.put(
            f"/api/bookmarks/{seed_pdf}",
            json={"page_num": 55, "note": "Updated"},
        )
        assert resp.status_code == 200
        assert resp.json()["page_num"] == 55
        assert resp.json()["note"] == "Updated"

        # Verify GET returns the updated value
        get_resp = client.get(f"/api/bookmarks/{seed_pdf}")
        assert get_resp.json()["page_num"] == 55

    def test_delete_bookmark(self, client, seed_pdf):
        """DELETE removes the bookmark."""
        client.put(
            f"/api/bookmarks/{seed_pdf}",
            json={"page_num": 10},
        )
        resp = client.delete(f"/api/bookmarks/{seed_pdf}")
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True

        # Verify GET returns null
        get_resp = client.get(f"/api/bookmarks/{seed_pdf}")
        assert get_resp.json()["page_num"] is None

    def test_delete_bookmark_not_found(self, client, seed_pdf):
        """DELETE when no bookmark exists returns 404."""
        resp = client.delete(f"/api/bookmarks/{seed_pdf}")
        assert resp.status_code == 404

    def test_bookmark_page_out_of_range(self, client, seed_pdf):
        """PUT with page_num > total_pages returns 400."""
        resp = client.put(
            f"/api/bookmarks/{seed_pdf}",
            json={"page_num": 999},
        )
        assert resp.status_code == 400

    def test_bookmark_pdf_not_found(self, client):
        """Operations on non-existent PDF return 404."""
        resp = client.get("/api/bookmarks/pdf_nonexistent")
        assert resp.status_code == 404

    def test_full_crud_cycle(self, client, seed_pdf):
        """Full cycle: create -> read -> update -> read -> delete -> read."""
        # Create
        client.put(f"/api/bookmarks/{seed_pdf}", json={"page_num": 1})

        # Read
        r1 = client.get(f"/api/bookmarks/{seed_pdf}")
        assert r1.json()["page_num"] == 1

        # Update
        client.put(f"/api/bookmarks/{seed_pdf}", json={"page_num": 50, "note": "Halfway"})

        # Read
        r2 = client.get(f"/api/bookmarks/{seed_pdf}")
        assert r2.json()["page_num"] == 50
        assert r2.json()["note"] == "Halfway"

        # Delete
        client.delete(f"/api/bookmarks/{seed_pdf}")

        # Read (should be null)
        r3 = client.get(f"/api/bookmarks/{seed_pdf}")
        assert r3.json()["page_num"] is None


# ===========================================================================
# Test: Cost tracking accuracy
# ===========================================================================


class TestCostTracking:
    """Test cost aggregation from cost_log table."""

    def _insert_cost_log(self, date: str, model: str, cost: float, input_t: int, output_t: int):
        from db.connection import get_connection
        conn = get_connection()
        conn.execute(
            "INSERT INTO cost_log (date, input_tokens, output_tokens, embedding_tokens, model, cost_usd) VALUES (?, ?, ?, 0, ?, ?)",
            (date, input_t, output_t, model, cost),
        )
        conn.commit()
        conn.close()

    def test_current_cost_empty(self, client):
        """GET /api/cost/current with no log entries returns zero usage."""
        resp = client.get("/api/cost/current")
        assert resp.status_code == 200
        data = resp.json()
        assert data["used_usd"] == 0.0
        assert data["usage_rate"] == 0.0
        assert data["request_count"] == 0

    def test_current_cost_with_entries(self, client):
        """GET /api/cost/current aggregates cost_log entries for current month."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._insert_cost_log(today, "gpt-4o-mini", 0.001, 500, 200)
        self._insert_cost_log(today, "gpt-4o", 0.010, 1000, 400)

        resp = client.get("/api/cost/current")
        assert resp.status_code == 200
        data = resp.json()
        assert abs(data["used_usd"] - 0.011) < 0.0001
        assert data["request_count"] == 2
        assert data["token_count"]["input"] == 1500
        assert data["token_count"]["output"] == 600

    def test_current_cost_budget_calculation(self, client):
        """Verify remaining_usd and usage_rate are calculated correctly."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._insert_cost_log(today, "gpt-4o-mini", 5.0, 10000, 5000)

        resp = client.get("/api/cost/current")
        data = resp.json()
        assert abs(data["remaining_usd"] - 15.0) < 0.01
        assert abs(data["usage_rate"] - 0.25) < 0.01

    def test_cost_history(self, client):
        """GET /api/cost/history returns daily aggregation."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._insert_cost_log(today, "gpt-4o-mini", 0.001, 100, 50)
        self._insert_cost_log(today, "gpt-4o-mini", 0.002, 200, 100)

        resp = client.get("/api/cost/history?days=7")
        assert resp.status_code == 200
        data = resp.json()
        assert data["days"] == 7
        assert len(data["history"]) >= 1

        day_entry = data["history"][0]
        assert day_entry["date"] == today
        assert abs(day_entry["used_usd"] - 0.003) < 0.0001
        assert day_entry["request_count"] == 2

    def test_cost_reset(self, client):
        """POST /api/cost/reset deletes current month's entries."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._insert_cost_log(today, "gpt-4o-mini", 1.0, 1000, 500)

        resp = client.post("/api/cost/reset", json={"confirm": True})
        assert resp.status_code == 200
        assert resp.json()["reset"] is True

        # Verify cost is now zero
        cost_resp = client.get("/api/cost/current")
        assert cost_resp.json()["used_usd"] == 0.0

    def test_cost_reset_requires_confirm(self, client):
        """POST /api/cost/reset without confirm=true returns 400."""
        resp = client.post("/api/cost/reset", json={"confirm": False})
        assert resp.status_code == 400


# ===========================================================================
# Test: Settings API
# ===========================================================================


class TestSettingsAPI:
    """Test settings CRUD operations."""

    def test_get_default_settings(self, client):
        """GET /api/settings returns defaults when nothing persisted."""
        resp = client.get("/api/settings")
        assert resp.status_code == 200
        data = resp.json()
        assert data["model"] == "gpt-4o-mini"
        assert "gpt-4o" in data["available_models"]
        assert "gpt-4o-mini" in data["available_models"]
        assert data["budget_usd"] == 20.0
        assert data["rag_top_k"] == 5
        assert data["language"] == "ja"

    def test_update_model(self, client):
        """PUT /api/settings updates the model."""
        resp = client.put("/api/settings", json={"model": "gpt-4o"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["updated"] is True
        assert data["settings"]["model"] == "gpt-4o"

        # Verify GET reflects the change
        get_resp = client.get("/api/settings")
        assert get_resp.json()["model"] == "gpt-4o"

    def test_update_invalid_model(self, client):
        """PUT with unknown model returns 400."""
        resp = client.put("/api/settings", json={"model": "gpt-unknown"})
        assert resp.status_code == 400

    def test_partial_update(self, client):
        """PUT with partial fields only updates those fields."""
        # Set model first
        client.put("/api/settings", json={"model": "gpt-4o"})

        # Update only rag_top_k
        resp = client.put("/api/settings", json={"rag_top_k": 10})
        assert resp.status_code == 200
        data = resp.json()["settings"]
        assert data["model"] == "gpt-4o"  # unchanged
        assert data["rag_top_k"] == 10  # updated

    def test_update_budget(self, client):
        """PUT updates budget_usd."""
        resp = client.put("/api/settings", json={"budget_usd": 50.0})
        assert resp.status_code == 200
        assert resp.json()["settings"]["budget_usd"] == 50.0

    def test_update_language(self, client):
        """PUT updates language setting."""
        resp = client.put("/api/settings", json={"language": "en"})
        assert resp.status_code == 200
        assert resp.json()["settings"]["language"] == "en"
