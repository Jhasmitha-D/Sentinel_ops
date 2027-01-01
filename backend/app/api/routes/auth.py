import uuid
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse

from app.api import cookies
from app.api.schemas.auth import (
    ForgotRequest,
    InviteAcceptRequest,
    LoginRequest,
    LoginResult,
    Me,
    MfaSetupRequest,
    MfaSetupResult,
    MfaVerifyRequest,
    ProfileUpdate,
    ResetRequest,
    SelectOrganisationRequest,
)
from app.api.schemas.common import Message
from app.core.security import (
    ACCESS_COOKIE,
    GOOGLE_STATE_COOKIE,
    REFRESH_COOKIE,
    AuthContext,
    decode_access_token,
    get_auth_during_offboarding,
    get_current_auth,
    not_signed_in,
)
from app.services import google_sign_in, identity
from app.services.identity import SignInStep

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _answer(step: SignInStep, response: Response) -> LoginResult:
    if step.cookies:
        cookies.set_session(response, step.cookies)
    return LoginResult.model_validate(step)


@router.post("/login", response_model_exclude_none=True)
async def login(payload: LoginRequest, request: Request, response: Response) -> LoginResult:
    step = await identity.login(
        payload.email, payload.password, payload.tenant_id, cookies.client_address(request)
    )
    return _answer(step, response)


@router.post("/select-organisation", response_model_exclude_none=True)
async def select_organisation(payload: SelectOrganisationRequest, response: Response) -> LoginResult:
    return _answer(await identity.select_organisation(payload.challenge, payload.tenant_id), response)


@router.post("/mfa/verify", response_model_exclude_none=True)
async def mfa_verify(payload: MfaVerifyRequest, response: Response) -> LoginResult:
    return _answer(await identity.verify_mfa(payload.challenge, payload.code), response)


@router.post("/mfa/setup", response_model_exclude_none=True)
async def mfa_setup(payload: MfaSetupRequest, request: Request, response: Response) -> MfaSetupResult:
    """Without a code: start, returning the secret. With a code: finish, returning recovery codes once."""
    if payload.challenge is None:
        auth = await get_current_auth(request)
        if payload.code is None:
            secret, uri = await identity.start_mfa_setup_signed_in(auth)
            return MfaSetupResult(secret=secret, otpauth_uri=uri)
        return MfaSetupResult(recovery_codes=await identity.finish_mfa_setup_signed_in(auth, payload.code))
    if payload.code is None:
        secret, uri = await identity.start_mfa_setup(payload.challenge)
        return MfaSetupResult(secret=secret, otpauth_uri=uri)
    step = await identity.finish_mfa_setup(payload.challenge, payload.code)
    cookies.set_session(response, step.cookies)
    return MfaSetupResult(recovery_codes=step.recovery_codes)


@router.get("/me")
async def me(auth: AuthContext = Depends(get_auth_during_offboarding)) -> Me:
    return Me.model_validate(await identity.profile(auth))


@router.patch("/me")
async def update_me(
    payload: ProfileUpdate, request: Request, auth: AuthContext = Depends(get_current_auth)
) -> Me:
    await identity.set_language(auth, payload.language)
    return Me.model_validate(await identity.profile(await get_current_auth(request)))


@router.post("/refresh")
async def refresh(request: Request, response: Response) -> Message:
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise not_signed_in()
    cookies.set_session(response, await identity.refresh_session(token))
    return Message(message="Session renewed.")


@router.post("/logout")
async def logout(request: Request, response: Response) -> Message:
    session_id = None
    if access := request.cookies.get(ACCESS_COOKIE):
        try:
            session_id = decode_access_token(access).get("sid")
        except jwt.PyJWTError:
            session_id = None
    await identity.logout(request.cookies.get(REFRESH_COOKIE), session_id)
    cookies.clear_session(response)
    return Message(message="Signed out.")


@router.post("/invite/accept")
async def accept_invite(payload: InviteAcceptRequest, request: Request) -> Message:
    await identity.accept_invite(payload.token, payload.password, cookies.client_address(request))
    return Message(message="You can now sign in.")


@router.post("/forgot")
async def forgot(payload: ForgotRequest, request: Request) -> Message:
    await identity.request_reset(payload.email, cookies.client_address(request))
    return Message(message="If this email has an account, a reset link is on its way.")


@router.post("/reset")
async def reset(payload: ResetRequest, request: Request, response: Response) -> Message:
    await identity.reset_password(payload.token, payload.password, cookies.client_address(request))
    cookies.clear_session(response)
    return Message(message="Your password is changed. Please sign in.")


@router.get("/google/start")
async def google_start(organisation: uuid.UUID | None = None) -> RedirectResponse:
    address, state = google_sign_in.start(organisation)
    response = RedirectResponse(address, 302)
    cookies.set_google_state(response, state)
    return response


@router.get("/google/callback", response_model_exclude_none=True)
async def google_callback(
    request: Request,
    response: Response,
    code: Annotated[str, Query(max_length=2000)],
    state: Annotated[str, Query(max_length=200)],
) -> LoginResult:
    step = await google_sign_in.finish(
        code, state, request.cookies.get(GOOGLE_STATE_COOKIE), cookies.client_address(request)
    )
    response.delete_cookie(GOOGLE_STATE_COOKIE, path=cookies.REFRESH_PATH)
    return _answer(step, response)
