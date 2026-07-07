"""
Configuration management for the application
"""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings from environment variables"""

    # Storage backend: "json" (default, no DB), "sqlite" (file-based), "postgresql" (production)
    storage_backend: str = "sqlite"

    # Database
    database_url: str = "postgresql+psycopg://user:password@localhost:5432/agents_manager"

    # SQLite — used when storage_backend = "sqlite"
    sqlite_path: str = "./backend/data/agents.db"

    # Agent Files Storage - local development
    agent_files_dir: str = "./backend/data/agent_files"

    # Git-backed catalog storage
    git_catalog_repo_url: str = "https://github-ix.int.automotive-wan.com/uidc1098/ai4dev.git"
    git_catalog_repo_path: str = "./backend/data/ai4dev"
    git_catalog_main_branch: str = "main"
    git_catalog_root: str = ".github"
    git_catalog_branch_prefix: str = "personal"
    git_catalog_sync_interval_hours: int = 24
    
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

    # Microsoft Graph API (recommended for Office 365)
    azure_tenant_id: str = ""
    azure_client_id: str = ""
    azure_client_secret: str = ""

    # SMTP (Office 365) — fallback
    smtp_email: str = ""
    smtp_password: str = ""
    smtp_host: str = "smtp.office365.com"
    smtp_port: int = 587
    app_base_url: str = "http://localhost:3000"
    
    # Application
    app_name: str = "VS Code Agent Manager"
    debug: bool = False
    log_level: str = "INFO"
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
