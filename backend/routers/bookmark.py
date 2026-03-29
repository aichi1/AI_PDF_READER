"""Bookmark router — full implementation with SQLite persistence.

Endpoints:
- GET  /api/bookmarks/{pdf_id} — Get bookmark (null fields if none exists)
- PUT  /api/bookmarks/{pdf_id} — Create/update bookmark (UPSERT via DELETE+INSERT)
- DELETE /api/bookmarks/{pdf_id} — Delete bookmark (404 if not exists)
"""

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from models.schemas import (
    BookmarkUpdate,
    BookmarkResponse,
    BookmarkDeleteResponse,
    ErrorResponse,
)
from db.connection import get_connection

router = APIRouter(prefix="/api/bookmarks", tags=["bookmark"])


def _verify_pdf_exists(pdf_id: str) -> None:
    """Raise 404 if pdf_id does not exist in pdfs table."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT id FROM pdfs WHERE id = ?", (pdf_id,)).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "PDF_NOT_FOUND",
                    "message": "指定されたPDFが見つかりません",
                    "detail": {"pdf_id": pdf_id},
                },
            )
    finally:
        conn.close()


@router.get(
    "/{pdf_id}",
    response_model=BookmarkResponse,
    responses={404: {"model": ErrorResponse}},
)
async def get_bookmark(pdf_id: str):
    """Get the bookmark for a specific PDF.

    Returns null fields for page_num/note/updated_at if no bookmark exists
    (as long as the PDF itself exists).
    """
    _verify_pdf_exists(pdf_id)

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT page, note, created_at FROM bookmarks WHERE pdf_id = ? ORDER BY created_at DESC LIMIT 1",
            (pdf_id,),
        ).fetchone()

        if row is None:
            return BookmarkResponse(
                pdf_id=pdf_id,
                page_num=None,
                note=None,
                updated_at=None,
            )

        return BookmarkResponse(
            pdf_id=pdf_id,
            page_num=row["page"],
            note=row["note"],
            updated_at=row["created_at"],
        )
    finally:
        conn.close()


@router.put(
    "/{pdf_id}",
    response_model=BookmarkResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def update_bookmark(pdf_id: str, body: BookmarkUpdate):
    """Create or update a bookmark for a PDF (UPSERT via DELETE old + INSERT new)."""
    _verify_pdf_exists(pdf_id)

    # Validate page_num against total_pages
    conn = get_connection()
    try:
        pdf_row = conn.execute(
            "SELECT total_pages FROM pdfs WHERE id = ?", (pdf_id,)
        ).fetchone()
        if pdf_row and body.page_num > pdf_row["total_pages"]:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "PAGE_NOT_FOUND",
                    "message": "指定されたページ番号が範囲外です",
                    "detail": {
                        "pdf_id": pdf_id,
                        "page_num": body.page_num,
                        "total_pages": pdf_row["total_pages"],
                    },
                },
            )

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        # UPSERT: delete existing bookmark for this pdf_id, then insert new one
        conn.execute("DELETE FROM bookmarks WHERE pdf_id = ?", (pdf_id,))
        conn.execute(
            "INSERT INTO bookmarks (pdf_id, page, note, created_at) VALUES (?, ?, ?, ?)",
            (pdf_id, body.page_num, body.note, now),
        )
        conn.commit()

        return BookmarkResponse(
            pdf_id=pdf_id,
            page_num=body.page_num,
            note=body.note,
            updated_at=now,
        )
    finally:
        conn.close()


@router.delete(
    "/{pdf_id}",
    response_model=BookmarkDeleteResponse,
    responses={404: {"model": ErrorResponse}},
)
async def delete_bookmark(pdf_id: str):
    """Delete the bookmark for a specific PDF. Returns 404 if no bookmark exists."""
    _verify_pdf_exists(pdf_id)

    conn = get_connection()
    try:
        cursor = conn.execute(
            "DELETE FROM bookmarks WHERE pdf_id = ?", (pdf_id,)
        )
        conn.commit()

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "BOOKMARK_NOT_FOUND",
                    "message": "指定されたPDFにしおりが登録されていません",
                    "detail": {"pdf_id": pdf_id},
                },
            )

        return BookmarkDeleteResponse(pdf_id=pdf_id, deleted=True)
    finally:
        conn.close()
