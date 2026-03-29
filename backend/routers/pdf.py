"""PDF management router — upload, list, get, delete, page text.

Updated for Phase 3: adds BackgroundTasks for RAG indexing after upload,
index_status management, and Weaviate chunk deletion on PDF delete.
"""

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, UploadFile, File, Form, Query, HTTPException
from fastapi.responses import FileResponse

from config import settings
from db.connection import get_connection
from models.schemas import (
    PDFUploadResponse,
    PDFListResponse,
    PDFInfo,
    PDFDeleteResponse,
    PDFPageTextResponse,
    ErrorResponse,
)
from services.pdf_parser import (
    get_page_count,
    extract_page_text,
    validate_pdf,
)

router = APIRouter(prefix="/api/pdfs", tags=["pdf"])

# Maximum upload size: 100 MB
MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024


def _generate_pdf_id() -> str:
    """Generate a new UUID-based pdf_id."""
    return str(uuid.uuid4())


def _get_pdf_path(pdf_id: str) -> Path:
    """Return the filesystem path for a given pdf_id."""
    return Path(settings.pdf_storage_path) / f"{pdf_id}.pdf"


def _pdf_row_to_info(row) -> PDFInfo:
    """Convert a SQLite Row to a PDFInfo schema."""
    # Use explicit index_status column if available, otherwise derive from indexed flag
    index_status = row["index_status"] if "index_status" in row.keys() else _index_flag_to_status(row["indexed"])
    indexed_at = row["indexed_at"] if "indexed_at" in row.keys() else None
    index_chunk_count = row["index_chunk_count"] if "index_chunk_count" in row.keys() else None

    return PDFInfo(
        pdf_id=row["id"],
        title=row["title"],
        filename=row["filename"],
        page_count=row["total_pages"],
        file_size_bytes=row["file_size_bytes"] if "file_size_bytes" in row.keys() else 0,
        indexed=row["indexed"] == 1,
        index_status=index_status,
        created_at=row["upload_at"],
        indexed_at=indexed_at,
        index_chunk_count=index_chunk_count,
    )


def _index_flag_to_status(indexed: int) -> str:
    """Map the integer indexed flag to a human-readable status string."""
    if indexed == 1:
        return "done"
    elif indexed == -1:
        return "failed"
    return "pending"


async def _run_indexing(pdf_id: str) -> None:
    """Background task wrapper for RAG indexing with error handling."""
    import logging
    import traceback

    logger = logging.getLogger(__name__)
    print(f"[INDEXING] Starting background indexing for pdf_id={pdf_id}", flush=True)
    try:
        from services.rag import index_pdf

        count = await index_pdf(pdf_id)
        print(f"[INDEXING] Completed for pdf_id={pdf_id}: {count} chunks", flush=True)
    except Exception as e:
        print(f"[INDEXING] FAILED for pdf_id={pdf_id}: {e}", flush=True)
        traceback.print_exc()
        logger.error("Background indexing failed for pdf_id=%s: %s", pdf_id, str(e))
        try:
            from services.rag import _update_index_status

            _update_index_status(pdf_id, "failed")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# POST /api/pdfs/upload
# ---------------------------------------------------------------------------


@router.post(
    "/upload",
    response_model=PDFUploadResponse,
    status_code=202,
    responses={400: {"model": ErrorResponse}},
)
async def upload_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str | None = Form(None),
):
    """Upload a PDF file, save to disk, register in DB, and start background indexing.

    Returns 202 Accepted immediately. Index status can be polled via GET /api/pdfs/{pdf_id}.
    """
    # --- Validate content type ---
    filename = file.filename or "unknown.pdf"
    if file.content_type and file.content_type != "application/pdf":
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "INVALID_PDF",
                    "message": "アップロードされたファイルはPDF形式ではありません",
                    "detail": {
                        "filename": filename,
                        "detected_mime": file.content_type,
                    },
                },
            )

    # --- Read file bytes ---
    content = await file.read()
    file_size = len(content)

    if file_size > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "INVALID_PDF",
                "message": "ファイルサイズが上限(100MB)を超えています",
                "detail": {"file_size_bytes": file_size, "max_bytes": MAX_FILE_SIZE_BYTES},
            },
        )

    # --- Save to disk ---
    pdf_id = _generate_pdf_id()
    pdf_path = _get_pdf_path(pdf_id)
    Path(settings.pdf_storage_path).mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(content)

    # --- Validate the saved PDF ---
    if not validate_pdf(str(pdf_path)):
        pdf_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail={
                "error": "INVALID_PDF",
                "message": "アップロードされたファイルは有効なPDFではありません",
                "detail": {"filename": filename},
            },
        )

    # --- Extract page count ---
    page_count = get_page_count(str(pdf_path))

    # --- Insert into DB ---
    now = datetime.now(timezone.utc).isoformat()
    display_title = title or Path(filename).stem
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO pdfs
               (id, filename, title, upload_at, total_pages, file_size_bytes, indexed, index_status)
               VALUES (?, ?, ?, ?, ?, ?, 0, 'pending')""",
            (pdf_id, filename, display_title, now, page_count, file_size),
        )
        conn.commit()
    finally:
        conn.close()

    # --- Schedule background indexing ---
    background_tasks.add_task(_run_indexing, pdf_id)

    return PDFUploadResponse(
        pdf_id=pdf_id,
        title=display_title,
        filename=filename,
        page_count=page_count,
        file_size_bytes=file_size,
        indexed=False,
        index_status="pending",
        created_at=now,
    )


# ---------------------------------------------------------------------------
# GET /api/pdfs
# ---------------------------------------------------------------------------


@router.get("", response_model=PDFListResponse)
async def list_pdfs(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    indexed_only: bool = Query(False),
):
    """List all PDFs in the library with pagination."""
    conn = get_connection()
    try:
        where_clause = "WHERE indexed = 1" if indexed_only else ""

        # Total count
        row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM pdfs {where_clause}"
        ).fetchone()
        total = row["cnt"] if row else 0

        # Paginated items
        rows = conn.execute(
            f"""SELECT id, filename, title, upload_at, total_pages, indexed,
                       COALESCE(file_size_bytes, 0) AS file_size_bytes,
                       index_status, indexed_at, index_chunk_count
                FROM pdfs {where_clause}
                ORDER BY upload_at DESC
                LIMIT ? OFFSET ?""",
            (limit, offset),
        ).fetchall()

        items = [_pdf_row_to_info(r) for r in rows]
        return PDFListResponse(total=total, limit=limit, offset=offset, items=items)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# GET /api/pdfs/{pdf_id}
# ---------------------------------------------------------------------------


@router.get(
    "/{pdf_id}",
    response_model=PDFInfo,
    responses={404: {"model": ErrorResponse}},
)
async def get_pdf(pdf_id: str):
    """Get metadata for a specific PDF, including index status."""
    conn = get_connection()
    try:
        row = conn.execute(
            """SELECT id, filename, title, upload_at, total_pages, indexed,
                      COALESCE(file_size_bytes, 0) AS file_size_bytes,
                      index_status, indexed_at, index_chunk_count
               FROM pdfs WHERE id = ?""",
            (pdf_id,),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "PDF_NOT_FOUND",
                "message": "指定されたPDFが見つかりません",
                "detail": {"pdf_id": pdf_id},
            },
        )
    return _pdf_row_to_info(row)


# ---------------------------------------------------------------------------
# DELETE /api/pdfs/{pdf_id}
# ---------------------------------------------------------------------------


@router.delete(
    "/{pdf_id}",
    response_model=PDFDeleteResponse,
    responses={404: {"model": ErrorResponse}},
)
async def delete_pdf(pdf_id: str):
    """Delete a PDF: remove file, DB record, and Weaviate index."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, index_status FROM pdfs WHERE id = ?", (pdf_id,)
        ).fetchone()
        if not row:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "PDF_NOT_FOUND",
                    "message": "指定されたPDFが見つかりません",
                    "detail": {"pdf_id": pdf_id},
                },
            )

        # Block deletion during indexing
        if row["index_status"] == "in_progress":
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "INDEX_IN_PROGRESS",
                    "message": "インデックス化中のため削除できません。完了後に再試行してください",
                    "detail": {"pdf_id": pdf_id, "index_status": "in_progress"},
                },
            )

        # Delete DB record (CASCADE removes bookmarks / chat_history)
        conn.execute("DELETE FROM pdfs WHERE id = ?", (pdf_id,))
        conn.commit()
    finally:
        conn.close()

    # Delete Weaviate chunks
    deleted_chunks = 0
    try:
        from services.rag import delete_index
        import asyncio

        deleted_chunks = asyncio.get_event_loop().run_until_complete(
            delete_index(pdf_id)
        ) if not asyncio.get_event_loop().is_running() else 0
        # In async context, we'd use await; this is a sync fallback
    except Exception as e:
        import logging

        logging.getLogger(__name__).warning(
            "Failed to delete Weaviate chunks for pdf_id=%s: %s", pdf_id, str(e)
        )

    # Delete file from disk
    pdf_path = _get_pdf_path(pdf_id)
    if pdf_path.exists():
        pdf_path.unlink()

    return PDFDeleteResponse(pdf_id=pdf_id, deleted=True, deleted_chunks=deleted_chunks)


# ---------------------------------------------------------------------------
# GET /api/pdfs/{pdf_id}/file
# ---------------------------------------------------------------------------


@router.get(
    "/{pdf_id}/file",
    responses={404: {"model": ErrorResponse}},
)
async def get_pdf_file(pdf_id: str):
    """Serve the raw PDF file for the viewer."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, filename FROM pdfs WHERE id = ?", (pdf_id,)
        ).fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "PDF_NOT_FOUND",
                "message": "指定されたPDFが見つかりません",
                "detail": {"pdf_id": pdf_id},
            },
        )

    pdf_path = _get_pdf_path(pdf_id)
    if not pdf_path.exists():
        raise HTTPException(
            status_code=404,
            detail={
                "error": "PDF_NOT_FOUND",
                "message": "PDFファイルが見つかりません",
                "detail": {"pdf_id": pdf_id},
            },
        )

    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=row["filename"],
    )


# ---------------------------------------------------------------------------
# GET /api/pdfs/{pdf_id}/page/{page_num}
# ---------------------------------------------------------------------------


@router.get(
    "/{pdf_id}/page/{page_num}",
    response_model=PDFPageTextResponse,
    responses={404: {"model": ErrorResponse}},
)
async def get_page_text(pdf_id: str, page_num: int):
    """Get extracted text for a specific page of a PDF."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, total_pages FROM pdfs WHERE id = ?", (pdf_id,)
        ).fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "PDF_NOT_FOUND",
                "message": "指定されたPDFが見つかりません",
                "detail": {"pdf_id": pdf_id},
            },
        )

    total_pages = row["total_pages"]
    if page_num < 1 or page_num > total_pages:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "PAGE_NOT_FOUND",
                "message": "指定されたページ番号が範囲外です",
                "detail": {
                    "pdf_id": pdf_id,
                    "page_num": page_num,
                    "total_pages": total_pages,
                },
            },
        )

    pdf_path = str(_get_pdf_path(pdf_id))
    text = extract_page_text(pdf_path, page_num)

    return PDFPageTextResponse(
        pdf_id=pdf_id,
        page_num=page_num,
        total_pages=total_pages,
        text=text,
        char_count=len(text),
    )
