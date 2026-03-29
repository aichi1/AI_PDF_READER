"""Chat router — POST /api/chat (stream + non-stream), GET/DELETE history.

Implements:
- POST /api/chat: RAG search + LLM generation with SSE streaming or JSON response
- GET /api/chat/history/{pdf_id}: Paginated chat history
- DELETE /api/chat/history/{pdf_id}: Delete all chat history for a PDF
"""

from __future__ import annotations

import json
import logging
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from config import settings
from db.connection import get_connection
from models.schemas import (
    ChatHistoryDeleteResponse,
    ChatHistoryResponse,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ErrorResponse,
)
from services.llm import (
    build_user_prompt,
    calculate_cost,
    check_monthly_budget,
    generate_message_id,
    generate_response,
    generate_session_id,
    log_cost,
    save_chat_message,
    SYSTEM_PROMPT,
)
from services.rag import build_search_query, search

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])


# ---------------------------------------------------------------------------
# POST /api/chat
# ---------------------------------------------------------------------------


@router.post("")
async def chat(request: ChatRequest):
    """Send a chat message. RAG search + LLM call.

    When stream=true, returns SSE events:
        data: {"type":"start","session_id":"...","message_id":"..."}
        data: {"type":"delta","text":"..."}
        data: {"type":"end","source_pages":[...],"token_used":N,"cost_usd":N,"model":"..."}
        data: [DONE]

    When stream=false, returns a single JSON ChatResponse.

    Returns 429 if monthly cost budget is exceeded.
    """
    # Budget check
    within_budget, used_usd, limit_usd = check_monthly_budget()
    if not within_budget:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "API_LIMIT_EXCEEDED",
                "message": "月次APIコスト上限に達しました",
                "detail": {"limit_usd": limit_usd, "used_usd": round(used_usd, 4)},
            },
        )

    # Generate IDs
    session_id = request.session_id or generate_session_id()
    message_id = generate_message_id()

    # Get current page text for context
    current_page_text = _get_page_text(request.pdf_id)
    current_page_num = _get_current_page_num(request.pdf_id)

    # RAG search
    search_query = build_search_query(current_page_text, request.message)
    rag_results = await search(
        query=search_query,
        pdf_id=request.pdf_id,
        top_k=settings.rag_top_k,
    )

    # Extract source pages (deduplicated, sorted)
    source_pages = sorted(set(r["page_num"] for r in rag_results))

    # Build user prompt
    user_prompt = build_user_prompt(
        current_page_num=current_page_num,
        current_page_text=current_page_text,
        retrieved_chunks=rag_results,
        user_question=request.message,
    )

    # Save user message to history
    save_chat_message(
        pdf_id=request.pdf_id,
        session_id=session_id,
        message_id=f"{message_id}_q",
        role="user",
        content=request.message,
        page_num=current_page_num,
    )

    if request.stream:
        return StreamingResponse(
            _stream_chat(
                pdf_id=request.pdf_id,
                session_id=session_id,
                message_id=message_id,
                user_prompt=user_prompt,
                source_pages=source_pages,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    else:
        return await _non_stream_chat(
            pdf_id=request.pdf_id,
            session_id=session_id,
            message_id=message_id,
            user_prompt=user_prompt,
            source_pages=source_pages,
        )


async def _stream_chat(
    pdf_id: str,
    session_id: str,
    message_id: str,
    user_prompt: str,
    source_pages: list[int],
) -> AsyncGenerator[str, None]:
    """SSE streaming generator for chat responses.

    Handles the full lifecycle: start event -> delta events -> end event -> [DONE].
    Saves the assistant message and cost log after streaming completes.
    """
    import openai as openai_module
    from services.llm import _get_async_client, SYSTEM_PROMPT

    model = settings.default_model
    client = _get_async_client()

    # Start event
    start_event = {
        "type": "start",
        "session_id": session_id,
        "message_id": message_id,
    }
    yield f"data: {json.dumps(start_event, ensure_ascii=False)}\n\n"

    full_text = ""
    input_tokens = 0
    output_tokens = 0

    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            stream=True,
            stream_options={"include_usage": True},
        )

        async for chunk in response:
            # Usage info comes in the final chunk with stream_options
            if chunk.usage is not None:
                input_tokens = chunk.usage.prompt_tokens
                output_tokens = chunk.usage.completion_tokens

            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta and delta.content:
                    full_text += delta.content
                    delta_event = {"type": "delta", "text": delta.content}
                    yield f"data: {json.dumps(delta_event, ensure_ascii=False)}\n\n"

    except Exception as e:
        logger.error("OpenAI streaming error: %s", str(e))
        error_event = {
            "type": "error",
            "error": "INTERNAL_ERROR",
            "message": f"LLM応答の生成中にエラーが発生しました: {str(e)}",
        }
        yield f"data: {json.dumps(error_event, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
        return

    # Calculate cost
    cost = calculate_cost(input_tokens, output_tokens, model)
    total_tokens = input_tokens + output_tokens

    # End event
    end_event = {
        "type": "end",
        "source_pages": source_pages,
        "token_used": total_tokens,
        "cost_usd": cost,
        "model": model,
    }
    yield f"data: {json.dumps(end_event, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"

    # Post-stream: save assistant message and log cost
    log_cost(input_tokens, output_tokens, model, cost)
    save_chat_message(
        pdf_id=pdf_id,
        session_id=session_id,
        message_id=message_id,
        role="assistant",
        content=full_text,
        source_pages=source_pages,
        token_used=total_tokens,
        cost_usd=cost,
        model=model,
    )


async def _non_stream_chat(
    pdf_id: str,
    session_id: str,
    message_id: str,
    user_prompt: str,
    source_pages: list[int],
) -> ChatResponse:
    """Non-streaming chat: single JSON response."""
    result = await generate_response(user_prompt)

    # Save assistant message
    save_chat_message(
        pdf_id=pdf_id,
        session_id=session_id,
        message_id=message_id,
        role="assistant",
        content=result["answer"],
        source_pages=source_pages,
        token_used=result["total_tokens"],
        cost_usd=result["cost_usd"],
        model=result["model"],
    )

    return ChatResponse(
        session_id=session_id,
        message_id=message_id,
        answer=result["answer"],
        source_pages=source_pages,
        token_used=result["total_tokens"],
        cost_usd=result["cost_usd"],
        model=result["model"],
    )


# ---------------------------------------------------------------------------
# GET /api/chat/history/{pdf_id}
# ---------------------------------------------------------------------------


@router.get("/history/{pdf_id}", response_model=ChatHistoryResponse)
async def get_chat_history(
    pdf_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Get chat history for a specific PDF with pagination."""
    conn = get_connection()
    try:
        # Get total count
        count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM chat_history WHERE pdf_id = ?",
            (pdf_id,),
        ).fetchone()
        total = count_row["cnt"] if count_row else 0

        if total == 0:
            return ChatHistoryResponse(
                pdf_id=pdf_id,
                total=0,
                limit=limit,
                offset=offset,
                messages=[],
            )

        # Fetch messages
        rows = conn.execute(
            """SELECT message_id, session_id, role, content, source_pages,
                      tokens_used, cost_usd, created_at
               FROM chat_history
               WHERE pdf_id = ?
               ORDER BY created_at ASC
               LIMIT ? OFFSET ?""",
            (pdf_id, limit, offset),
        ).fetchall()

        messages = []
        for row in rows:
            source_pages = None
            if row["source_pages"]:
                try:
                    source_pages = json.loads(row["source_pages"])
                except (json.JSONDecodeError, TypeError):
                    source_pages = None

            messages.append(
                ChatMessage(
                    message_id=row["message_id"] or "",
                    session_id=row["session_id"],
                    role=row["role"] or "user",
                    content=row["content"] or "",
                    source_pages=source_pages,
                    token_used=row["tokens_used"] if row["tokens_used"] else None,
                    cost_usd=row["cost_usd"] if row["cost_usd"] else None,
                    timestamp=row["created_at"] or "",
                )
            )

        return ChatHistoryResponse(
            pdf_id=pdf_id,
            total=total,
            limit=limit,
            offset=offset,
            messages=messages,
        )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# DELETE /api/chat/history/{pdf_id}
# ---------------------------------------------------------------------------


@router.delete("/history/{pdf_id}", response_model=ChatHistoryDeleteResponse)
async def delete_chat_history(pdf_id: str):
    """Delete all chat history for a specific PDF."""
    conn = get_connection()
    try:
        # Check if any history exists
        count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM chat_history WHERE pdf_id = ?",
            (pdf_id,),
        ).fetchone()
        total = count_row["cnt"] if count_row else 0

        if total == 0:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "CHAT_HISTORY_NOT_FOUND",
                    "message": "指定されたPDFのチャット履歴が存在しません",
                    "detail": {"pdf_id": pdf_id},
                },
            )

        conn.execute("DELETE FROM chat_history WHERE pdf_id = ?", (pdf_id,))
        conn.commit()

        return ChatHistoryDeleteResponse(pdf_id=pdf_id, deleted_count=total)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def _get_page_text(pdf_id: str) -> str:
    """Get the text of the first page for the given PDF as context fallback.

    In production, the current page number would come from the client request.
    For now, we use page 1 as default context.
    """
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id FROM pdfs WHERE id = ?", (pdf_id,)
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
    finally:
        conn.close()

    # Try to get page text from Weaviate chunks
    try:
        from services.weaviate_client import get_collection, ensure_collection

        try:
            import weaviate.classes as wvc
        except ImportError:
            return ""

        ensure_collection()
        collection = get_collection()
        results = collection.query.near_vector(
            near_vector=[0.0] * 1536,  # dummy vector
            limit=1,
            filters=wvc.query.Filter.by_property("pdf_id").equal(pdf_id)
            & wvc.query.Filter.by_property("page_num").equal(1),
        )
        if results.objects:
            return results.objects[0].properties.get("document", "")
    except Exception:
        pass

    return ""


def _get_current_page_num(pdf_id: str) -> int:
    """Get the current page number for context.

    In a full implementation, this would come from the client.
    Falls back to page 1.
    """
    return 1
