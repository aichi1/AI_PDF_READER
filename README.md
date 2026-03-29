# AI PDF Reader

ローカル動作のAI搭載PDFリーダー。PDFビューワーの横にAIチャットパネルを常設し、読んでいるページの内容についてRAGベースで質問・回答できる。数学・CS書籍（SICP、論文、教科書等）の読書に最適化。

![License](https://img.shields.io/badge/license-MIT-blue)
![Docker](https://img.shields.io/badge/docker-compose-blue)

## Prerequisites

- **Docker** & **Docker Compose** v2+
- **OpenAI API Key** (GPT-4o / GPT-4o-mini 対応)
- ブラウザ (Chrome / Firefox / Edge 推奨)

## Installation

```bash
# 1. リポジトリをクローン
git clone <repository-url>
cd ai-pdf-reader

# 2. 環境変数を設定
cp env.example .env
# .env を編集して OPENAI_API_KEY を設定
# OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxx

# 3. Docker Compose で起動
docker compose up -d

# 4. ブラウザでアクセス
open http://localhost:3000
```

バックエンドAPI: `http://localhost:8000`
フロントエンド: `http://localhost:3000`

## Usage

### 1. PDFアップロード

1. ブラウザで `http://localhost:3000` を開く
2. サイドバーの「ファイルを選択」またはドラッグ&ドロップでPDFをアップロード
3. インデックス化が自動で開始される（進捗バー表示）
4. 完了後、チャットが有効化される

### 2. 読書 + AIチャット

1. サイドバーのライブラリからPDFを選択
2. PDFビューワーでページを移動（矢印キー / ボタン）
3. チャットパネルに質問を入力して送信
4. AIが現在ページ + RAG検索結果に基づいて回答（参照ページ付き）

### 3. しおり機能

1. サイドバーの「現在のページをしおりに追加 +」ボタンをクリック
2. オプションでメモを入力して保存
3. 次回PDF起動時、しおりページから自動再開
4. しおりをクリックして任意のページにジャンプ

### 4. モデル選択

ヘッダーのドロップダウンでモデルを切り替え可能:

| モデル | コスト (1K tokens) | 特徴 |
|--------|-------------------|------|
| GPT-4o | $0.005 | 高品質な回答 |
| GPT-4o mini | $0.00015 | コスト節約（デフォルト） |

### 5. コスト管理

- ヘッダーに月次API使用量をリアルタイム表示
- 予算$20/月（変更可能）
- 80%超過で黄色警告、100%到達でチャット無効化
- 月初に自動リセット

## Error Handling

| エラー | 対処 |
|--------|------|
| インデックス化失敗 | 「再試行」ボタン、またはPDFを削除して再アップロード |
| API接続エラー | 自動リトライ2回、失敗時は「再送信」ボタン |
| 予算上限到達 | gpt-4o-miniに切り替え、または来月まで待つ |

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/pdfs/upload` | PDFアップロード |
| GET | `/api/pdfs` | PDF一覧 |
| GET | `/api/pdfs/{pdf_id}` | PDF情報 |
| DELETE | `/api/pdfs/{pdf_id}` | PDF削除 |
| POST | `/api/chat` | チャット送信 (SSE対応) |
| GET | `/api/bookmarks/{pdf_id}` | しおり取得 |
| PUT | `/api/bookmarks/{pdf_id}` | しおり更新 |
| DELETE | `/api/bookmarks/{pdf_id}` | しおり削除 |
| GET | `/api/cost/current` | 当月コスト |
| GET | `/api/cost/history` | コスト履歴 |
| POST | `/api/cost/reset` | コストリセット |
| GET | `/api/settings` | 設定取得 |
| PUT | `/api/settings` | 設定更新 |

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 19 + TypeScript + Vite + Tailwind CSS v4 |
| Backend | Python 3.12 + FastAPI 0.135+ + SQLite |
| PDF Processing | PyMuPDF (fitz) |
| PDF Viewer | react-pdf (PDF.js wrapper) |
| Vector DB | Weaviate 1.28+ |
| Embeddings | OpenAI text-embedding-3-small |
| LLM | OpenAI API (GPT-4o / GPT-4o-mini) |
| Math Rendering | KaTeX |
| Infrastructure | Docker Compose |

## Project Structure

```
backend/
  main.py              # FastAPI entry point
  config.py            # Settings (env vars)
  db/                  # SQLite connection & migrations
  models/schemas.py    # Pydantic schemas
  routers/             # API endpoints (pdf, chat, bookmark, cost, settings)
  services/            # Business logic (llm, rag, pdf_parser)
frontend/
  src/
    App.tsx            # Main layout
    components/
      ChatPanel/       # AI chat with SSE streaming
      CostMonitor/     # Cost usage display
      ModelSelector/   # LLM model dropdown
      PDFViewer/       # PDF.js viewer
      Sidebar/         # Library + Bookmarks
      ErrorDialog/     # Error overlay dialogs
    hooks/
      useChat.ts       # Chat state management
      usePDF.ts        # PDF state management
```

## License

MIT
