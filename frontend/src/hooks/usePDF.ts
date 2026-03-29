/**
 * usePDF — React hook for PDF state management.
 *
 * Manages the PDF library list, currently selected PDF,
 * current page, zoom level, and provides actions for
 * upload / delete / navigation.
 */

import { useCallback, useEffect, useState } from "react";
import {
  fetchPdfs,
  uploadPdf,
  deletePdf,
  fetchPdfInfo,
  type PDFInfo,
  type PDFUploadResponse,
} from "../api/client";

export interface UsePDFState {
  /** List of PDFs in the library. */
  pdfs: PDFInfo[];
  /** Currently selected PDF (null if none). */
  selectedPdf: PDFInfo | null;
  /** Current page number (1-based). */
  currentPage: number;
  /** Zoom level as a percentage (50-200). */
  zoom: number;
  /** Whether the library list is loading. */
  loading: boolean;
  /** Last error message, if any. */
  error: string | null;
}

export interface UsePDFActions {
  /** Refresh the PDF library list from the server. */
  refreshList: () => Promise<void>;
  /** Upload a new PDF file. */
  upload: (file: File, title?: string) => Promise<PDFUploadResponse>;
  /** Delete a PDF by id. */
  remove: (pdfId: string) => Promise<void>;
  /** Select a PDF to view. */
  select: (pdfId: string) => Promise<void>;
  /** Navigate to a specific page. */
  goToPage: (page: number) => void;
  /** Go to the next page. */
  nextPage: () => void;
  /** Go to the previous page. */
  prevPage: () => void;
  /** Set zoom level (clamped to 50-200, 10% increments). */
  setZoom: (zoom: number) => void;
  /** Increase zoom by 10%. */
  zoomIn: () => void;
  /** Decrease zoom by 10%. */
  zoomOut: () => void;
}

export type UsePDFReturn = UsePDFState & UsePDFActions;

export function usePDF(): UsePDFReturn {
  const [pdfs, setPdfs] = useState<PDFInfo[]>([]);
  const [selectedPdf, setSelectedPdf] = useState<PDFInfo | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [zoom, setZoomState] = useState(100);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // --- Library list ---

  const refreshList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchPdfs(100, 0);
      setPdfs(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF一覧の取得に失敗しました");
    } finally {
      setLoading(false);
    }
  }, []);

  // Load list on mount
  useEffect(() => {
    void refreshList();
  }, [refreshList]);

  // --- Upload ---

  const upload = useCallback(
    async (file: File, title?: string): Promise<PDFUploadResponse> => {
      setError(null);
      try {
        const res = await uploadPdf(file, title);
        await refreshList();
        return res;
      } catch (err) {
        const msg = err instanceof Error ? err.message : "アップロードに失敗しました";
        setError(msg);
        throw err;
      }
    },
    [refreshList],
  );

  // --- Delete ---

  const remove = useCallback(
    async (pdfId: string) => {
      setError(null);
      try {
        await deletePdf(pdfId);
        if (selectedPdf?.pdf_id === pdfId) {
          setSelectedPdf(null);
          setCurrentPage(1);
        }
        await refreshList();
      } catch (err) {
        setError(err instanceof Error ? err.message : "削除に失敗しました");
      }
    },
    [refreshList, selectedPdf],
  );

  // --- Select ---

  const select = useCallback(async (pdfId: string) => {
    setError(null);
    try {
      const info = await fetchPdfInfo(pdfId);
      setSelectedPdf(info);
      setCurrentPage(1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF情報の取得に失敗しました");
    }
  }, []);

  // --- Page navigation ---

  const goToPage = useCallback(
    (page: number) => {
      if (!selectedPdf) return;
      const clamped = Math.max(1, Math.min(page, selectedPdf.page_count));
      setCurrentPage(clamped);
    },
    [selectedPdf],
  );

  const nextPage = useCallback(() => {
    goToPage(currentPage + 1);
  }, [currentPage, goToPage]);

  const prevPage = useCallback(() => {
    goToPage(currentPage - 1);
  }, [currentPage, goToPage]);

  // --- Zoom ---

  const clampZoom = (value: number) =>
    Math.max(50, Math.min(200, Math.round(value / 10) * 10));

  const setZoom = useCallback((value: number) => {
    setZoomState(clampZoom(value));
  }, []);

  const zoomIn = useCallback(() => {
    setZoomState((prev) => clampZoom(prev + 10));
  }, []);

  const zoomOut = useCallback(() => {
    setZoomState((prev) => clampZoom(prev - 10));
  }, []);

  return {
    pdfs,
    selectedPdf,
    currentPage,
    zoom,
    loading,
    error,
    refreshList,
    upload,
    remove,
    select,
    goToPage,
    nextPage,
    prevPage,
    setZoom,
    zoomIn,
    zoomOut,
  };
}
