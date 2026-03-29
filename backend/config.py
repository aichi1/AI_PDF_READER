"""Application configuration using pydantic-settings."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    openai_api_key: str = ""
    weaviate_url: str = "http://weaviate:8080"
    monthly_budget_usd: float = 20.0
    default_model: str = "gpt-4o-mini"

    # Database
    database_path: str = "data/app.db"

    # PDF storage
    pdf_storage_path: str = "data/pdfs"

    # RAG settings
    rag_top_k: int = 5
    chunk_size: int = 800
    chunk_overlap: int = 100

    # Available models
    available_models: list[str] = ["gpt-4o", "gpt-4o-mini"]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
