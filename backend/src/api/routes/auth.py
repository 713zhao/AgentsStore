"""
Authentication API endpoints (T028-T031)
POST /api/auth/register   - Create new user account
POST /api/auth/login      - Authenticate and return JWT
POST /api/auth/logout     - Invalidate session
POST /api/auth/refresh    - Refresh access token
"""
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timezone

from ...database import get_db
from ...models import User, Session as UserSession
from ...schemas import (
    UserRegisterRequest,
    UserLoginRequest,
    TokenResponse,
    UserResponse,
    UserPublicResponse,
    LogoutRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from ...security.password import hash_password, verify_password
from ...services.session_service import SessionService
from ...config import settings
from ...logging_config import logger

router = APIRouter()


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(request: UserRegisterRequest, db: AsyncSession = Depends(get_db)):
    """
    Register a new user account.

    - Validates email uniqueness
    - Hashes password with bcrypt (12 rounds)
    - Creates a session and returns JWT token
    - In debug mode without DB: uses in-memory MockAuthService
    """
    if settings.storage_backend == "json":
        # Debug mode: use in-memory mock (no DB required)
        from ...services.mock_auth_service import MockAuthService
        try:
            token, expires_at, user = MockAuthService.register(
                email=request.email,
                password=request.password,
                username=request.username,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
        expires_in = int((expires_at - datetime.now(timezone.utc)).total_seconds())
        return TokenResponse(
            token=token,
            expires_in=expires_in,
            user_id=user["id"],
            username=user["username"],
        )

    # Production: use database
    result = await db.execute(select(User).where(User.email == request.email))
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=request.email,
        password_hash=hash_password(request.password),
        username=request.username,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    session_svc = SessionService(db)
    token, expires_at = await session_svc.create_session(user.id)

    logger.info("User registered", user_id=str(user.id), email=user.email)

    expires_in = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    return TokenResponse(token=token, expires_in=expires_in, user_id=user.id, username=user.username, is_maintainer=bool(user.is_maintainer))


@router.post("/login", response_model=TokenResponse)
async def login(request: UserLoginRequest, db: AsyncSession = Depends(get_db)):
    """
    Authenticate user and return a JWT access token.

    - Accepts email address or username as identifier
    - Returns 404 with detail "USER_NOT_FOUND" when identifier doesn't match any account
      (allows the frontend to auto-redirect to sign-up with pre-filled fields)
    - In debug mode without DB: uses in-memory MockAuthService
    """
    if settings.storage_backend == "json":
        # Debug mode: use in-memory mock (no DB required)
        from ...services.mock_auth_service import MockAuthService
        try:
            token, expires_at, user = MockAuthService.login(
                identifier=request.identifier,
                password=request.password,
            )
        except ValueError as exc:
            msg = str(exc)
            if msg == "USER_NOT_FOUND":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="USER_NOT_FOUND")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=msg)
        expires_in = int((expires_at - datetime.now(timezone.utc)).total_seconds())
        return TokenResponse(
            token=token,
            expires_in=expires_in,
            user_id=user["id"],
            username=user["username"],
        )

    # Production: look up by email or username
    identifier = request.identifier
    if "@" in identifier:
        result = await db.execute(select(User).where(User.email == identifier))
    else:
        result = await db.execute(select(User).where(User.username == identifier))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="USER_NOT_FOUND",
        )

    # Use constant-time comparison to prevent timing attacks
    if not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    user.last_login = datetime.now(timezone.utc)
    await db.commit()

    session_svc = SessionService(db)
    token, expires_at = await session_svc.create_session(user.id)

    logger.info("User logged in", user_id=str(user.id))

    expires_in = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    return TokenResponse(token=token, expires_in=expires_in, user_id=user.id, username=user.username, is_maintainer=bool(user.is_maintainer))


@router.get("/me", response_model=UserPublicResponse)
async def get_me(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Validate JWT and return the current user's public profile."""
    from ...security.jwt_handler import decode_access_token
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = decode_access_token(auth.split(" ", 1)[1])
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise ValueError("No sub claim")
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    if settings.storage_backend == "json":
        from ...services.mock_auth_service import MockAuthService
        user = MockAuthService.get_user_by_id(user_id_str)
        if user:
            return user
        # Token valid but user not in mock store (backend restarted) — return minimal profile
        return UserPublicResponse(
            id=uuid.UUID(user_id_str),
            username=None,
            is_maintainer=False,
            created_at=datetime.now(timezone.utc),
        )

    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id_str)))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: LogoutRequest, db: AsyncSession = Depends(get_db)):
    """
    Invalidate the user's current session.
    
    Revokes the token so it cannot be used even if not yet expired.
    """
    session_svc = SessionService(db)
    revoked = await session_svc.revoke_session(request.token)

    if not revoked:
        # Token not found — may already be revoked or never existed; return 204 anyway
        pass

    logger.info("Session logout")
    return None


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(request: Request, db: AsyncSession = Depends(get_db)):
    """
    Refresh the access token using the current valid token.
    
    Revokes old token and issues a new one.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )

    token = auth_header.removeprefix("Bearer ").strip()
    session_svc = SessionService(db)

    # Validate existing session
    session = await session_svc.validate_session(token)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )

    # Revoke old session and create new one
    await session_svc.revoke_session(token)
    new_token, expires_at = await session_svc.create_session(session.user_id)

    logger.info("Token refreshed", user_id=str(session.user_id))

    expires_in = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    return TokenResponse(token=new_token, expires_in=expires_in, user_id=session.user_id)


@router.get("/me", response_model=UserResponse)
async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)):
    """
    Get the currently authenticated user's profile.
    Requires a valid JWT in the Authorization header.
    """
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    return user


@router.post("/forgot-password", status_code=status.HTTP_200_OK)
async def forgot_password(request_body: ForgotPasswordRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    """
    Send a password reset link to the user's email address.
    Always returns 200 to avoid leaking whether an account exists.
    """
    import secrets
    from datetime import timedelta
    from ...models import PasswordResetToken
    from ...services.email_service import EmailService

    identifier = request_body.identifier.strip()

    # Look up user by email or username
    if "@" in identifier:
        result = await db.execute(select(User).where(User.email == identifier))
    else:
        result = await db.execute(select(User).where(User.username == identifier))
    user = result.scalar_one_or_none()

    # Always respond 200 — don't reveal whether account exists
    if not user or not user.is_active:
        return {"message": "If an account with that identifier exists, a reset link has been sent."}

    # Invalidate any existing unused tokens for this user
    existing = await db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
    )
    for old_token in existing.scalars().all():
        old_token.used_at = datetime.now(timezone.utc)

    # Generate a secure token (URL-safe, 48 bytes = 64 hex chars)
    token_value = secrets.token_urlsafe(48)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=1)

    reset_token = PasswordResetToken(
        user_id=user.id,
        token=token_value,
        expires_at=expires_at,
    )
    db.add(reset_token)
    await db.commit()

    email_svc = EmailService()
    # Deliver the email in the background so the request returns immediately
    # (Outlook COM / SMTP can be slow to send).
    background_tasks.add_task(
        email_svc.send_password_reset_email,
        recipient_email=user.email,
        reset_token=token_value,
        username=user.username or user.email,
    )

    logger.info("Password reset requested", user_id=str(user.id))

    return {"message": "If an account with that identifier exists, a reset link has been sent."}


@router.post("/reset-password", status_code=status.HTTP_200_OK)
async def reset_password(request_body: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    """
    Reset the user's password using a valid reset token.
    Token must be unused and not expired.
    """
    from ...models import PasswordResetToken

    result = await db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token == request_body.token)
    )
    reset_token = result.scalar_one_or_none()

    if not reset_token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    now = datetime.now(timezone.utc)
    if reset_token.used_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token has already been used")
    # SQLite returns naive datetimes; normalize to UTC-aware before comparing
    expires_at = reset_token.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token has expired")

    # Update the user's password
    user_result = await db.execute(select(User).where(User.id == reset_token.user_id))
    user = user_result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    user.password_hash = hash_password(request_body.new_password)
    user.updated_at = now
    reset_token.used_at = now
    await db.commit()

    logger.info("Password reset completed", user_id=str(user.id))
    return {"message": "Password has been reset successfully. You can now log in with your new password."}