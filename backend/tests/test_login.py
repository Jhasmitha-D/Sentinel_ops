import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.security import ACCESS_COOKIE, CSRF_COOKIE, REFRESH_COOKIE
from app.db.models import Account, AuthSession, Invite, ResetToken, User, utcnow
from app.db.session import identity_session
from app.services import google_sign_in
from app.worker.loop import drain
from tests.conftest import PASSWORD, make_client
from tests.helpers import assert_no_token, events, token_from, totp

NEW_PASSWORD = "another long password"


async def sign_in(client, email, password=PASSWORD, **extra):
    return await client.post("/api/auth/login", json={"email": email, "password": password, **extra})


async def test_login_sets_http_only_cookies_and_returns_no_token(org, client_for):
    person = await org.member("viewer", ("HR",))
    client = client_for()
    response = await sign_in(client, person.email.upper())
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "role": "viewer", "tenant_id": str(org.id)}
    assert_no_token(response)
    for name in (ACCESS_COOKIE, REFRESH_COOKIE):
        header = next(h for h in response.headers.get_list("set-cookie") if h.startswith(name))
        assert "HttpOnly" in header and "Secure" in header and "SameSite=lax" in header
    me = (await client.get("/api/auth/me")).json()
    assert me["email"] == person.email and [d["name"] for d in me["departments"]] == ["HR"]
    assert await events(org, "LOGIN")


async def test_errors_are_generic(org, client_for):
    person = await org.member()
    wrong = await sign_in(client_for(), person.email, "wrong password")
    unknown = await sign_in(client_for(), "nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_lockout_uses_the_strictest_organisation(make_org, client_for):
    first, second = await make_org("A"), await make_org("B")
    await second.set(lockout_attempts=2, lockout_minutes=60)
    person = await first.member()
    await second.member(email=person.email)
    client = client_for()
    for _ in range(2):
        assert (await sign_in(client, person.email, "wrong password")).status_code == 401
    assert (await sign_in(client, person.email)).status_code == 401
    async with identity_session() as db:
        account = await db.scalar(select(Account).where(Account.email == person.email))
        assert account.status == "locked"
        assert account.locked_until > utcnow() + timedelta(minutes=55)
        account.locked_until = utcnow()
        await db.commit()
    assert (await sign_in(client, person.email)).json()["status"] == "choose_organisation"
    assert len(await events(first, "LOGIN_FAILED")) == 2


async def test_person_in_two_organisations_sees_only_the_chosen_one(make_org, client_for):
    first, second = await make_org("A"), await make_org("B")
    person = await first.member("analyst", ("IT",))
    await second.member("viewer", ("HR",), email=person.email)
    client = client_for()
    choice = (await sign_in(client, person.email)).json()
    assert [o["name"] for o in choice["organisations"]] == ["A", "B"]
    assert (await client.get("/api/auth/me")).status_code == 401
    body = {"challenge": choice["challenge"], "tenant_id": str(second.id)}
    done = await client.post("/api/auth/select-organisation", json=body)
    assert done.json() == {"status": "ok", "role": "viewer", "tenant_id": str(second.id)}
    me = (await client.get("/api/auth/me")).json()
    assert (me["tenant_name"], me["role"], [d["name"] for d in me["departments"]]) == ("B", "viewer", ["HR"])
    assert (await client.post("/api/auth/select-organisation", json=body)).status_code == 401
    direct = await sign_in(client_for(), person.email, tenant_id=str(first.id))
    assert direct.json()["role"] == "analyst"


async def test_cannot_choose_someone_elses_organisation(make_org, client_for):
    first, second, other = await make_org("A"), await make_org("B"), await make_org("C")
    person = await first.member()
    await second.member(email=person.email)
    client = client_for()
    choice = (await sign_in(client, person.email)).json()
    body = {"challenge": choice["challenge"], "tenant_id": str(other.id)}
    assert (await client.post("/api/auth/select-organisation", json=body)).status_code == 401
    assert (await sign_in(client, person.email, tenant_id=str(other.id))).status_code == 401


@pytest.mark.parametrize(
    "policy,role,needed",
    [
        ("off", "admin", False),
        ("admins", "viewer", False),
        ("admins", "admin", True),
        ("everyone", "viewer", True),
    ],
)
async def test_mfa_policy(org, client_for, policy, role, needed):
    await org.set(mfa_policy=policy)
    person = await org.member(role)
    response = await sign_in(client_for(), person.email)
    assert response.json()["status"] == ("mfa_setup_required" if needed else "ok")
    assert (ACCESS_COOKIE in response.cookies) is not needed


async def test_mfa_setup_codes_and_recovery(org, client_for):
    person = await org.member("admin", all_departments=True)
    client = client_for()
    challenge = (await sign_in(client, person.email)).json()["challenge"]
    start = (await client.post("/api/auth/mfa/setup", json={"challenge": challenge})).json()
    assert start["otpauth_uri"].startswith("otpauth://")
    bad = await client.post("/api/auth/mfa/setup", json={"challenge": challenge, "code": "000000"})
    assert bad.status_code == 401
    code = totp(start["secret"])
    done = await client.post("/api/auth/mfa/setup", json={"challenge": challenge, "code": code})
    recovery = done.json()["recovery_codes"]
    assert len(recovery) == 10 and ACCESS_COOKIE in done.cookies
    async with identity_session() as db:
        account = await db.scalar(select(Account).where(Account.email == person.email))
        assert start["secret"] not in account.mfa_secret
        assert recovery[0] not in account.recovery_code_hashes

    async def verify(value):
        step = (await sign_in(client_for(), person.email)).json()
        assert step["status"] == "mfa_required"
        return await client_for().post(
            "/api/auth/mfa/verify", json={"challenge": step["challenge"], "code": value}
        )

    assert (await verify(code)).status_code == 401, "a code works once"
    assert (await verify(totp(start["secret"], 1))).json()["status"] == "ok"
    assert (await verify(recovery[0].upper())).json()["status"] == "ok"
    assert (await verify(recovery[0])).status_code == 401, "a recovery code works once"


async def test_wrong_mfa_codes_lock_the_account_even_with_new_challenges(org, client_for):
    person = await org.member("admin", all_departments=True)
    async with identity_session() as db:
        from app.core.security import encrypt_secret
        from app.services.mfa import new_secret

        await db.execute(
            update(Account)
            .where(Account.email == person.email)
            .values(mfa_secret=encrypt_secret(new_secret()))
        )
        await db.commit()
    client = client_for()
    for _ in range(5):
        step = (await sign_in(client, person.email)).json()
        await client.post("/api/auth/mfa/verify", json={"challenge": step["challenge"], "code": "000000"})
    assert (await sign_in(client, person.email)).status_code == 401


async def test_signed_in_person_can_set_up_mfa(org, client_for):
    client = client_for(await org.member())
    start = (await client.post("/api/auth/mfa/setup", json={})).json()
    done = await client.post("/api/auth/mfa/setup", json={"code": totp(start["secret"])})
    assert len(done.json()["recovery_codes"]) == 10
    assert (await client.get("/api/auth/me")).json()["mfa_enabled"] is True
    assert (await client.post("/api/auth/mfa/setup", json={})).status_code == 409


# ---------------------------------------------------------------- sessions


async def test_refresh_rotates_and_reuse_ends_the_session(org, client_for):
    client = client_for()
    await sign_in(client, (await org.member()).email)
    old = client.cookies[REFRESH_COOKIE]
    renewed = await client.post("/api/auth/refresh")
    assert renewed.status_code == 200 and client.cookies[REFRESH_COOKIE] != old
    assert_no_token(renewed)
    async with make_client({REFRESH_COOKIE: old}) as second_tab:
        assert (await second_tab.post("/api/auth/refresh")).status_code == 200, "a short grace for other tabs"
    async with identity_session() as db:
        await db.execute(
            update(AuthSession)
            .where(AuthSession.previous_token_hash.is_not(None))
            .values(rotated_at=utcnow() - timedelta(minutes=5))
        )
        await db.commit()
    async with make_client({REFRESH_COOKIE: old}) as thief:
        assert (await thief.post("/api/auth/refresh")).status_code == 401
    assert (await client.get("/api/auth/me")).status_code == 401
    assert await events(org, "SESSION_REUSE_BLOCKED")


async def test_logout_ends_the_session_on_the_server(org, client_for):
    client = client_for()
    await sign_in(client, (await org.member()).email)
    stolen = dict(client.cookies)
    assert (await client.post("/api/auth/logout")).status_code == 200
    async with make_client(stolen) as thief:
        assert (await thief.get("/api/auth/me")).status_code == 401
        assert (await thief.post("/api/auth/refresh")).status_code == 401


async def test_changes_need_the_cross_site_header(org, client_for):
    client = client_for(await org.member())
    for headers in ({"X-CSRF-Token": "wrong"}, {"X-CSRF-Token": ""}, {"Origin": "https://evil.test"}):
        assert (await client.post("/api/auth/logout", headers=headers)).status_code == 403
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_first_response_sets_a_readable_csrf_cookie(client_for):
    client = client_for()
    client.cookies.clear()
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    header = next(h for h in response.headers.get_list("set-cookie") if h.startswith(CSRF_COOKIE))
    assert "HttpOnly" not in header and "Secure" in header


# ---------------------------------------------------------------- invites and resets


async def invite(client_for, org, email, role="viewer"):
    admin = await org.member("admin", all_departments=True)
    hr = str(org.departments["HR"].id)
    return await client_for(admin).post(
        "/api/organisation/users", json={"email": email, "role": role, "department_ids": [hr]}
    )


async def accept(client, token, password):
    return await client.post("/api/auth/invite/accept", json={"token": token, "password": password})


async def test_invite_sets_a_password_once(org, client_for, outbox):
    created = await invite(client_for, org, "New@Example.com")
    assert created.status_code == 201 and created.json()["status"] == "invited"
    client = client_for()
    assert (await sign_in(client, "new@example.com", NEW_PASSWORD)).status_code == 401
    await drain()
    token = token_from(outbox[0])
    async with identity_session() as db:
        stored = await db.scalar(select(Invite))
        assert stored.token_hash != token and stored.expires_at > utcnow() + timedelta(hours=71)
    assert (await accept(client, token, "short")).status_code == 400
    assert (await accept(client, token, NEW_PASSWORD)).status_code == 200
    assert (await accept(client, token, NEW_PASSWORD + "2")).status_code == 400
    assert (await sign_in(client, "new@example.com", NEW_PASSWORD)).json()["status"] == "ok"


async def test_expired_invite_is_refused(org, client_for, outbox):
    await invite(client_for, org, "new@example.com")
    await drain()
    async with identity_session() as db:
        await db.execute(update(Invite).values(expires_at=utcnow()))
        await db.commit()
    assert (await accept(client_for(), token_from(outbox[0]), NEW_PASSWORD)).status_code == 400


async def test_invite_never_changes_an_existing_password_or_reveals_the_account(make_org, client_for, outbox):
    first, second = await make_org("A"), await make_org("B")
    person = await first.member()
    known = await invite(client_for, second, person.email)
    fresh = await invite(client_for, second, "fresh@example.com")
    assert known.status_code == fresh.status_code == 201
    assert known.json().keys() == fresh.json().keys() and known.json()["status"] == fresh.json()["status"]
    await drain()
    token = token_from(next(m for m in outbox if m["to"] == [person.email]))
    client = client_for()
    assert (await accept(client, token, NEW_PASSWORD)).status_code == 400
    assert (await sign_in(client, person.email, NEW_PASSWORD)).status_code == 401
    assert (await accept(client, token, PASSWORD)).status_code == 200
    assert (await sign_in(client, person.email)).json()["status"] == "choose_organisation"


async def test_reset_applies_everywhere_once_and_ends_sessions(make_org, client_for, outbox):
    first, second = await make_org("A"), await make_org("B")
    person = await first.member()
    elsewhere = await second.member(email=person.email)
    signed_in = client_for(elsewhere)
    assert (await signed_in.get("/api/auth/me")).status_code == 200
    client = client_for()
    known = await client.post("/api/auth/forgot", json={"email": person.email})
    unknown = await client.post("/api/auth/forgot", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
    await drain()
    assert len(outbox) == 1
    token = token_from(outbox[0])
    async with identity_session() as db:
        assert (await db.scalar(select(ResetToken))).expires_at < utcnow() + timedelta(minutes=31)
    body = {"token": token, "password": NEW_PASSWORD}
    assert (await client.post("/api/auth/reset", json=body)).status_code == 200
    assert (await client.post("/api/auth/reset", json=body)).status_code == 400
    assert (await signed_in.get("/api/auth/me")).status_code == 401
    assert (await sign_in(client, person.email)).status_code == 401
    for org in (first, second):
        step = await sign_in(client_for(), person.email, NEW_PASSWORD, tenant_id=str(org.id))
        assert step.json()["status"] == "ok"
        assert await events(org, "PASSWORD_RESET")


async def test_queue_never_holds_a_usable_token(org, client_for, outbox):
    from app.db.models import Job

    await invite(client_for, org, "new@example.com")
    await drain()
    async with identity_session() as db:
        job = await db.scalar(select(Job).where(Job.type == "email"))
    assert token_from(outbox[0]) not in str(job.payload) and job.status == "done"


# ---------------------------------------------------------------- Google


async def test_google_needs_permission_an_invite_and_mfa(make_org, client_for):
    org, other = await make_org("A"), await make_org("B")
    person = await org.member("admin", all_departments=True)
    await other.member(email=person.email)
    with pytest.raises(Exception, match="incorrect"):
        await google_sign_in.sign_in_verified(person.email, None)
    await org.set(google_login=True)
    step = await google_sign_in.sign_in_verified(person.email, None)
    assert step.status == "mfa_setup_required" and step.cookies is None
    with pytest.raises(Exception, match="incorrect"):
        await google_sign_in.sign_in_verified(person.email, other.id)
    with pytest.raises(Exception, match="incorrect"):
        await google_sign_in.sign_in_verified("stranger@example.com", None)
    async with identity_session() as db:
        assert await db.scalar(select(Account).where(Account.email == "stranger@example.com")) is None


async def test_google_accepts_a_live_invite(org, client_for):
    await org.set(google_login=True)
    await invite(client_for, org, "new@example.com")
    step = await google_sign_in.sign_in_verified("new@example.com", None)
    assert step.status == "ok"
    async with identity_session() as db:
        assert (
            await db.scalar(select(Account).where(Account.email == "new@example.com"))
        ).hashed_password is None
        assert (await db.scalar(select(Invite))).used_at is not None


async def test_google_callback_checks_state_nonce_and_verified_email(org, client_for, monkeypatch):
    await org.set(google_login=True)
    person = await org.member()
    monkeypatch.setattr(get_settings(), "google_client_id", "client")
    claims = {"email": person.email, "email_verified": True}

    async def exchange(code, verifier):
        return claims

    monkeypatch.setattr(google_sign_in, "exchange_code", exchange)
    client = client_for()
    from urllib.parse import parse_qs, urlparse

    async def attempt(state=None, **changes):
        start = await client.get("/api/auth/google/start")
        query = parse_qs(urlparse(start.headers["location"]).query)
        assert query["code_challenge_method"] == ["S256"]
        claims.update({"nonce": query["nonce"][0], "email_verified": True} | changes)
        params = {"code": "abc", "state": state or query["state"][0]}
        return await client.get("/api/auth/google/callback", params=params)

    assert (await attempt(state="forged")).status_code == 401
    assert (await attempt(nonce="other")).status_code == 401
    assert (await attempt(email_verified=False)).status_code == 401
    assert (await attempt()).json()["status"] == "ok"
    assert (await client.get("/api/auth/me")).status_code == 200


# ---------------------------------------------------------------- changes apply at once


@pytest.mark.parametrize("change", ["disable", "suspend", "foreign_session"])
async def test_access_ends_on_the_next_request(make_org, client_for, change):
    org = await make_org()
    person = await org.member()
    client = client_for(person)
    assert (await client.get("/api/auth/me")).status_code == 200
    async with identity_session() as db:
        if change == "disable":
            await db.execute(update(User).where(User.id == person.user.id).values(status="disabled"))
        elif change == "suspend":
            tenant = await db.get(type(org.tenant), org.id)
            tenant.status = "suspended"
        else:
            await db.execute(update(AuthSession).values(id=uuid.uuid4()))
        await db.commit()
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_validation_errors_do_not_repeat_the_password(client_for):
    response = await client_for().post(
        "/api/auth/login", json={"email": "not-an-email", "password": "hunter2-hunter2"}
    )
    assert response.status_code == 400 and isinstance(response.json()["detail"], str)
    assert "hunter2" not in response.text
