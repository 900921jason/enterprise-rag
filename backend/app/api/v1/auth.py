from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.config import Department, get_settings
from app.core.errors import AppError
from app.core.security import Principal, get_principal, issue_token

router = APIRouter(prefix="/auth", tags=["auth"])


class DemoTokenRequest(BaseModel):
    user: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.@\-]+$")
    department: Department
    can_upload: bool = True


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type, not a secret


@router.post("/demo-token", response_model=TokenOut)
async def demo_token(body: DemoTokenRequest):
    """Local demos only: pick an identity. Disabled unless DEMO_MODE=true."""
    if not get_settings().demo_mode:
        raise AppError(404, "NOT_FOUND", "Not found.")
    return TokenOut(access_token=issue_token(body.user, body.department, body.can_upload))


@router.get("/me", response_model=Principal)
async def me(principal: Principal = Depends(get_principal)):
    return principal
