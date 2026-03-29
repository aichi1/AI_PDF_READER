/**
 * PDFViewer — react-pdf based PDF viewer component.
 *
 * Features:
 * - PDF rendering with react-pdf Document/Page
 * - Page navigation (buttons + keyboard arrows)
 * - Zoom control (50%-200%, 10% increments)
 * - Table of contents dropdown (PDF outline)
 * - PDF.js worker configuration
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

// Configure PDF.js worker
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface OutlineItem {
  title: string;
  dest: string | unknown[] | null;
  items?: OutlineItem[];
  pageNumber?: number;
}

interface PDFViewerProps {
  /** URL or path to the PDF file to render. */
  pdfUrl: string | null;
  /** Current page (1-based), controlled externally. */
  currentPage: number;
  /** Total page count (set after document loads). */
  onPageCountChange?: (count: number) => void;
  /** Called when the user navigates to a different page. */
  onPageChange?: (page: number) => void;
  /** Current zoom level (50-200). */
  zoom: number;
  /** Called when zoom changes. */
  onZoomChange?: (zoom: number) => void;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

const PDFViewer: React.FC<PDFViewerProps> = ({
  pdfUrl,
  currentPage,
  onPageCountChange,
  onPageChange,
  zoom,
  onZoomChange,
}) => {
  const [numPages, setNumPages] = useState<number>(0);
  const [outline, setOutline] = useState<OutlineItem[]>([]);
  const [showOutline, setShowOutline] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const documentRef = useRef<any>(null);

  // --- Document loaded ---
  const onDocumentLoadSuccess = useCallback(
    (pdf: { numPages: number }) => {
      setNumPages(pdf.numPages);
      onPageCountChange?.(pdf.numPages);
      // Store ref for outline resolution
      documentRef.current = pdf;
      // Extract outline
      (pdf as any).getOutline?.().then((items: OutlineItem[] | null) => {
        if (items) {
          setOutline(items);
        }
      });
    },
    [onPageCountChange],
  );

  // --- Keyboard navigation ---
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Don't capture if user is typing in an input
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement
      ) {
        return;
      }
      if (e.key === "ArrowRight" || e.key === "ArrowDown") {
        e.preventDefault();
        if (currentPage < numPages) {
          onPageChange?.(currentPage + 1);
        }
      } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
        e.preventDefault();
        if (currentPage > 1) {
          onPageChange?.(currentPage - 1);
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [currentPage, numPages, onPageChange]);

  // --- Navigate to page from outline ---
  const handleOutlineClick = useCallback(
    async (item: OutlineItem) => {
      setShowOutline(false);
      if (item.pageNumber) {
        onPageChange?.(item.pageNumber);
        return;
      }
      // Resolve destination to page number via PDF.js
      if (item.dest && documentRef.current) {
        try {
          const pdf = documentRef.current;
          let destRef: unknown;
          if (typeof item.dest === "string") {
            destRef = await (pdf as any).getDestination(item.dest);
          } else {
            destRef = item.dest;
          }
          if (Array.isArray(destRef)) {
            const pageIndex = await (pdf as any).getPageIndex(destRef[0]);
            onPageChange?.(pageIndex + 1);
          }
        } catch {
          // Fallback: do nothing if we can't resolve
        }
      }
    },
    [onPageChange],
  );

  // --- Zoom helpers ---
  const handleZoomIn = () => {
    const next = Math.min(200, zoom + 10);
    onZoomChange?.(next);
  };
  const handleZoomOut = () => {
    const next = Math.max(50, zoom - 10);
    onZoomChange?.(next);
  };

  // --- Page input ---
  const [pageInput, setPageInput] = useState(String(currentPage));
  useEffect(() => {
    setPageInput(String(currentPage));
  }, [currentPage]);

  const handlePageInputSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const num = parseInt(pageInput, 10);
    if (!isNaN(num) && num >= 1 && num <= numPages) {
      onPageChange?.(num);
    } else {
      setPageInput(String(currentPage));
    }
  };

  if (!pdfUrl) {
    return (
      <div className="flex items-center justify-center h-full text-gray-400">
        PDFを選択してください
      </div>
    );
  }

  const scale = zoom / 100;

  return (
    <div className="flex flex-col h-full" ref={containerRef}>
      {/* PDF content area */}
      <div className="flex-1 overflow-auto flex justify-center bg-gray-100 p-4">
        <Document
          file={pdfUrl}
          onLoadSuccess={onDocumentLoadSuccess}
          loading={
            <div className="flex items-center justify-center h-full text-gray-500">
              PDF を読み込み中...
            </div>
          }
          error={
            <div className="flex items-center justify-center h-full text-red-500">
              PDF の読み込みに失敗しました
            </div>
          }
        >
          <Page
            pageNumber={currentPage}
            scale={scale}
            renderTextLayer={true}
            renderAnnotationLayer={true}
          />
        </Document>
      </div>

      {/* Controls bar */}
      <div className="flex items-center justify-between gap-4 px-4 py-2 bg-white border-t border-gray-200 text-sm">
        {/* Page navigation */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => onPageChange?.(Math.max(1, currentPage - 1))}
            disabled={currentPage <= 1}
            className="px-2 py-1 rounded border border-gray-300 disabled:opacity-40 hover:bg-gray-100"
            aria-label="前のページ"
          >
            &lt;
          </button>
          <form onSubmit={handlePageInputSubmit} className="flex items-center gap-1">
            <span>ページ:</span>
            <input
              type="text"
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value)}
              onBlur={handlePageInputSubmit}
              className="w-12 text-center border border-gray-300 rounded px-1 py-0.5"
              aria-label="ページ番号"
            />
            <span>/ {numPages}</span>
          </form>
          <button
            onClick={() => onPageChange?.(Math.min(numPages, currentPage + 1))}
            disabled={currentPage >= numPages}
            className="px-2 py-1 rounded border border-gray-300 disabled:opacity-40 hover:bg-gray-100"
            aria-label="次のページ"
          >
            &gt;
          </button>
        </div>

        {/* Zoom */}
        <div className="flex items-center gap-2">
          <span>ズーム:</span>
          <button
            onClick={handleZoomOut}
            disabled={zoom <= 50}
            className="px-2 py-1 rounded border border-gray-300 disabled:opacity-40 hover:bg-gray-100"
            aria-label="縮小"
          >
            -
          </button>
          <input
            type="range"
            min={50}
            max={200}
            step={10}
            value={zoom}
            onChange={(e) => onZoomChange?.(Number(e.target.value))}
            className="w-24"
            aria-label="ズームスライダー"
          />
          <button
            onClick={handleZoomIn}
            disabled={zoom >= 200}
            className="px-2 py-1 rounded border border-gray-300 disabled:opacity-40 hover:bg-gray-100"
            aria-label="拡大"
          >
            +
          </button>
          <span className="w-10 text-center">{zoom}%</span>
        </div>

        {/* Table of Contents dropdown */}
        <div className="relative">
          <button
            onClick={() => setShowOutline(!showOutline)}
            disabled={outline.length === 0}
            className="px-3 py-1 rounded border border-gray-300 disabled:opacity-40 hover:bg-gray-100"
          >
            目次 &#9660;
          </button>
          {showOutline && outline.length > 0 && (
            <div className="absolute bottom-full right-0 mb-1 w-72 max-h-64 overflow-y-auto bg-white border border-gray-300 rounded shadow-lg z-50">
              {outline.map((item, idx) => (
                <button
                  key={idx}
                  onClick={() => handleOutlineClick(item)}
                  className="block w-full text-left px-3 py-1.5 hover:bg-blue-50 text-sm truncate"
                >
                  {item.title}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default PDFViewer;
