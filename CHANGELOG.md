# CHANGELOG

## Iteration 1: MVP (2026-03-29)

### Goal
数学・CS書籍を効率的に読むためのローカルWebアプリ（AI PDF Reader）のMVP実装

### Phase Summary
| Phase | Name | Status | Key Deliverables |
|-------|------|--------|-----------------|
| 1 | プロジェクト基盤構築 | PASS | docker-compose.yml, FastAPI skeleton, React skeleton, SQLite schema |
| 2 | PDF管理機能 | PASS | PyMuPDF text extraction, PDF CRUD API, react-pdf viewer, Sidebar |
| 3 | RAGパイプライン | PASS | Chunker, OpenAI Embeddings, Weaviate integration, background indexing |
| 4 | チャット機能 | PASS | SSE streaming, LLM service, ChatPanel with KaTeX, chat history API |
| 5 | UX完成・統合テスト | PASS | Bookmarks, CostMonitor, ModelSelector, ErrorDialog, integration tests |

### File Conflicts (resolved by last-phase-wins)
- `backend/routers/pdf.py`: Phase 1 (stub) → Phase 2 (full) → Phase 3 (with indexing)
- `frontend/src/App.tsx`: Phase 1 (skeleton) → Phase 5 (integrated)
- `frontend/src/components/Sidebar/index.ts`: Phase 2 → Phase 5 (with BookmarkSection)
