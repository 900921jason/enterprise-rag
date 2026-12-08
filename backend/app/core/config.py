"""Settings from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Department = Literal["engineering", "hr", "finance", "public"]
DEPARTMENTS: tuple[str, ...] = ("engineering", "hr", "finance", "public")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str  # postgresql+asyncpg://...
    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str = "redis://redis:6379/1"
    celery_result_backend: str = "redis://redis:6379/2"

    # LLM / embeddings. "ollama" runs locally at zero cost; "openai" uses the OpenAI API.
    llm_provider: Literal["ollama", "openai"] = "ollama"
    ollama_base_url: str = "http://ollama:11434"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    embedding_model: str = "granite-embedding:278m"  # multilingual (zh + en)
    embedding_dim: int = 768
    chat_model: str = "qwen2.5:1.5b"
    llm_timeout_s: float = 120.0
    llm_temperature: float = 0.1
    llm_max_tokens: int = 400

    # Auth: HS256 tokens that carry the user's department.
    jwt_secret_key: str = Field(min_length=32)
    demo_mode: bool = False  # enables /auth/demo-token (local demos only)

    # Ingestion
    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 20
    chunk_size: int = 500
    chunk_overlap: int = 50
    embed_batch_size: int = 32

    # Retrieval
    candidate_k: int = 20
    final_k: int = 5
    rrf_k: int = 60
    # A vector hit counts as relevant only above this cosine similarity, unless
    # it also matched the full-text search.  Prevents "nearest but unrelated"
    # chunks from being sent to the LLM.
    min_vector_similarity: float = 0.55

    cache_ttl_s: int = 3600
    rate_limit_per_minute: int = 120
    log_level: str = "INFO"

    @property
    def sync_database_url(self) -> str:
        return self.database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
