from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./platform.db"
    redis_url: str = ""
    storage_path: str = "./data"
    s3_endpoint: str = ""
    s3_access_key: str = ""
    s3_secret_key: SecretStr = SecretStr("")
    s3_bucket: str = "documents"
    frontend_origins: str = "http://localhost:3200,http://127.0.0.1:3200"
    setup_token: SecretStr = SecretStr("")
    session_hours: int = Field(default=12, ge=1, le=168)
    requests_per_minute: int = Field(default=180, ge=1)
    upload_mb: int = Field(default=20, ge=1, le=100)
    max_characters: int = Field(default=2_000_000, ge=1000)
    embedding_provider: Literal["hash", "huggingface", "openai"] = "hash"
    embedding_model: str = "hash-v1"
    embedding_dim: int = Field(default=384, ge=16, le=16000)
    embedding_url: str = ""
    embedding_api_key: SecretStr = SecretStr("")
    reranker_model: str = ""
    llm_provider: Literal["extractive", "vllm", "llamacpp", "openai"] = "extractive"
    llm_url: str = ""
    llm_model: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_temperature: float = Field(default=0.1, ge=0, le=2)
    llm_completion_tokens: int = Field(default=512, ge=64, le=4096)
    llm_context_tokens: int = Field(default=8192, ge=2048)
    llm_instructions: str = "Prefer concise, direct answers in the question's language."
    worker_metrics_port: int = 9200
    ocr_language: str = ""

    @property
    def fingerprint(self) -> str:
        return f"{self.embedding_provider}:{self.embedding_model}:{self.embedding_dim}"

    @model_validator(mode="after")
    def consistent(self):
        if self.embedding_provider == "openai" and not self.embedding_url:
            raise ValueError("EMBEDDING_URL is required")
        if (self.embedding_provider == "hash") != (self.embedding_model == "hash-v1"):
            raise ValueError("Set EMBEDDING_MODEL to match the provider")
        if self.llm_provider != "extractive" and not (self.llm_url and self.llm_model):
            raise ValueError("LLM_URL and LLM_MODEL are required")
        if self.llm_completion_tokens + 1024 >= self.llm_context_tokens:
            raise ValueError("Leave space for evidence in the context")
        if self.s3_endpoint and not (self.s3_access_key and self.s3_secret_key.get_secret_value()):
            raise ValueError("S3 credentials are required")
        return self


settings = Settings()
