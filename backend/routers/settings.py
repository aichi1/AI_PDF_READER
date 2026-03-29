"""Settings router — full implementation with SQLite persistence.

Endpoints:
- GET /api/settings  — Current settings (model, available_models, budget, RAG params, language)
- PUT /api/settings  — Update settings (partial update, validate model name)

Settings are persisted in a SQLite `settings` table (key-value store).
Falls back to config.py defaults for any key not yet persisted.
"""

from fastapi import APIRouter, HTTPException

from models.schemas import (
    SettingsResponse,
    SettingsUpdate,
    SettingsUpdateResponse,
    ErrorResponse,
)
from db.connection import get_connection
from config import settings as app_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])

# Ensure the settings table exists (idempotent)
_TABLE_CREATED = False


def _ensure_settings_table() -> None:
    """Create settings key-value table if it doesn't exist."""
    global _TABLE_CREATED
    if _TABLE_CREATED:
        return
    conn = get_connection()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.commit()
        _TABLE_CREATED = True
    finally:
        conn.close()


def _get_setting(conn, key: str, default: str) -> str:
    """Get a setting value from DB, falling back to default."""
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (key,)
    ).fetchone()
    return row["value"] if row else default


def _set_setting(conn, key: str, value: str) -> None:
    """Upsert a setting value."""
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = ?",
        (key, value, value),
    )


def _build_settings_response(conn) -> SettingsResponse:
    """Build the current settings response from DB + defaults."""
    return SettingsResponse(
        model=_get_setting(conn, "model", app_settings.default_model),
        available_models=app_settings.available_models,
        budget_usd=float(_get_setting(conn, "budget_usd", str(app_settings.monthly_budget_usd))),
        rag_top_k=int(_get_setting(conn, "rag_top_k", str(app_settings.rag_top_k))),
        chunk_size=int(_get_setting(conn, "chunk_size", str(app_settings.chunk_size))),
        chunk_overlap=int(_get_setting(conn, "chunk_overlap", str(app_settings.chunk_overlap))),
        language=_get_setting(conn, "language", "ja"),
    )


@router.get(
    "",
    response_model=SettingsResponse,
    responses={500: {"model": ErrorResponse}},
)
async def get_settings():
    """Get current application settings."""
    _ensure_settings_table()

    conn = get_connection()
    try:
        return _build_settings_response(conn)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "INTERNAL_ERROR",
                "message": "設定ファイルの読み込みに失敗しました",
                "detail": {"reason": str(e)},
            },
        )
    finally:
        conn.close()


@router.put(
    "",
    response_model=SettingsUpdateResponse,
    responses={400: {"model": ErrorResponse}},
)
async def update_settings(body: SettingsUpdate):
    """Update application settings (partial update).

    Validates model name against available_models list.
    Only fields provided (non-None) are updated.
    """
    _ensure_settings_table()

    # Validate model name if provided
    if body.model is not None and body.model not in app_settings.available_models:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "INVALID_SETTINGS",
                "message": "指定されたモデルは利用できません",
                "detail": {
                    "requested_model": body.model,
                    "available_models": app_settings.available_models,
                },
            },
        )

    conn = get_connection()
    try:
        if body.model is not None:
            _set_setting(conn, "model", body.model)
        if body.budget_usd is not None:
            _set_setting(conn, "budget_usd", str(body.budget_usd))
        if body.rag_top_k is not None:
            _set_setting(conn, "rag_top_k", str(body.rag_top_k))
        if body.chunk_size is not None:
            _set_setting(conn, "chunk_size", str(body.chunk_size))
        if body.chunk_overlap is not None:
            _set_setting(conn, "chunk_overlap", str(body.chunk_overlap))
        if body.language is not None:
            _set_setting(conn, "language", body.language)

        conn.commit()

        current = _build_settings_response(conn)
        return SettingsUpdateResponse(updated=True, settings=current)
    finally:
        conn.close()
