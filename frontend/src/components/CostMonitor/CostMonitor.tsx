/**
 * CostMonitor — Header bar showing monthly API cost usage with progress bar.
 *
 * Displays: "コスト: $X.XX / $20.00 [progress bar] XX%使用"
 *
 * 3 visual states:
 * - Normal (gray):   0-79%
 * - Warning (yellow): 80-99%
 * - Limit (red):      100%
 *
 * Auto-refreshes:
 * - Every 30 seconds via polling
 * - After each chat response (via onChatComplete callback)
 *
 * Tailwind CSS v4
 */

import React, { useState, useEffect, useCallback } from "react";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface CostData {
  period: string;
  budget_usd: number;
  used_usd: number;
  remaining_usd: number;
  usage_rate: number;
  request_count: number;
}

interface CostMonitorProps {
  apiBaseUrl?: string;
  /** Increment to trigger a refresh (e.g., after chat response) */
  refreshTrigger?: number;
  /** Callback when budget limit is reached */
  onBudgetLimitReached?: () => void;
  className?: string;
}

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const POLL_INTERVAL_MS = 30_000; // 30 seconds

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

const CostMonitor: React.FC<CostMonitorProps> = ({
  apiBaseUrl = "",
  refreshTrigger = 0,
  onBudgetLimitReached,
  className = "",
}) => {
  const [costData, setCostData] = useState<CostData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fetchCost = useCallback(async () => {
    try {
      const resp = await fetch(`${apiBaseUrl}/api/cost/current`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data: CostData = await resp.json();
      setCostData(data);
      setError(null);

      // Notify parent if budget limit reached
      if (data.usage_rate >= 1.0 && onBudgetLimitReached) {
        onBudgetLimitReached();
      }
    } catch (e: any) {
      setError(e.message || "コスト情報の取得に失敗しました");
    }
  }, [apiBaseUrl, onBudgetLimitReached]);

  // Initial fetch + polling
  useEffect(() => {
    fetchCost();
    const interval = setInterval(fetchCost, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [fetchCost]);

  // Refresh on trigger change (after chat responses)
  useEffect(() => {
    if (refreshTrigger > 0) {
      fetchCost();
    }
  }, [refreshTrigger, fetchCost]);

  // ---------------------------------------------------------------------------
  // Render helpers
  // ---------------------------------------------------------------------------

  const usagePercent = costData
    ? Math.min(Math.round(costData.usage_rate * 100), 100)
    : 0;

  const getStateColor = () => {
    if (usagePercent >= 100) return { bar: "bg-red-500", text: "text-red-600", label: "上限到達" };
    if (usagePercent >= 80) return { bar: "bg-yellow-500", text: "text-yellow-600", label: `${usagePercent}%使用` };
    return { bar: "bg-gray-500", text: "text-gray-600", label: `${usagePercent}%使用` };
  };

  const state = getStateColor();

  if (error) {
    return (
      <div className={`flex items-center gap-2 text-xs text-red-500 ${className}`}>
        <span>コスト: 取得エラー</span>
      </div>
    );
  }

  if (!costData) {
    return (
      <div className={`flex items-center gap-2 text-xs text-gray-400 ${className}`}>
        <span>コスト: 読み込み中...</span>
      </div>
    );
  }

  return (
    <div className={`flex items-center gap-3 text-xs ${className}`}>
      {/* Cost text */}
      <span className={`font-medium ${state.text}`}>
        コスト: ${costData.used_usd.toFixed(2)} / ${costData.budget_usd.toFixed(2)}
      </span>

      {/* Progress bar */}
      <div className="w-24 h-2 bg-gray-200 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-300 ${state.bar}`}
          style={{ width: `${usagePercent}%` }}
        />
      </div>

      {/* Usage label */}
      <span className={`font-medium ${state.text}`}>
        {state.label}
        {usagePercent >= 80 && usagePercent < 100 && " \u26A0\uFE0F"}
        {usagePercent >= 100 && " \uD83D\uDEAB"}
      </span>
    </div>
  );
};

export default CostMonitor;
