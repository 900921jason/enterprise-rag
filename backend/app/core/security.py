"""Bearer tokens that carry the caller's department.

Identity management is out of scope for this project (the secure-vault project
covers it); here a token is issued by an operator script, or by
/auth/demo-token when DEMO_MODE=true for local demos.
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import DEPARTMENTS, get_settings
from app.core.errors import AppError

_bearer = HTTPBearer(auto_error=False)


class Principal(BaseModel):
    user: str
    department: str
    can_upload: bool


def issue_token(user: str, department: str, can_upload: bool = False, hours: int = 12) -> str:
    if department not in DEPARTMENTS:
        raise ValueError(f"unknown department {department}")
    now = datetime.now(UTC)
    payload = {
        "sub": user,
        "dept": department,
        "upload": can_upload,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=hours)).timestamp()),
    }
    return jwt.encode(payload, get_settings().jwt_secret_key, algorithm="HS256")


async def get_principal(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    if creds is None:
        raise AppError(401, "AUTH_MISSING_TOKEN", "Authorization header with a Bearer token is required.")
    try:
        p = jwt.decode(
            creds.credentials,
            get_settings().jwt_secret_key,
            algorithms=["HS256"],
            options={"require": ["sub", "dept", "exp"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise AppError(401, "AUTH_TOKEN_EXPIRED", "Token has expired.") from e
    except jwt.PyJWTError as e:
        raise AppError(401, "AUTH_INVALID_TOKEN", "Token is invalid.") from e
    if p["dept"] not in DEPARTMENTS:
        raise AppError(401, "AUTH_INVALID_TOKEN", "Token is invalid.")
    return Principal(user=str(p["sub"])[:100], department=p["dept"], can_upload=bool(p.get("upload")))


async def require_uploader(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.can_upload:
        raise AppError(403, "FORBIDDEN", "This token is not allowed to upload documents.")
    return principal
