"""
JWT authentication - kept intentionally simple:
- passwords hashed with bcrypt (called directly, see note below)
- one access token per login, no refresh tokens
- role checks via require_roles(...): admin, doctor, nurse, patient
"""

import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, Header, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_session
from models import User

bearer_scheme = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Password helpers
#
# Using the `bcrypt` library directly rather than passlib's CryptContext:
# passlib 1.7.4's backend-detection code crashes on bcrypt>=4.1 (it reaches
# for an internal attribute bcrypt removed), which breaks signup out of the
# box on a fresh install. Calling bcrypt directly sidesteps that entirely.
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    # bcrypt only uses the first 72 bytes of the input; anything beyond
    # that is silently ignored by design, same as passlib's behaviour.
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8")[:72], hashed_password.encode("utf-8"))
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------
def create_access_token(user_id: str, email: str, role: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": expire,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------
async def _load_user(credentials: HTTPAuthorizationCredentials, session: AsyncSession) -> User:
    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("sub")

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=401, detail="User no longer exists")
    return user


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Requires a valid JWT bearer token. Raises 401 if missing/invalid."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return await _load_user(credentials, session)


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> Optional[User]:
    """No token -> anonymous (None). A token that is present but bad still
    raises 401, so a stale session is reported instead of silently downgraded."""
    if credentials is None:
        return None
    return await _load_user(credentials, session)


def _admin_key_matches(x_admin_key: Optional[str]) -> bool:
    return x_admin_key is not None and secrets.compare_digest(
        x_admin_key.encode("utf-8"), settings.ADMIN_KEY.encode("utf-8")
    )


def require_roles(*roles: str):
    """
    Dependency factory: the caller must hold one of `roles`.

    Admin routes also still accept the legacy X-Admin-Key header. In that case
    the dependency returns None, which handlers must treat as "super admin"
    (see `is_admin`). The role is re-read from the database on every call, not
    trusted from the token, so a deleted or changed account loses access at once.
    """

    async def dependency(
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
        x_admin_key: Optional[str] = Header(default=None),
        session: AsyncSession = Depends(get_session),
    ) -> Optional[User]:
        if "admin" in roles and _admin_key_matches(x_admin_key):
            return None
        if credentials is None:
            raise HTTPException(status_code=401, detail="Invalid admin key or missing token")
        user = await _load_user(credentials, session)
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="You don't have permission to do that")
        return user

    return dependency


def is_admin(user: Optional[User]) -> bool:
    """True for an admin login or the legacy admin key (which yields None)."""
    return user is None or user.role == "admin"
