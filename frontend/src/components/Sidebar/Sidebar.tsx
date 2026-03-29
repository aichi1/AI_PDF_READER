/**
 * Sidebar — PDF library list, upload area, and table-of-contents navigation.
 *
 * Features:
 * - PDF library list (title, page count, last viewed)
 * - Upload area (drag & drop + file select button)
 * - Delete button per PDF
 * - Table of contents navigation
 */

import React, { useCallback, useRef, useState } from "react";
import type { PDFInfo } from "../../api/client";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface SidebarProps {
  /** List of PDFs in the library. */
  pdfs: PDFInfo[];
  /** Currently selected PDF id. */
  selectedPdfId: string | null;
  /** Whether the list is loading. */
  loading: boolean;
  /** Called when a PDF is selected. */
  onSelect: (pdfId: string) => void;
  /** Called when a file is uploaded (File object). */
  onUpload: (file: File) => void;
  /** Called when a PDF should be deleted. */
  onDelete: (pdfId: string) => void;
  /** Table of contents items for the currently viewed PDF. */
  tocItems?: { level: number; title: string; pageNum: number }[];
  /** Called when a TOC entry is clicked. */
  onTocClick?: (pageNum: number) => void;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

const Sidebar: React.FC<SidebarProps> = ({
  pdfs,
  selectedPdfId,
  loading,
  onSelect,
  onUpload,
  onDelete,
  tocItems = [],
  onTocClick,
}) => {
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // --- File handling ---
  const handleFiles = useCallback(
    (files: FileList | null) => {
      if (!files || files.length === 0) return;
      const file = files[0];
      if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
        alert("PDFファイルを選択してください");
        return;
      }
      onUpload(file);
    },
    [onUpload],
  );

  // --- Drag & drop ---
  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    handleFiles(e.dataTransfer.files);
  };

  // --- File select ---
  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    handleFiles(e.target.files);
    // Reset so same file can be re-selected
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  // --- Delete confirmation ---
  const handleDelete = (e: React.MouseEvent, pdfId: string, filename: string) => {
    e.stopPropagation();
    if (window.confirm(`「${filename}」を削除しますか？`)) {
      onDelete(pdfId);
    }
  };

  // --- Format date ---
  const formatDate = (iso: string) => {
    try {
      const d = new Date(iso);
      return d.toLocaleDateString("ja-JP", {
        month: "short",
        day: "numeric",
      });
    } catch {
      return iso;
    }
  };

  // --- Index status badge ---
  const statusBadge = (status: string) => {
    switch (status) {
      case "done":
        return <span className="text-xs text-green-600">完了</span>;
      case "in_progress":
        return <span className="text-xs text-yellow-600">処理中...</span>;
      case "failed":
        return <span className="text-xs text-red-600">失敗</span>;
      default:
        return <span className="text-xs text-gray-400">待機中</span>;
    }
  };

  return (
    <aside className="flex flex-col h-full bg-white border-r border-gray-200 w-full">
      {/* Upload area */}
      <div
        className={`p-3 border-b border-gray-200 ${
          isDragging ? "bg-blue-50 border-blue-300" : ""
        }`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <div
          className={`flex flex-col items-center justify-center gap-2 p-4 border-2 border-dashed rounded-lg cursor-pointer transition-colors ${
            isDragging
              ? "border-blue-400 bg-blue-100"
              : "border-gray-300 hover:border-gray-400 hover:bg-gray-50"
          }`}
          onClick={() => fileInputRef.current?.click()}
        >
          <svg
            className="w-8 h-8 text-gray-400"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
            />
          </svg>
          <p className="text-sm text-gray-500">
            PDFをドラッグ&ドロップ
          </p>
          <button className="text-xs text-blue-600 hover:underline">
            またはファイルを選択
          </button>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          onChange={handleFileSelect}
          className="hidden"
        />
      </div>

      {/* Library list */}
      <div className="flex-1 overflow-y-auto">
        <div className="px-3 py-2">
          <h2 className="text-xs font-semibold text-gray-500 uppercase tracking-wider">
            ライブラリ
          </h2>
        </div>

        {loading && (
          <div className="px-3 py-4 text-sm text-gray-400 text-center">
            読み込み中...
          </div>
        )}

        {!loading && pdfs.length === 0 && (
          <div className="px-3 py-4 text-sm text-gray-400 text-center">
            PDFをアップロードしてください
          </div>
        )}

        {pdfs.map((pdf) => (
          <div
            key={pdf.pdf_id}
            onClick={() => onSelect(pdf.pdf_id)}
            className={`flex items-start gap-2 px-3 py-2 cursor-pointer border-l-3 transition-colors ${
              selectedPdfId === pdf.pdf_id
                ? "bg-blue-50 border-l-blue-500"
                : "border-l-transparent hover:bg-gray-50"
            }`}
          >
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-gray-800 truncate">
                {pdf.title || pdf.filename}
              </p>
              <div className="flex items-center gap-2 mt-0.5">
                <span className="text-xs text-gray-400">
                  {pdf.page_count}ページ
                </span>
                <span className="text-xs text-gray-400">
                  {formatDate(pdf.created_at)}
                </span>
                {statusBadge(pdf.index_status)}
              </div>
            </div>
            <button
              onClick={(e) => handleDelete(e, pdf.pdf_id, pdf.title || pdf.filename)}
              className="p-1 text-gray-400 hover:text-red-500 rounded hover:bg-red-50 transition-colors shrink-0"
              aria-label={`${pdf.title || pdf.filename}を削除`}
              title="削除"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"
                />
              </svg>
            </button>
          </div>
        ))}
      </div>

      {/* Table of Contents section */}
      {tocItems.length > 0 && (
        <div className="border-t border-gray-200 max-h-48 overflow-y-auto">
          <div className="px-3 py-2">
            <h2 className="text-xs font-semibold text-gray-500 uppercase tracking-wider">
              目次
            </h2>
          </div>
          {tocItems.map((item, idx) => (
            <button
              key={idx}
              onClick={() => onTocClick?.(item.pageNum)}
              className="block w-full text-left px-3 py-1.5 text-sm text-gray-700 hover:bg-blue-50 truncate"
              style={{ paddingLeft: `${0.75 + (item.level - 1) * 0.75}rem` }}
            >
              {item.title}
              <span className="ml-1 text-xs text-gray-400">p.{item.pageNum}</span>
            </button>
          ))}
        </div>
      )}
    </aside>
  );
};

export default Sidebar;
