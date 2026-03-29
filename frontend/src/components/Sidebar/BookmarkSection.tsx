/**
 * BookmarkSection — Sidebar section for bookmark management.
 *
 * Features:
 * - Bookmark list (most recent first, click to jump to page)
 * - "Add bookmark" button (saves current page)
 * - Delete button per bookmark
 * - Auto-resume from bookmark when opening PDF
 *
 * Note: The current API stores a single bookmark per PDF (latest wins).
 * The UI displays the single bookmark but is designed to accommodate
 * a potential future multi-bookmark API extension.
 *
 * Tailwind CSS v4
 */

import React, { useState, useEffect, useCallback } from "react";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface Bookmark {
  pdf_id: string;
  page_num: number | null;
  note: string | null;
  updated_at: string | null;
}

interface BookmarkSectionProps {
  pdfId: string | null;
  currentPage: number;
  apiBaseUrl?: string;
  /** Called when user clicks a bookmark to jump to that page */
  onNavigateToPage?: (page: number) => void;
  /** Called after initial load if a bookmark exists (for auto-resume) */
  onAutoResume?: (page: number) => void;
  className?: string;
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatRelativeTime(dateStr: string): string {
  const date = new Date(dateStr);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));

  if (diffDays === 0) {
    return `今日 ${date.toLocaleTimeString("ja-JP", { hour: "2-digit", minute: "2-digit" })}`;
  }
  if (diffDays === 1) return "昨日";
  if (diffDays < 7) return `${diffDays}日前`;
  return date.toLocaleDateString("ja-JP");
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

const BookmarkSection: React.FC<BookmarkSectionProps> = ({
  pdfId,
  currentPage,
  apiBaseUrl = "",
  onNavigateToPage,
  onAutoResume,
  className = "",
}) => {
  const [bookmark, setBookmark] = useState<Bookmark | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [noteInput, setNoteInput] = useState("");
  const [showNoteInput, setShowNoteInput] = useState(false);
  const [hasAutoResumed, setHasAutoResumed] = useState(false);

  // Fetch bookmark on PDF change
  const fetchBookmark = useCallback(async () => {
    if (!pdfId) {
      setBookmark(null);
      return;
    }
    try {
      const resp = await fetch(`${apiBaseUrl}/api/bookmarks/${pdfId}`);
      if (resp.ok) {
        const data: Bookmark = await resp.json();
        setBookmark(data);

        // Auto-resume: navigate to bookmarked page on first load
        if (data.page_num && !hasAutoResumed && onAutoResume) {
          onAutoResume(data.page_num);
          setHasAutoResumed(true);
        }
      }
    } catch {
      // Silently fail — bookmark is non-critical
    }
  }, [pdfId, apiBaseUrl, hasAutoResumed, onAutoResume]);

  useEffect(() => {
    setHasAutoResumed(false);
    fetchBookmark();
  }, [pdfId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Add/update bookmark
  const handleAddBookmark = useCallback(async () => {
    if (!pdfId) return;
    setIsSaving(true);
    try {
      const resp = await fetch(`${apiBaseUrl}/api/bookmarks/${pdfId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          page_num: currentPage,
          note: noteInput.trim() || null,
        }),
      });
      if (resp.ok) {
        const data: Bookmark = await resp.json();
        setBookmark(data);
        setNoteInput("");
        setShowNoteInput(false);
      }
    } catch {
      // Silently fail
    } finally {
      setIsSaving(false);
    }
  }, [pdfId, currentPage, noteInput, apiBaseUrl]);

  // Delete bookmark
  const handleDeleteBookmark = useCallback(async () => {
    if (!pdfId) return;
    try {
      const resp = await fetch(`${apiBaseUrl}/api/bookmarks/${pdfId}`, {
        method: "DELETE",
      });
      if (resp.ok || resp.status === 404) {
        setBookmark(null);
      }
    } catch {
      // Silently fail
    }
  }, [pdfId, apiBaseUrl]);

  // Navigate to bookmarked page
  const handleNavigate = useCallback(() => {
    if (bookmark?.page_num && onNavigateToPage) {
      onNavigateToPage(bookmark.page_num);
    }
  }, [bookmark, onNavigateToPage]);

  if (!pdfId) {
    return null;
  }

  return (
    <div className={`${className}`}>
      <h3 className="text-sm font-semibold text-gray-700 mb-2 flex items-center gap-1">
        <span>Bookmark</span>
      </h3>

      <div className="border-t border-gray-200 pt-2">
        {/* Bookmark entry */}
        {bookmark?.page_num ? (
          <div className="flex items-center justify-between py-1 px-2 rounded hover:bg-gray-100 group">
            <button
              onClick={handleNavigate}
              className="flex-1 text-left text-sm text-gray-700 hover:text-blue-600"
              title={`ページ${bookmark.page_num}にジャンプ`}
            >
              <span className="font-medium">p.{bookmark.page_num}</span>
              {bookmark.updated_at && (
                <span className="ml-2 text-xs text-gray-400">
                  {formatRelativeTime(bookmark.updated_at)}
                </span>
              )}
              {bookmark.note && (
                <span className="block text-xs text-gray-500 truncate max-w-[160px]">
                  {bookmark.note}
                </span>
              )}
            </button>
            <button
              onClick={handleDeleteBookmark}
              className="text-xs text-gray-400 hover:text-red-500 opacity-0 group-hover:opacity-100 transition-opacity ml-2"
              title="しおりを削除"
              aria-label="しおりを削除"
            >
              x
            </button>
          </div>
        ) : (
          <p className="text-xs text-gray-400 py-1 px-2">しおりなし</p>
        )}

        {/* Note input (toggle) */}
        {showNoteInput && (
          <div className="mt-2 px-2">
            <input
              type="text"
              value={noteInput}
              onChange={(e) => setNoteInput(e.target.value)}
              placeholder="メモ（省略可）"
              maxLength={100}
              className="w-full border border-gray-300 rounded px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </div>
        )}

        {/* Add bookmark button */}
        <button
          onClick={showNoteInput ? handleAddBookmark : () => setShowNoteInput(true)}
          disabled={isSaving}
          className="mt-2 w-full text-xs text-blue-600 hover:text-blue-800 border border-blue-300 hover:border-blue-500 rounded py-1.5 px-2 transition-colors disabled:opacity-50"
        >
          {isSaving
            ? "保存中..."
            : showNoteInput
              ? `p.${currentPage} をしおりに保存`
              : `現在のページ (p.${currentPage}) をしおりに追加 +`}
        </button>

        {showNoteInput && (
          <button
            onClick={() => {
              setShowNoteInput(false);
              setNoteInput("");
            }}
            className="mt-1 w-full text-xs text-gray-400 hover:text-gray-600"
          >
            キャンセル
          </button>
        )}
      </div>
    </div>
  );
};

export default BookmarkSection;
