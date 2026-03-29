/**
 * ErrorDialog — Overlay dialogs for error states.
 *
 * 3 error dialog types:
 * 1. Indexing failure — retry / delete / close
 * 2. API connection error — auto-retry x2, then show manual retry
 * 3. Budget limit reached — switch model / dismiss
 *
 * Uses React portal for overlay rendering.
 * Tailwind CSS v4
 */

import React, { useEffect, useState, useCallback } from "react";
import { createPortal } from "react-dom";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type ErrorType = "indexing_failure" | "api_connection" | "budget_limit";

interface ErrorDialogProps {
  type: ErrorType;
  isOpen: boolean;
  /** Additional context for the error */
  detail?: {
    filename?: string;
    errorMessage?: string;
    usedUsd?: number;
    limitUsd?: number;
  };
  onClose: () => void;
  onRetry?: () => void;
  onDelete?: () => void;
  onSwitchModel?: () => void;
}

// ---------------------------------------------------------------------------
// Auto-retry logic for API connection errors
// ---------------------------------------------------------------------------

const MAX_AUTO_RETRIES = 2;

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

const ErrorDialog: React.FC<ErrorDialogProps> = ({
  type,
  isOpen,
  detail = {},
  onClose,
  onRetry,
  onDelete,
  onSwitchModel,
}) => {
  const [autoRetryCount, setAutoRetryCount] = useState(0);
  const [isRetrying, setIsRetrying] = useState(false);

  // Auto-retry for API connection errors
  useEffect(() => {
    if (type !== "api_connection" || !isOpen) {
      setAutoRetryCount(0);
      return;
    }

    if (autoRetryCount < MAX_AUTO_RETRIES && onRetry) {
      setIsRetrying(true);
      const timer = setTimeout(() => {
        onRetry();
        setAutoRetryCount((c) => c + 1);
        setIsRetrying(false);
      }, 2000); // 2 second delay between retries

      return () => clearTimeout(timer);
    }
  }, [type, isOpen, autoRetryCount, onRetry]);

  const handleManualRetry = useCallback(() => {
    setAutoRetryCount(0);
    onRetry?.();
  }, [onRetry]);

  if (!isOpen) return null;

  // ---------------------------------------------------------------------------
  // Dialog content per type
  // ---------------------------------------------------------------------------

  let title: string;
  let icon: string;
  let content: React.ReactNode;
  let actions: React.ReactNode;

  switch (type) {
    case "indexing_failure":
      title = "インデックス化に失敗しました";
      icon = "\u26A0\uFE0F";
      content = (
        <div className="space-y-2 text-sm text-gray-600">
          {detail.filename && (
            <p>ファイル: <span className="font-medium">{detail.filename}</span></p>
          )}
          <p>エラー: {detail.errorMessage || "PDFのテキスト抽出に失敗しました"}</p>
          <p className="text-xs text-gray-400">（スキャンPDFや画像PDFは非対応です）</p>
        </div>
      );
      actions = (
        <>
          {onRetry && (
            <button
              onClick={onRetry}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              再試行
            </button>
          )}
          {onDelete && (
            <button
              onClick={onDelete}
              className="rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-600 hover:bg-red-50"
            >
              PDFを削除
            </button>
          )}
          <button
            onClick={onClose}
            className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50"
          >
            閉じる
          </button>
        </>
      );
      break;

    case "api_connection":
      title = "回答の生成に失敗しました";
      icon = "\u26A0\uFE0F";
      content = (
        <div className="space-y-2 text-sm text-gray-600">
          <p>エラー: {detail.errorMessage || "OpenAI APIに接続できません"}</p>
          <p className="text-xs text-gray-400">（ネットワーク接続またはAPIキーを確認してください）</p>
          {isRetrying && (
            <p className="flex items-center gap-2 text-xs text-blue-600">
              <span className="inline-block w-3 h-3 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
              再接続中... ({autoRetryCount + 1}/{MAX_AUTO_RETRIES})
            </p>
          )}
          {autoRetryCount >= MAX_AUTO_RETRIES && !isRetrying && (
            <p className="text-xs text-red-500">
              自動リトライに失敗しました（{MAX_AUTO_RETRIES}回試行済み）
            </p>
          )}
        </div>
      );
      actions = (
        <>
          {onRetry && (
            <button
              onClick={handleManualRetry}
              disabled={isRetrying}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              再送信
            </button>
          )}
          <button
            onClick={onClose}
            className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50"
          >
            閉じる
          </button>
        </>
      );
      break;

    case "budget_limit":
      title = `今月の予算上限 ($${(detail.limitUsd ?? 20).toFixed(2)}) に達しました`;
      icon = "\uD83D\uDEAB";
      content = (
        <div className="space-y-3 text-sm text-gray-600">
          <p>以下のいずれかで引き続き利用できます:</p>
          <ol className="list-decimal list-inside space-y-2">
            <li>
              モデルを <span className="font-medium">gpt-4o-mini</span> に切り替える（コスト約1/20）
            </li>
            <li>来月まで待つ（月初にリセット）</li>
          </ol>
          <p className="text-xs text-gray-400">
            ※ PDFの閲覧・しおり機能は引き続き利用できます。
          </p>
        </div>
      );
      actions = (
        <>
          {onSwitchModel && (
            <button
              onClick={onSwitchModel}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              gpt-4o-miniに切り替える
            </button>
          )}
          <button
            onClick={onClose}
            className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50"
          >
            閉じる
          </button>
        </>
      );
      break;
  }

  // ---------------------------------------------------------------------------
  // Portal overlay
  // ---------------------------------------------------------------------------

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="error-dialog-title"
    >
      <div
        className="bg-white rounded-xl shadow-xl max-w-md w-full mx-4 overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-gray-200">
          <h2
            id="error-dialog-title"
            className="text-base font-semibold text-gray-900 flex items-center gap-2"
          >
            <span>{icon}</span>
            <span>{title}</span>
          </h2>
        </div>

        {/* Body */}
        <div className="px-6 py-4">{content}</div>

        {/* Actions */}
        <div className="px-6 py-4 border-t border-gray-100 flex justify-end gap-3">
          {actions}
        </div>
      </div>
    </div>,
    document.body
  );
};

export default ErrorDialog;
