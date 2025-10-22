from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # База данных
    database_url: str = "sqlite:///./database.db"

    # Telegram Bot
    bot_secret_key: str  # Секретный ключ для HMAC подписи запросов от бота

    # Настройки API
    api_title: str = "Log Analyzer API"
    api_version: str = "1.0.0"
    max_file_size_mb: int = 100
    temp_dir: str = "./temp"

    # Безопасность
    secret_key: str = "change-me-in-production"
    
    class Config:
        env_file = ".env"
        case_sensitive = False
        extra = "ignore"  # Игнорировать дополнительные поля из .env


settings = Settings()
