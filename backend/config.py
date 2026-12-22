from pathlib import Path
from pydantic_settings import BaseSettings

_ENV_FILE = Path(__file__).resolve().parent / ".env"


class Settings(BaseSettings):
    mysql_root_password: str = "rootpass"
    mysql_database: str = "sql_agent"
    mysql_app_user: str = "sql_app"
    mysql_app_password: str = "apppass"

    # Database mode: "auto" (try MySQL, fall back to SQLite), "mysql", or "sqlite"
    db_backend: str = "auto"
    sqlite_path: str = str(Path(__file__).resolve().parent / "sql_agent.db")

    # App user: ingestion / DDL only
    database_url: str = (
        "mysql+pymysql://sql_app:apppass@localhost:3306/sql_agent?charset=utf8mb4"
    )
    # Read-only user: ALL agent-executed SQL runs through this connection
    readonly_database_url: str = (
        "mysql+pymysql://sql_ro:roselect@localhost:3306/sql_agent?charset=utf8mb4"
    )

    gemini_api_key: str = ""
    groq_api_key: str = ""
    llm_provider: str = "auto"  # gemini | groq | auto

    max_sql_retries: int = 3
    max_rows: int = 1000

    class Config:
        env_file = str(_ENV_FILE)
        env_file_encoding = "utf-8"
        extra = "ignore"


settings = Settings()
