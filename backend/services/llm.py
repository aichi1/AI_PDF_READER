"""LLM service — OpenAI ChatCompletion with streaming, cost tracking, and prompt construction.

Provides:
- SYSTEM_PROMPT: Reading assistant system prompt with KaTeX output instructions
- build_user_prompt(): Construct user prompt from page context + RAG results + question
- generate_stream(): Async generator yielding SSE events from OpenAI streaming
- generate_response(): Non-streaming single response
- calculate_cost(): Token-based cost calculation with model-specific pricing
- check_monthly_budget(): Verify monthly cost limit before API call
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

import openai

from config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# System Prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """あなたは学習者の読書を支援するAIアシスタントです。
ユーザーが今読んでいるPDFの内容を踏まえて、質問に丁寧に答えてください。

あなたの役割:
- PDFの内容をベースに、概念の解説・具体例の提示・計算の実行・コードの実行結果の説明を行う
- PDFに書かれている理論や手法を使って、ユーザーの具体的な疑問に答える
- PDFに直接書かれていなくても、PDFの文脈に関連する質問には知識を活用して回答する
- 回答ではPDFのどの部分に関連するかを示す（該当する場合）

制約:
- PDFと無関係な話題の場合のみ「この質問はPDFの内容と関連がないようです」と伝える
- 数式はKaTeX形式（$...$または$$...$$）で出力する
- 回答は簡潔かつ正確に。箇条書きを積極的に活用する
- プログラミングの式や評価を聞かれた場合は、ステップバイステップで評価過程を示す

数式が含まれる場合は必ずKaTeX形式で出力してください。
インライン数式: $f(x) = \\sum_{i=0}^{n} x_i$
ブロック数式: $$E = mc^2$$"""

# ---------------------------------------------------------------------------
# Model pricing (per 1M tokens, USD)
# ---------------------------------------------------------------------------

MODEL_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o": {
        "input": 2.50,
        "output": 10.00,
    },
    "gpt-4o-mini": {
        "input": 0.150,
        "output": 0.600,
    },
}

# ---------------------------------------------------------------------------
# Async OpenAI client (lazy init)
# ---------------------------------------------------------------------------

_async_client: openai.AsyncOpenAI | None = None


def _get_async_client() -> openai.AsyncOpenAI:
    """Get or create the async OpenAI client."""
    global _async_client
    if _async_client is None:
        _async_client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
    return _async_client


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------


def build_user_prompt(
    current_page_num: int,
    current_page_text: str,
    retrieved_chunks: list[dict[str, Any]],
    user_question: str,
) -> str:
    """Construct the user prompt from page context, RAG results, and question.

    Args:
        current_page_num: Page number the user is currently viewing.
        current_page_text: Full text of the current page.
        retrieved_chunks: RAG search results, each with 'page_num' and 'text' keys.
        user_question: The user's question.

    Returns:
        Formatted user prompt string.
    """
    chunks_text = "\n\n---\n\n".join(
        [f"[ページ {c['page_num']}]\n{c['text']}" for c in retrieved_chunks]
    )

    return f"""現在ページ（page {current_page_num}）の内容:
{current_page_text}

関連箇所（RAG検索結果）:
{chunks_text}

質問: {user_question}"""


# ---------------------------------------------------------------------------
# Cost calculation
# ---------------------------------------------------------------------------


def calculate_cost(
    input_tokens: int,
    output_tokens: int,
    model: str,
) -> float:
    """Calculate the USD cost for a given token usage.

    Args:
        input_tokens: Number of input (prompt) tokens.
        output_tokens: Number of output (completion) tokens.
        model: Model name (e.g. 'gpt-4o-mini').

    Returns:
        Cost in USD.
    """
    pricing = MODEL_PRICING.get(model, MODEL_PRICING["gpt-4o-mini"])
    input_cost = (input_tokens / 1_000_000) * pricing["input"]
    output_cost = (output_tokens / 1_000_000) * pricing["output"]
    return round(input_cost + output_cost, 8)


# ---------------------------------------------------------------------------
# Monthly budget check
# ---------------------------------------------------------------------------


def get_monthly_cost() -> float:
    """Query the cost_log table for total cost in the current month.

    Returns:
        Total cost in USD for the current calendar month.
    """
    from db.connection import get_connection

    now = datetime.now(timezone.utc)
    month_start = now.strftime("%Y-%m-01")

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0.0) AS total FROM cost_log WHERE date >= ?",
            (month_start,),
        ).fetchone()
        return float(row["total"]) if row else 0.0
    finally:
        conn.close()


def check_monthly_budget() -> tuple[bool, float, float]:
    """Check if the monthly budget is exceeded.

    Returns:
        Tuple of (is_within_budget, used_usd, limit_usd).
    """
    used = get_monthly_cost()
    limit = settings.monthly_budget_usd
    return (used < limit, used, limit)


# ---------------------------------------------------------------------------
# Cost logging
# ---------------------------------------------------------------------------


def log_cost(
    input_tokens: int,
    output_tokens: int,
    model: str,
    cost_usd: float,
) -> None:
    """Write a cost entry to the cost_log table.

    Args:
        input_tokens: Number of input tokens used.
        output_tokens: Number of output tokens used.
        model: Model name.
        cost_usd: Calculated cost in USD.
    """
    from db.connection import get_connection

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO cost_log (date, input_tokens, output_tokens, embedding_tokens, model, cost_usd)
               VALUES (?, ?, ?, 0, ?, ?)""",
            (now, input_tokens, output_tokens, model, cost_usd),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Chat history DB operations
# ---------------------------------------------------------------------------


def save_chat_message(
    pdf_id: str,
    session_id: str,
    message_id: str,
    role: str,
    content: str,
    source_pages: list[int] | None = None,
    token_used: int | None = None,
    cost_usd: float | None = None,
    model: str | None = None,
    page_num: int | None = None,
) -> None:
    """Save a chat message (user or assistant) to the chat_history table.

    Requires the extended chat_history schema (see CHAT_HISTORY_MIGRATION).
    The migration adds: session_id, message_id, role, content, source_pages, cost_usd
    columns to the original phase-01 schema.

    Args:
        pdf_id: PDF identifier.
        session_id: Chat session identifier.
        message_id: Unique message identifier.
        role: 'user' or 'assistant'.
        content: Message text.
        source_pages: Referenced page numbers (assistant only).
        token_used: Token count (assistant only).
        cost_usd: Cost in USD (assistant only).
        model: Model name (assistant only).
        page_num: Current page number when message was sent.
    """
    from db.connection import get_connection

    now = datetime.now(timezone.utc).isoformat()
    source_pages_json = json.dumps(source_pages) if source_pages else None

    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO chat_history
               (pdf_id, session_id, message_id, role, content, source_pages,
                tokens_used, cost_usd, model, page, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                pdf_id,
                session_id,
                message_id,
                role,
                content,
                source_pages_json,
                token_used or 0,
                cost_usd or 0.0,
                model or "",
                page_num or 0,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Schema migration for chat_history (extends phase-01 schema)
# ---------------------------------------------------------------------------

CHAT_HISTORY_MIGRATION = """
-- Phase 4: Extend chat_history table for full chat support.
-- Original phase-01 schema: id, pdf_id, page, question, answer, tokens_used, model, created_at
-- New columns: session_id, message_id, role, content, source_pages, cost_usd

-- Drop and recreate with full schema (safe for MVP — no production data to migrate)
DROP TABLE IF EXISTS chat_history;

CREATE TABLE IF NOT EXISTS chat_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    pdf_id       TEXT NOT NULL,
    session_id   TEXT,
    message_id   TEXT,
    role         TEXT NOT NULL DEFAULT 'user',
    content      TEXT NOT NULL DEFAULT '',
    source_pages TEXT,
    page         INTEGER DEFAULT 0,
    tokens_used  INTEGER NOT NULL DEFAULT 0,
    cost_usd     REAL NOT NULL DEFAULT 0.0,
    model        TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    FOREIGN KEY (pdf_id) REFERENCES pdfs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_pdf ON chat_history(pdf_id);
CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_history(session_id);
"""


def run_chat_migration() -> None:
    """Run the chat_history schema migration.

    Call this at application startup to ensure the extended schema is in place.
    """
    from db.connection import get_connection

    conn = get_connection()
    try:
        conn.executescript(CHAT_HISTORY_MIGRATION)
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Streaming generation
# ---------------------------------------------------------------------------


async def generate_stream(
    session_id: str,
    message_id: str,
    user_prompt: str,
    model: str | None = None,
) -> AsyncGenerator[str, None]:
    """Generate a streaming response from OpenAI ChatCompletion.

    Yields SSE-formatted events:
        data: {"type":"start","session_id":"...","message_id":"..."}
        data: {"type":"delta","text":"..."}
        data: {"type":"end","source_pages":[...],"token_used":N,"cost_usd":N,"model":"..."}
        data: [DONE]

    Args:
        session_id: Chat session identifier.
        message_id: Unique message identifier.
        user_prompt: Constructed user prompt (page context + RAG + question).
        model: Model to use (defaults to settings.default_model).

    Yields:
        SSE-formatted string events.
    """
    model = model or settings.default_model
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
            # Usage info comes in the final chunk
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

    # End event — source_pages will be injected by the caller via end_event_data
    end_event = {
        "type": "end",
        "source_pages": [],  # Placeholder — overridden by caller wrapper
        "token_used": total_tokens,
        "cost_usd": cost,
        "model": model,
    }
    yield f"data: {json.dumps(end_event, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


async def generate_stream_with_context(
    session_id: str,
    message_id: str,
    user_prompt: str,
    source_pages: list[int],
    model: str | None = None,
) -> AsyncGenerator[str, None]:
    """Streaming wrapper that injects source_pages into the end event.

    This wraps generate_stream() and replaces the end event's source_pages
    with the actual RAG search result pages.

    Args:
        session_id: Chat session identifier.
        message_id: Unique message identifier.
        user_prompt: Constructed user prompt.
        source_pages: Page numbers from RAG search results.
        model: Model to use.

    Yields:
        SSE-formatted string events.
    """
    model = model or settings.default_model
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

    # End event with actual source pages
    end_event = {
        "type": "end",
        "source_pages": source_pages,
        "token_used": total_tokens,
        "cost_usd": cost,
        "model": model,
    }
    yield f"data: {json.dumps(end_event, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"

    # Log cost and save assistant message after stream completes
    log_cost(input_tokens, output_tokens, model, cost)
    save_chat_message(
        pdf_id="",  # Will be set by caller via wrapper
        session_id=session_id,
        message_id=message_id,
        role="assistant",
        content=full_text,
        source_pages=source_pages,
        token_used=total_tokens,
        cost_usd=cost,
        model=model,
    )


# ---------------------------------------------------------------------------
# Non-streaming generation
# ---------------------------------------------------------------------------


async def generate_response(
    user_prompt: str,
    model: str | None = None,
) -> dict[str, Any]:
    """Generate a non-streaming response from OpenAI ChatCompletion.

    Args:
        user_prompt: Constructed user prompt.
        model: Model to use (defaults to settings.default_model).

    Returns:
        Dict with keys: answer, input_tokens, output_tokens, cost_usd, model.
    """
    model = model or settings.default_model
    client = _get_async_client()

    response = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        stream=False,
    )

    answer = response.choices[0].message.content or ""
    usage = response.usage
    input_tokens = usage.prompt_tokens if usage else 0
    output_tokens = usage.completion_tokens if usage else 0
    cost = calculate_cost(input_tokens, output_tokens, model)

    # Log cost
    log_cost(input_tokens, output_tokens, model, cost)

    return {
        "answer": answer,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "cost_usd": cost,
        "model": model,
    }


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------


def generate_message_id() -> str:
    """Generate a unique message ID."""
    return f"msg_{uuid.uuid4().hex[:12]}"


def generate_session_id() -> str:
    """Generate a unique session ID."""
    return f"sess_{uuid.uuid4().hex[:12]}"
