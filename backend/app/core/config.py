from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "CSV AI Cleaner"
    data_dir: Path = Path("./data")
    max_upload_mb: int = 500
    cors_origins: str = "http://localhost:4200"
    log_level: str = "INFO"
    preview_sample_rows: int = 5000
    preview_rows: int = 100
    view_max_rows: int = 200000
    spark_master: str = "local[2]"
    spark_shuffle_partitions: int = 4

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_reasoning_effort: str = "low"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ai_timeout_seconds: int = 45
    ai_max_sample_rows: int = 15
    ai_send_samples: bool = False
    ai_cache_items: int = 256

    @property
    def db_path(self) -> Path:
        return self.data_dir / "metadata.db"

    @property
    def cors_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def ai_enabled(self) -> bool:
        return bool(self.groq_api_key.strip())


settings = Settings()