/**
 * API client for AI PDF Reader backend.
 *
 * Wraps fetch calls with error handling and base URL configuration.
 */

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

// ---------------------------------------------------------------------------
// Generic helpers
// ---------------------------------------------------------------------------

export interface ApiError {
  error: string;
  message: string;
  detail: Record<string, unknown>;
}

class ApiRequestError extends Error {
  status: number;
  body: ApiError;
  constructor(status: number, body: ApiError) {
    super(body.message);
    this.name = "ApiRequestError";
    this.status = status;
    this.body = body;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const url = `${BASE_URL}${path}`;
  const res = await fetch(url, {
    ...options,
    headers: {
      ...(options.headers ?? {}),
    },
  });

  if (!res.ok) {
    let body: ApiError;
    try {
      const raw = await res.json();
      // FastAPI HTTPException wraps detail
      body = raw.detail ?? raw;
    } catch {
      body = {
        error: "INTERNAL_ERROR",
        message: res.statusText,
        detail: {},
      };
    }
    throw new ApiRequestError(res.status, body);
  }

  return (await res.json()) as T;
}

// ---------------------------------------------------------------------------
// Type definitions (mirrors backend schemas)
// ---------------------------------------------------------------------------

export interface PDFUploadResponse {
  pdf_id: string;
  title: string | null;
  filename: string;
  page_count: number;
  file_size_bytes: number;
  indexed: boolean;
  index_status: string;
  created_at: string;
}

export interface PDFInfo {
  pdf_id: string;
  title: string | null;
  filename: string;
  page_count: number;
  file_size_bytes: number;
  indexed: boolean;
  index_status: string;
  created_at: string;
  indexed_at?: string | null;
  index_chunk_count?: number | null;
}

export interface PDFListResponse {
  total: number;
  limit: number;
  offset: number;
  items: PDFInfo[];
}

export interface PDFDeleteResponse {
  pdf_id: string;
  deleted: boolean;
  deleted_chunks: number;
}

export interface PDFPageTextResponse {
  pdf_id: string;
  page_num: number;
  total_pages: number;
  text: string;
  char_count: number;
}

// ---------------------------------------------------------------------------
// PDF API functions
// ---------------------------------------------------------------------------

/**
 * Fetch the list of PDFs from the library.
 */
export async function fetchPdfs(
  limit = 20,
  offset = 0,
  indexedOnly = false,
): Promise<PDFListResponse> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
    indexed_only: String(indexedOnly),
  });
  return request<PDFListResponse>(`/api/pdfs?${params}`);
}

/**
 * Upload a PDF file. Returns immediately with 202; indexing happens in
 * the background.
 */
export async function uploadPdf(
  file: File,
  title?: string,
): Promise<PDFUploadResponse> {
  const formData = new FormData();
  formData.append("file", file);
  if (title) {
    formData.append("title", title);
  }
  return request<PDFUploadResponse>("/api/pdfs/upload", {
    method: "POST",
    body: formData,
  });
}

/**
 * Get details for a single PDF.
 */
export async function fetchPdfInfo(pdfId: string): Promise<PDFInfo> {
  return request<PDFInfo>(`/api/pdfs/${encodeURIComponent(pdfId)}`);
}

/**
 * Delete a PDF (file + DB record).
 */
export async function deletePdf(pdfId: string): Promise<PDFDeleteResponse> {
  return request<PDFDeleteResponse>(
    `/api/pdfs/${encodeURIComponent(pdfId)}`,
    { method: "DELETE" },
  );
}

/**
 * Get the extracted text for a specific page.
 */
export async function getPdfPage(
  pdfId: string,
  pageNum: number,
): Promise<PDFPageTextResponse> {
  return request<PDFPageTextResponse>(
    `/api/pdfs/${encodeURIComponent(pdfId)}/page/${pageNum}`,
  );
}

export { ApiRequestError };
