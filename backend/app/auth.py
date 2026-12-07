"""Optional Family Passcode Gate (ROBIN_ACCESS_CODE) protecting /api/* routes."""
from __future__ import annotations

import hashlib
import hmac

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

COOKIE_NAME = "robin_access"
COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days
_PUBLIC_API_PATHS = frozenset({"/api/auth/status", "/api/auth/login", "/api/auth/logout"})


class LoginRequest(BaseModel):
    code: str


def _derive_token(access_code: str) -> str:
    return hmac.new(
        access_code.encode("utf-8"),
        b"robin-studio-family-passcode-v1",
        hashlib.sha256,
    ).hexdigest()


def is_authenticated(request: Request, access_code: str) -> bool:
    """Return True if no passcode is configured or the request carries a valid signed cookie/header."""
    if not access_code:
        return True
    expected_token = _derive_token(access_code)
    cookie_val = request.cookies.get(COOKIE_NAME, "")
    if cookie_val and hmac.compare_digest(cookie_val, expected_token):
        return True
    header_code = request.headers.get("X-Robin-Access-Code", "")
    if header_code and hmac.compare_digest(header_code, access_code):
        return True
    return False


def install_passcode_gate(app: FastAPI, access_code: str) -> None:
    """Register /api/auth/* endpoints and middleware guarding all other /api/* routes when access_code is set."""
    code = access_code.strip()

    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.get("/status")
    def auth_status(request: Request) -> dict[str, bool]:
        return {
            "required": bool(code),
            "authenticated": is_authenticated(request, code),
        }

    @router.post("/login")
    def auth_login(payload: LoginRequest, request: Request, response: Response) -> dict[str, bool]:
        if not code:
            return {"required": False, "authenticated": True}
        if not hmac.compare_digest(payload.code.strip(), code):
            raise HTTPException(status_code=401, detail="암호가 일치하지 않아요. 다시 확인해 주세요.")
        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        response.set_cookie(
            key=COOKIE_NAME,
            value=_derive_token(code),
            max_age=COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
        )
        return {"required": True, "authenticated": True}

    @router.post("/logout")
    def auth_logout(response: Response) -> dict[str, bool]:
        response.delete_cookie(key=COOKIE_NAME, path="/")
        return {"required": bool(code), "authenticated": not bool(code)}

    app.include_router(router)

    if not code:
        return

    @app.middleware("http")
    async def require_family_passcode(request: Request, call_next):
        path = request.url.path
        if (
            request.method != "OPTIONS"
            and path.startswith("/api/")
            and path not in _PUBLIC_API_PATHS
            and not is_authenticated(request, code)
        ):
            return JSONResponse(
                status_code=401,
                content={"detail": "가족 암호를 입력해 주세요."},
            )
        return await call_next(request)
