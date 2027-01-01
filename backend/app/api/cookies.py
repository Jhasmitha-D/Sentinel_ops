"""Setting and clearing the sign-in cookies. They are always HttpOnly."""

from fastapi import Request, Response

from app.core.config import get_settings
from app.core.security import (
    ACCESS_COOKIE,
    ACCESS_TOKEN_MINUTES,
    GOOGLE_STATE_COOKIE,
    PLATFORM_COOKIE,
    REFRESH_COOKIE,
)
from app.services.identity import SESSION_IDLE, SessionCookies
from app.services.platform_auth import SESSION_ABSOLUTE as PLATFORM_LIFE

ACCESS_PATH = "/api"
REFRESH_PATH = "/api/auth"
PLATFORM_PATH = "/api/platform"


def _set(response: Response, name: str, value: str, path: str, seconds: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=seconds,
        path=path,
        httponly=True,
        secure=get_settings().secure_cookies,
        samesite="lax",
    )


def set_session(response: Response, cookies: SessionCookies) -> None:
    _set(response, ACCESS_COOKIE, cookies.access, ACCESS_PATH, ACCESS_TOKEN_MINUTES * 60)
    if cookies.refresh:
        _set(response, REFRESH_COOKIE, cookies.refresh, REFRESH_PATH, int(SESSION_IDLE.total_seconds()))


def clear_session(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path=ACCESS_PATH)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH)


def set_platform_session(response: Response, token: str) -> None:
    _set(response, PLATFORM_COOKIE, token, PLATFORM_PATH, int(PLATFORM_LIFE.total_seconds()))


def clear_platform_session(response: Response) -> None:
    response.delete_cookie(PLATFORM_COOKIE, path=PLATFORM_PATH)


def set_google_state(response: Response, value: str) -> None:
    _set(response, GOOGLE_STATE_COOKIE, value, REFRESH_PATH, 600)


def client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"
