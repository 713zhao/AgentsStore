"""
Pydantic schemas for request/response validation
"""
import json
import uuid
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, field_validator
import re


# =============================================================================
# Auth Schemas
# =============================================================================

class UserRegisterRequest(BaseModel):
    email: str  # Use str instead of EmailStr to avoid email-validator dependency
    password: str = Field(min_length=8, max_length=128)
    username: Optional[str] = Field(default=None, max_length=100)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.islower() for c in v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
        return v


class UserLoginRequest(BaseModel):
    identifier: str  # email address or username
    password: str


class TokenResponse(BaseModel):
    token: str
    expires_in: int  # seconds
    user_id: uuid.UUID
    token_type: str = "bearer"
    username: Optional[str] = None
    is_maintainer: bool = False


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    token: str


class ForgotPasswordRequest(BaseModel):
    identifier: str  # email or username


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.islower() for c in v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
        return v


# =============================================================================
# User Schemas
# =============================================================================

class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    username: Optional[str]
    is_maintainer: bool
    created_at: datetime
    last_login: Optional[datetime]

    model_config = {"from_attributes": True}


class UserPublicResponse(BaseModel):
    id: uuid.UUID
    username: Optional[str]
    is_maintainer: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# =============================================================================
# Agent Schemas
# =============================================================================

class AgentCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = None
    category: Optional[str] = Field(default=None, max_length=100)
    repository_url: Optional[str] = Field(default=None, max_length=500)
    license: Optional[str] = Field(default="MIT", max_length=100)

    @field_validator("name")
    @classmethod
    def name_slug_safe(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9\s\-_.]+$", v):
            raise ValueError("Agent name must start with alphanumeric and contain only letters, numbers, spaces, hyphens, underscores, or dots")
        return v


class AgentUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    category: Optional[str] = Field(default=None, max_length=100)
    repository_url: Optional[str] = Field(default=None, max_length=500)
    maturity_status: Optional[str] = Field(default=None, pattern="^(new|trial|ready)$")


class AgentVersionResponse(BaseModel):
    id: uuid.UUID
    version_number: str
    description: Optional[str]
    created_at: datetime
    is_active: bool

    model_config = {"from_attributes": True}


class AgentResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    description: Optional[str]
    manual: Optional[str]
    category: Optional[str]
    repository_url: Optional[str]
    license: Optional[str]
    contributors: List[str] = []
    attached_files: List[dict] = []
    current_version: Optional[str] = None
    maturity_tier: Optional[str] = None
    maturity_status: Optional[str] = None
    like_count: int
    comment_count: int = 0
    is_active: bool
    created_at: datetime
    updated_at: datetime
    author: Optional[UserPublicResponse] = None

    @field_validator("contributors", mode="before")
    @classmethod
    def parse_contributors(cls, v):
        if v is None:
            return []
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                return parsed if isinstance(parsed, list) else []
            except (json.JSONDecodeError, ValueError):
                return []
        return []

    @field_validator("attached_files", mode="before")
    @classmethod
    def parse_attached_files(cls, v):
        if v is None:
            return []
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                return parsed if isinstance(parsed, list) else []
            except (json.JSONDecodeError, ValueError):
                return []
        return []

    model_config = {"from_attributes": True}


class AgentDetailResponse(AgentResponse):
    versions: List[AgentVersionResponse] = []
    manual: Optional[str]


class AgentListResponse(BaseModel):
    agents: List[AgentResponse]
    total: int
    page: int
    limit: int


class AgentCreateResponse(BaseModel):
    agent_id: uuid.UUID
    version: str
    message: str = "Agent created successfully"


# =============================================================================
# Git Catalog Schemas
# =============================================================================

class CatalogItemResponse(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    slug: str
    description: Optional[str] = None
    tags: List[str] = []
    git_path: str
    branch: str
    author_name: Optional[str] = None
    author_email: Optional[str] = None
    version: Optional[str] = None
    maturity_tier: Optional[str] = None
    maturity_status: Optional[str] = None
    last_commit_sha: Optional[str] = None
    last_commit_at: Optional[datetime] = None
    like_count: int = 0
    comment_count: int = 0
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("tags", mode="before")
    @classmethod
    def parse_tags(cls, v):
        if v is None:
            return []
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                return parsed if isinstance(parsed, list) else []
            except (json.JSONDecodeError, ValueError):
                return []
        return []

    model_config = {"from_attributes": True}


class CatalogListResponse(BaseModel):
    items: List[CatalogItemResponse]
    total: int
    page: int
    limit: int


class CatalogUploadResponse(BaseModel):
    branch: str
    paths: List[str]
    message: str = "Files uploaded to git branch successfully"


class CatalogCommentResponse(BaseModel):
    id: uuid.UUID
    catalog_item_id: uuid.UUID
    content: str
    created_at: datetime
    author_username: Optional[str] = None

    model_config = {"from_attributes": True}


# =============================================================================
# Installation Schemas
# =============================================================================

class InstallRequest(BaseModel):
    scope: str = Field(pattern="^(global|project)$")


class InstallResponse(BaseModel):
    installation_id: uuid.UUID
    agent_id: uuid.UUID
    scope: str
    status: str = "pending"
    script_url: Optional[str] = None
    message: Optional[str] = None


class InstallStatusResponse(BaseModel):
    installation_id: uuid.UUID
    agent_id: uuid.UUID
    scope: str
    status: str
    progress: int = 0
    error_message: Optional[str] = None


class InstallCompleteRequest(BaseModel):
    status: str = Field(pattern="^(success|failed)$")
    error_message: Optional[str] = Field(default=None, max_length=1000)


# =============================================================================
# Interaction Schemas
# =============================================================================

class LikeRequest(BaseModel):
    action: str = Field(pattern="^(like|unlike)$")


class LikeResponse(BaseModel):
    is_favorite: bool
    like_count: int


class ShareRequest(BaseModel):
    recipient_email: str  # Use str instead of EmailStr to avoid email-validator dependency
    message: Optional[str] = Field(default=None, max_length=1000)


class ShareResponse(BaseModel):
    success: bool = True
    message: str = "Agent shared successfully"


# =============================================================================
# Generic Response Schemas
# =============================================================================

class SuccessResponse(BaseModel):
    success: bool = True
    message: str = "Operation completed successfully"


class ErrorResponse(BaseModel):
    error: str


# =============================================================================
# Comment Schemas
# =============================================================================

class CommentCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)


class CommentResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    content: str
    created_at: datetime
    author_username: Optional[str] = None

    model_config = {"from_attributes": True}
    detail: Optional[str] = None
    code: Optional[str] = None


class PaginationParams(BaseModel):
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=20, ge=1, le=100)
    search: Optional[str] = Field(default=None, max_length=255)
    category: Optional[str] = Field(default=None, max_length=100)
    sort: Optional[str] = Field(default="recent", pattern="^(recent|popular|rating)$")
