from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_env: Literal["development", "testing", "production"] = "development"

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    random_seed: int = Field(default=42, ge=0)

    default_simulations: int = Field(default=10_000, ge=1)

    data_dir: Path = PROJECT_ROOT / "data"

    artifacts_dir: Path = PROJECT_ROOT / "artifacts"

    model_config = SettingsConfigDict(
        env_prefix="ANSWER_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
