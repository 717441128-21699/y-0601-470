from pydantic_settings import BaseSettings
from typing import List, Optional


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./grain_storage.db"
    DATABASE_HOST: str = "localhost"
    DATABASE_PORT: int = 5432
    DATABASE_USER: str = "postgres"
    DATABASE_PASSWORD: str = "password"
    DATABASE_NAME: str = "grain_storage"

    REDIS_URL: str = "redis://localhost:6379/0"

    SECRET_KEY: str = "your-secret-key-here-change-in-production-please-use-a-very-long-random-string"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    APP_NAME: str = "粮食仓储智能轮换与安全监管系统"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    HOST: str = "0.0.0.0"
    PORT: int = 8000

    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE: int = 10485760

    TEMPERATURE_HIGH_THRESHOLD: float = 28.0
    TEMPERATURE_LOW_THRESHOLD: float = 5.0
    HUMIDITY_HIGH_THRESHOLD: float = 75.0
    HUMIDITY_LOW_THRESHOLD: float = 40.0
    STANDARD_LOSS_RATE: float = 0.003
    SAFETY_STOCK_RATIO: float = 0.2
    ROTATION_YEARS_WHEAT: int = 3
    ROTATION_YEARS_RICE: int = 2
    ROTATION_YEARS_CORN: int = 2
    WORKORDER_RESPONSE_HOURS: int = 2
    APPROVAL_TIMEOUT_HOURS: int = 48
    STUBBORN_ISSUE_DAYS: int = 30

    CORS_ORIGINS: List[str] = ["*"]

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
