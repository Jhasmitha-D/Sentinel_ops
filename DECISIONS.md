# Decisions

The approved design (SentinelOps AI Parts 1 and 2, version 2.1) is the source of truth. This file
records its defaults, the additions it needed, and the choices made where it left something open.

## Approved defaults (design section 28)

| No. | Item | Answer |
| --- | --- | --- |
| 1 | Redact personal data before OpenAI, for new organisations | On |
| 2 | Block OpenAI vision OCR while that redaction is on | Yes |
| 3 | Offboarding choices | Export then delete, delete now, or keep until a set date; the export goes to the organisation's Admin |
| 4 | Lockout for a person in several organisations | The strictest values apply |
| 5 | Earlier turns resent when history is off | 3 questions and answers |
| 6 | Unconfirmed incident draft expires after | 30 minutes |
| 7 | SMTP details, domain and DNS access | Supplied by the owner at deployment |
| 8 | Contract terms and legal duties at offboarding | Recorded for each organisation when it is created |
| 9 | Live FinOps data source | Decided later; version 1 uses sample data |

## Additions the design needed

| Need | Added |
| --- | --- |
| Platform admin sign-in | `POST /api/platform/auth/login`, `/mfa/setup`, `/mfa/verify`, `/logout`; `GET /api/platform/auth/me`; a separate cookie. MFA is always required |
| Organisation choice after Google login | `POST /api/auth/select-organisation` with `challenge` and `tenant_id` |
| Cross-site protection | A readable `csrf_token` cookie, sent back as `X-CSRF-Token` on every change. The first response of any kind sets the cookie |
| Grants by platform admin | `GET /api/platform/organisations/{id}/users`, `PUT /api/platform/organisations/{id}/users/{user_id}/grants` |
| Seeing access requests | `GET /api/organisation/access-requests`, `GET /api/platform/access-requests` |
| Viewing content after approval | `GET /api/platform/organisations/{id}/documents` and `/conversations`; every access is logged |
| Collecting an offboarding export | `GET /api/organisation/export`, organisation-wide Admin only |
| Confirmations in settings | `PATCH settings` accepts `confirm_ai_mode`, `accept_gemini_warning`, `scan_existing_files` |
| Saving the chosen language | `PATCH /api/auth/me` |
| Category names for uploads | `GET /api/organisation/categories` is open to every signed-in person |
| Storage for the above | `platform_settings`, `audit_checkpoints`, `audit_chain_heads`, `auth_sessions`, `login_challenges`; `usage_ledger.status`; `policy_documents.scan_status`, `status_reason`, `filename` |
| Vector columns | `embedding_1536` (OpenAI) and `embedding_768` (Gemini, LM Studio) |

## Choices

- **Database roles.** The application account (`DATABASE_URL`) owns nothing and only switches to
  `sentinel_tenant` (organisation data under row security) or `sentinel_identity` (sign-in, platform
  administration and the queue, with no access to documents or chats). `MIGRATION_DATABASE_URL` is a
  separate owner account, used only by Alembic. The API refuses to start with an unsafe account.
- **Row security and old versions.** The database hides rows that are not current from Viewers and
  Analysts. Department Admins need to update them when adding a version, so the services, not the
  database, keep old versions to organisation-wide Admins.
- **Sessions.** The access cookie lasts 30 minutes. The renewable session ends after 12 hours without
  use and after 7 days at most. Reusing an old refresh token ends the session.
- **Login challenges** are random, single use, valid for 10 minutes and allow 5 wrong codes. They are
  not session tokens. Wrong MFA codes count toward the lockout.
- **Google sign-in** returns to the web page `/google-callback`, which calls the API. Email links open
  `/accept-invite` and `/reset-password`.
- **Audit departments.** An entry stores the person's granted departments and primary department.
  Organisation-level events (settings, grants, users) store none, so only organisation-wide Admins see them.
- **Invited people** who already have an account confirm with their existing password. The Admin gets
  the same answer either way.
- **Environment names.** Model names are per provider: `OPENAI_`, `GEMINI_` and `LM_STUDIO_` before
  `CHAT_MODEL_LOW`, `CHAT_MODEL_STRONG` and `EMBEDDING_MODEL`. Added `MIGRATION_DATABASE_URL`,
  `COOKIE_DOMAIN` and `MODEL_PRICES`. Key Vault values arrive as environment variables.
- **Offboarding.** The export is kept for 30 days for the Admin to collect, then everything is deleted.
  It leaves out private chats, because only their owner may read them. A later decision replaces an
  earlier one. Usage costs stay without any identity, so the platform's monthly total stays correct.
- **Who can read access-request content.** Access lasts at most 30 days, and the Admin can end it early.
- **Client addresses.** Login limits count per address, so the hosted API must trust the ingress proxy
  header (`FORWARDED_ALLOW_IPS` for Uvicorn). Set this at deployment.
