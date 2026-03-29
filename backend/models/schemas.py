"""Pydantic schemas for request/response models."""

from pydantic import BaseModel, Field


# --- PDF Schemas ---

class PDFUploadResponse(BaseModel):
    pdf_id: str
    title: str | None = None
    filename: str
    page_count: int
    file_size_bytes: int
    indexed: bool = False
    index_status: str = "pending"
    created_at: str


class PDFInfo(BaseModel):
    pdf_id: str
    title: str | None = None
    filename: str
    page_count: int
    file_size_bytes: int
    indexed: bool
    index_status: str
    created_at: str
    indexed_at: str | None = None
    index_chunk_count: int | None = None


class PDFListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[PDFInfo]


class PDFDeleteResponse(BaseModel):
    pdf_id: str
    deleted: bool = True
    deleted_chunks: int = 0


class PDFPageTextResponse(BaseModel):
    pdf_id: str
    page_num: int
    total_pages: int
    text: str
    char_count: int


# --- Chat Schemas ---

class ChatRequest(BaseModel):
    pdf_id: str
    message: str
    session_id: str | None = None
    stream: bool = False


class ChatResponse(BaseModel):
    session_id: str
    message_id: str
    answer: str
    source_pages: list[int] = []
    token_used: int = 0
    cost_usd: float = 0.0
    model: str = "gpt-4o-mini"


class ChatMessage(BaseModel):
    message_id: str
    session_id: str | None = None
    role: str
    content: str
    source_pages: list[int] | None = None
    token_used: int | None = None
    cost_usd: float | None = None
    timestamp: str


class ChatHistoryResponse(BaseModel):
    pdf_id: str
    total: int
    limit: int
    offset: int
    messages: list[ChatMessage]


class ChatHistoryDeleteResponse(BaseModel):
    pdf_id: str
    deleted_count: int


# --- Bookmark Schemas ---

class BookmarkUpdate(BaseModel):
    page_num: int = Field(..., ge=1)
    note: str | None = None


class BookmarkResponse(BaseModel):
    pdf_id: str
    page_num: int | None = None
    note: str | None = None
    updated_at: str | None = None


class BookmarkDeleteResponse(BaseModel):
    pdf_id: str
    deleted: bool = True


# --- Cost Schemas ---

class TokenCount(BaseModel):
    input: int = 0
    output: int = 0


class CostCurrentResponse(BaseModel):
    period: str
    budget_usd: float
    used_usd: float
    remaining_usd: float
    usage_rate: float
    request_count: int
    token_count: TokenCount
    reset_at: str


class CostHistoryDay(BaseModel):
    date: str
    used_usd: float
    request_count: int
    token_count: TokenCount


class CostHistoryResponse(BaseModel):
    days: int
    history: list[CostHistoryDay]


class CostResetRequest(BaseModel):
    confirm: bool


class CostResetResponse(BaseModel):
    reset: bool = True
    period_reset: str
    reset_at: str


# --- Settings Schemas ---

class SettingsResponse(BaseModel):
    model: str
    available_models: list[str]
    budget_usd: float
    rag_top_k: int
    chunk_size: int
    chunk_overlap: int
    language: str = "ja"


class SettingsUpdate(BaseModel):
    model: str | None = None
    budget_usd: float | None = None
    rag_top_k: int | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    language: str | None = None


class SettingsUpdateResponse(BaseModel):
    updated: bool = True
    settings: SettingsResponse


# --- Error Schemas ---

class ErrorResponse(BaseModel):
    error: str
    message: str
    detail: dict = {}


# --- Health Check ---

class HealthResponse(BaseModel):
    status: str = "ok"
