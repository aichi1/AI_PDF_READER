/**
 * App.tsx — Main application layout with all components integrated.
 *
 * Layout:
 * - Header: AI PDF Reader title + ModelSelector + CostMonitor
 * - 3-panel body: Sidebar (Library + Bookmarks) | PDFViewer | ChatPanel
 * - ErrorDialog overlay (portal)
 * - Status bar footer
 */

import { useState, useEffect, useCallback } from "react";
import CostMonitor from "./components/CostMonitor/CostMonitor";
import ModelSelector from "./components/ModelSelector/ModelSelector";
import Sidebar from "./components/Sidebar/Sidebar";
import { BookmarkSection } from "./components/Sidebar";
import PDFViewer from "./components/PDFViewer/PDFViewer";
import ChatPanel from "./components/ChatPanel/ChatPanel";
import ErrorDialog, { ErrorType } from "./components/ErrorDialog/ErrorDialog";
import { fetchPdfs, uploadPdf, deletePdf, PDFInfo } from "./api/client";

// ---------------------------------------------------------------------------
// App component
// ---------------------------------------------------------------------------

function App() {
  // Health
  const [health, setHealth] = useState<{ status: string } | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  // PDF state
  const [pdfList, setPdfList] = useState<PDFInfo[]>([]);
  const [pdfLoading, setPdfLoading] = useState(true);
  const [selectedPdfId, setSelectedPdfId] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [zoom, setZoom] = useState(100);

  // Cost refresh trigger (incremented after each chat response)
  const [costRefreshTrigger, setCostRefreshTrigger] = useState(0);

  // Model state
  const [currentModel, setCurrentModel] = useState("gpt-4o-mini");

  // Error dialog state
  const [errorDialog, setErrorDialog] = useState<{
    type: ErrorType;
    isOpen: boolean;
    detail?: Record<string, any>;
  }>({ type: "api_connection", isOpen: false });

  // Budget limit state
  const [budgetLimitReached, setBudgetLimitReached] = useState(false);

  // ---------------------------------------------------------------------------
  // Health check
  // ---------------------------------------------------------------------------

  useEffect(() => {
    fetch("/api/health")
      .then((res) => res.json())
      .then((data) => setHealth(data))
      .catch((err: Error) => setHealthError(err.message));
  }, []);

  // ---------------------------------------------------------------------------
  // Load PDF list
  // ---------------------------------------------------------------------------

  const loadPdfList = useCallback(async () => {
    setPdfLoading(true);
    try {
      const data = await fetchPdfs(50, 0);
      setPdfList(data.items || []);
    } catch {
      // Silently fail
    } finally {
      setPdfLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPdfList();
  }, [loadPdfList]);

  // ---------------------------------------------------------------------------
  // Handlers
  // ---------------------------------------------------------------------------

  const handlePdfSelect = useCallback((pdfId: string) => {
    setSelectedPdfId(pdfId);
    setCurrentPage(1);
  }, []);

  const handleUpload = useCallback(async (file: File) => {
    try {
      await uploadPdf(file);
      await loadPdfList();
    } catch (err: any) {
      setErrorDialog({
        type: "indexing_failure",
        isOpen: true,
        detail: { message: err.message || "アップロードに失敗しました" },
      });
    }
  }, [loadPdfList]);

  const handleDelete = useCallback(async (pdfId: string) => {
    try {
      await deletePdf(pdfId);
      if (selectedPdfId === pdfId) {
        setSelectedPdfId(null);
      }
      await loadPdfList();
    } catch {
      // Silently fail
    }
  }, [selectedPdfId, loadPdfList]);

  const handleBookmarkAutoResume = useCallback((page: number) => {
    setCurrentPage(page);
  }, []);

  const handleNavigateToPage = useCallback((page: number) => {
    setCurrentPage(page);
  }, []);

  const handleChatComplete = useCallback(() => {
    setCostRefreshTrigger((prev) => prev + 1);
  }, []);

  const handleBudgetLimitReached = useCallback(() => {
    setBudgetLimitReached(true);
    setErrorDialog({
      type: "budget_limit",
      isOpen: true,
      detail: { limitUsd: 20, usedUsd: 20 },
    });
  }, []);

  const handleModelChange = useCallback((model: string) => {
    setCurrentModel(model);
  }, []);

  const handleSwitchToMini = useCallback(async () => {
    try {
      await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model: "gpt-4o-mini" }),
      });
      setCurrentModel("gpt-4o-mini");
      setBudgetLimitReached(false);
      setErrorDialog((prev) => ({ ...prev, isOpen: false }));
    } catch {
      // Silently fail
    }
  }, []);

  const handleCloseError = useCallback(() => {
    setErrorDialog((prev) => ({ ...prev, isOpen: false }));
  }, []);

  // ---------------------------------------------------------------------------
  // Derived state
  // ---------------------------------------------------------------------------

  const selectedPdf = pdfList.find((p) => p.pdf_id === selectedPdfId);
  // Build PDF URL for the viewer (served by backend)
  const pdfUrl = selectedPdfId
    ? `/api/pdfs/${selectedPdfId}/file`
    : null;

  return (
    <div className="h-screen bg-gray-50 flex flex-col">
      {/* ================================================================= */}
      {/* Header                                                            */}
      {/* ================================================================= */}
      <header className="flex-shrink-0 bg-white border-b border-gray-200 px-6 py-3 flex items-center justify-between">
        <h1 className="text-xl font-bold text-gray-900">AI PDF Reader</h1>
        <div className="flex items-center gap-6">
          <ModelSelector onModelChange={handleModelChange} />
          <CostMonitor
            refreshTrigger={costRefreshTrigger}
            onBudgetLimitReached={handleBudgetLimitReached}
          />
        </div>
      </header>

      {/* ================================================================= */}
      {/* Main 3-panel layout                                               */}
      {/* ================================================================= */}
      <div className="flex flex-1 overflow-hidden">
        {/* ----- Sidebar (20%) ----- */}
        <div className="w-64 min-w-[240px] flex flex-col overflow-hidden">
          <div className="flex-1 overflow-y-auto">
            <Sidebar
              pdfs={pdfList}
              selectedPdfId={selectedPdfId}
              loading={pdfLoading}
              onSelect={handlePdfSelect}
              onUpload={handleUpload}
              onDelete={handleDelete}
            />
          </div>
          {/* Bookmark section */}
          {selectedPdfId && (
            <div className="border-t border-gray-200 p-3 bg-white">
              <BookmarkSection
                pdfId={selectedPdfId}
                currentPage={currentPage}
                onNavigateToPage={handleNavigateToPage}
                onAutoResume={handleBookmarkAutoResume}
              />
            </div>
          )}
        </div>

        {/* ----- PDF Viewer Area (50%) ----- */}
        <main className="flex-1 min-w-[480px] overflow-hidden">
          <PDFViewer
            pdfUrl={pdfUrl}
            currentPage={currentPage}
            onPageChange={setCurrentPage}
            onPageCountChange={() => {}}
            zoom={zoom}
            onZoomChange={setZoom}
          />
        </main>

        {/* ----- Chat Panel (30%) ----- */}
        <aside className="w-96 min-w-[320px] border-l border-gray-200 overflow-hidden">
          {selectedPdfId ? (
            <ChatPanel
              pdfId={selectedPdfId}
              currentPage={currentPage}
            />
          ) : (
            <div className="flex items-center justify-center h-full text-sm text-gray-400">
              PDFを選択してチャットを開始
            </div>
          )}
        </aside>
      </div>

      {/* ================================================================= */}
      {/* Status Bar                                                        */}
      {/* ================================================================= */}
      <footer className="flex-shrink-0 bg-gray-800 text-gray-300 text-xs px-4 py-1 flex justify-between">
        <span>
          API:{" "}
          {health ? (
            <span className="text-green-400">Connected</span>
          ) : healthError ? (
            <span className="text-red-400">Error: {healthError}</span>
          ) : (
            <span className="text-yellow-400">Connecting...</span>
          )}
        </span>
        <span>
          Model: {currentModel} | Budget: $20.00
        </span>
      </footer>

      {/* Error Dialog Overlay */}
      <ErrorDialog
        type={errorDialog.type}
        isOpen={errorDialog.isOpen}
        detail={errorDialog.detail}
        onClose={handleCloseError}
        onRetry={() => {
          setErrorDialog((prev) => ({ ...prev, isOpen: false }));
        }}
        onSwitchModel={handleSwitchToMini}
      />
    </div>
  );
}

export default App;
