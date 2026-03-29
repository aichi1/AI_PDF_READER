"""Cost management router — full implementation with SQLite cost_log aggregation.

Endpoints:
- GET  /api/cost/current — Monthly usage + remaining budget + usage_rate
- GET  /api/cost/history — Daily usage for last N days
- POST /api/cost/reset   — Manual reset (requires confirm:true)
"""

from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, HTTPException, Query

from models.schemas import (
    CostCurrentResponse,
    CostHistoryResponse,
    CostHistoryDay,
    CostResetRequest,
    CostResetResponse,
    TokenCount,
    ErrorResponse,
)
from db.connection import get_connection
from config import settings

router = APIRouter(prefix="/api/cost", tags=["cost"])


def _get_current_month_start() -> str:
    """Return the first day of the current month as YYYY-MM-DD."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-01")


def _get_next_month_start() -> str:
    """Return the first day of the next month as ISO 8601 string."""
    now = datetime.now(timezone.utc)
    if now.month == 12:
        next_month = now.replace(year=now.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        next_month = now.replace(month=now.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return next_month.strftime("%Y-%m-%dT%H:%M:%SZ")


@router.get(
    "/current",
    response_model=CostCurrentResponse,
    responses={500: {"model": ErrorResponse}},
)
async def get_current_cost():
    """Get current month's API usage and remaining budget.

    Aggregates from cost_log table where date >= first day of current month.
    """
    month_start = _get_current_month_start()
    period = datetime.now(timezone.utc).strftime("%Y-%m")

    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(cost_usd), 0.0) AS total_cost,
                COALESCE(SUM(input_tokens), 0) AS total_input,
                COALESCE(SUM(output_tokens), 0) AS total_output,
                COUNT(*) AS request_count
            FROM cost_log
            WHERE date >= ?
            """,
            (month_start,),
        ).fetchone()

        used_usd = round(row["total_cost"], 6)
        budget = settings.monthly_budget_usd
        remaining = round(max(budget - used_usd, 0.0), 6)
        usage_rate = round(used_usd / budget, 3) if budget > 0 else 0.0

        return CostCurrentResponse(
            period=period,
            budget_usd=budget,
            used_usd=used_usd,
            remaining_usd=remaining,
            usage_rate=usage_rate,
            request_count=row["request_count"],
            token_count=TokenCount(
                input=row["total_input"],
                output=row["total_output"],
            ),
            reset_at=_get_next_month_start(),
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "INTERNAL_ERROR",
                "message": "コスト情報の取得に失敗しました",
                "detail": {"reason": str(e)},
            },
        )
    finally:
        conn.close()


@router.get(
    "/history",
    response_model=CostHistoryResponse,
    responses={400: {"model": ErrorResponse}},
)
async def get_cost_history(days: int = Query(30, ge=1, le=90)):
    """Get daily API usage history for the last N days."""
    cutoff_date = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
        "%Y-%m-%d"
    )

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                date,
                SUM(cost_usd) AS used_usd,
                COUNT(*) AS request_count,
                SUM(input_tokens) AS input_tokens,
                SUM(output_tokens) AS output_tokens
            FROM cost_log
            WHERE date >= ?
            GROUP BY date
            ORDER BY date DESC
            """,
            (cutoff_date,),
        ).fetchall()

        history = [
            CostHistoryDay(
                date=row["date"],
                used_usd=round(row["used_usd"], 6),
                request_count=row["request_count"],
                token_count=TokenCount(
                    input=row["input_tokens"],
                    output=row["output_tokens"],
                ),
            )
            for row in rows
        ]

        return CostHistoryResponse(days=days, history=history)
    finally:
        conn.close()


@router.post(
    "/reset",
    response_model=CostResetResponse,
    responses={400: {"model": ErrorResponse}},
)
async def reset_cost(body: CostResetRequest):
    """Manually reset monthly cost tracking (for testing/debug).

    Deletes all cost_log entries for the current month.
    Requires confirm:true to prevent accidental resets.
    """
    if not body.confirm:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "INVALID_SETTINGS",
                "message": "リセットを実行するには confirm: true を指定してください",
                "detail": {},
            },
        )

    month_start = _get_current_month_start()
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = get_connection()
    try:
        conn.execute("DELETE FROM cost_log WHERE date >= ?", (month_start,))
        conn.commit()

        return CostResetResponse(
            reset=True,
            period_reset=period,
            reset_at=now,
        )
    finally:
        conn.close()
