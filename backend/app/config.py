from __future__ import annotations

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Conversation Memory"
    database_path: Path = Field(default=Path("data/conversations.sqlite3"))
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8078",
            "http://127.0.0.1:8078",
        ]
    )
    cors_origin_regex: str | None = r"^http://(127\.0\.0\.1|localhost):(807[8-9]|80[8-9][0-9]|81[0-6][0-9]|817[0-7])$"
    # 进阶模式(env AIMEM_ADVANCED=1):挂载分析队列/待办/知识/prompt/语义检索等进阶接口,默认关闭。
    enable_advanced: bool = Field(default=False, validation_alias="AIMEM_ADVANCED")

    model_config = SettingsConfigDict(env_prefix="AIMEM_", env_file=".env", extra="ignore")


settings = Settings()
