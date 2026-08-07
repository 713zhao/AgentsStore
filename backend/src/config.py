"""
Configuration management for the application
"""
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    """Application settings from environment variables"""

    # Storage backend: "json" (default, no DB), "sqlite" (file-based), "postgresql" (production)
    storage_backend: str = "sqlite"

    # Database
    database_url: str = "postgresql+psycopg://user:password@localhost:5432/agents_manager"

    # SQLite — used when storage_backend = "sqlite"
    sqlite_path: str = "./backend/data/agents.db"
    
    # Agent Files Storage
    agent_files_dir: str = "./data/agent_files"
    
    # Redis
    redis_url: str = "redis://localhost:6379"
    
    # JWT & Security
    jwt_secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24
    
    # OpenAI
    openai_api_key: str = ""
    openai_model_primary: str = "gpt-4"
    openai_model_fallback: str = "gpt-3.5-turbo"
    
    # SendGrid
    sendgrid_api_key: str = ""
    sendgrid_from_email: str = "noreply@agentsmanager.local"
    
    # Application
    app_name: str = "VS Code Agent Manager"
    debug: bool = False
    log_level: str = "INFO"
    
    # Git Catalog Sync (ai4dev repository)
    git_catalog_repo_url: str = "https://github-ix.int.automotive-wan.com/uidc1098/ai4dev.git"
    git_catalog_repo_path: str = "./backend/data/ai4dev"
    git_catalog_main_branch: str = "main"
    git_catalog_root: str = ".github"
    git_catalog_branch_prefix: str = "feature/"
    git_catalog_project_branch_prefix: str = "projects"
    git_catalog_sync_interval_hours: int = 24
    # Personal Access Token auth for the GHE remote (password auth is
    # rejected there). Required for clone/fetch/pull/push to succeed
    # instead of failing with "terminal prompts disabled".
    git_catalog_username: str = ""
    git_catalog_token: str = ""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
