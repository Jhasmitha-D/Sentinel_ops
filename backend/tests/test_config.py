import logging
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings

SAFE = {
    "app_env": "production",
    "database_url": "postgresql://app@db/x",
    "jwt_secret": "a" * 40,
    "audit_hmac_key": "b" * 40,
    "encryption_key": "dGVzdC1lbmNyeXB0aW9uLWtleS0zMi1ieXRlcyEhISE=",
    "allowed_origins": "https://app.example.com",
    "platform_admin_email": "p@example.com",
    "file_storage": "blob",
    "blob_account_url": "https://x.blob.core.windows.net",
    "openai_api_key": "key",
    "smtp_host": "mail",
    "smtp_from": "a@example.com",
    "app_domain": "app.example.com",
    "cookie_domain": "example.com",
}


def build(**changes) -> Settings:
    return Settings(_env_file=None, **(SAFE | changes))


def test_sample_settings_have_no_comment_after_a_value():
    """Docker Compose reads a comment after an empty value as the value, which breaks cookies and links."""
    lines = (Path(__file__).parents[1] / ".env.example").read_text().splitlines()
    assert [line for line in lines if not line.startswith("#") and " #" in line] == []


def test_safe_production_settings_start():
    settings = build()
    assert settings.secure_cookies and settings.database_url.startswith("postgresql+asyncpg://")


@pytest.mark.parametrize(
    "changes",
    [
        {"file_storage": "local"},
        {"file_storage": "both"},
        {"lm_studio_base_url": "http://localhost:1234/v1"},
        {"allowed_origins": "*"},
        {"allowed_origins": "http://app.example.com"},
        {"smtp_host": ""},
        {"jwt_secret": "short"},
        {"encryption_key": "not a key"},
    ],
)
def test_unsafe_production_settings_stop_the_start(changes):
    with pytest.raises(ValidationError):
        build(**changes)


@pytest.mark.parametrize(
    "name", ["APP_ENV", "DATABASE_URL", "JWT_SECRET", "AUDIT_HMAC_KEY", "ENCRYPTION_KEY", "ALLOWED_ORIGINS"]
)
def test_missing_required_value_stops_the_start(monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(ValidationError, match=name.lower()):
        Settings(_env_file=None)


def test_example_file_lists_every_setting():
    from pathlib import Path

    example = (Path(__file__).parent.parent / ".env.example").read_text()
    missing = [f.upper() for f in Settings.model_fields if f"\n{f.upper()}=" not in example]
    assert missing == []


async def test_headers_and_cors(client_for):
    client = client_for()
    response = await client.get("/health")
    assert response.json() == {"status": "healthy"}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Access-Control-Allow-Origin"] == "https://app.test"
    assert (await client.get("/health/ready")).json() == {"status": "ready"}
    ask = {"Access-Control-Request-Method": "PATCH", "Access-Control-Request-Headers": "x-csrf-token"}
    allowed = await client.options("/api/auth/me", headers=ask)
    assert allowed.status_code == 200 and "PUT" in allowed.headers["Access-Control-Allow-Methods"]
    refused = await client.options("/api/auth/me", headers=ask | {"Origin": "https://evil.test"})
    assert "Access-Control-Allow-Origin" not in refused.headers


async def test_unexpected_errors_reveal_nothing(client_for, monkeypatch, caplog):
    async def explode(*_):
        raise RuntimeError("secret detail bob@example.com")

    monkeypatch.setattr("app.services.identity.login", explode)
    with caplog.at_level(logging.ERROR):
        response = await client_for().post(
            "/api/auth/login", json={"email": "a@example.com", "password": "x"}
        )
    assert response.status_code == 500 and "secret" not in response.text
    assert response.headers["X-Frame-Options"] == "DENY" and "bob@" not in caplog.text
