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

## AI and documents

| Need | Added |
| --- | --- |
| Opening an old version's file | `GET /api/documents/{id}/versions/{version}/file`, organisation-wide Admin only; every opening is logged |
| Confirming a removal | `DELETE` on a document takes `?confirm=true` |
| Continuing a stored chat | With history on, a `conversation` event with the id comes just before `answer`, once the turn is stored; `GET /api/chat/conversations/{id}` returns the messages |

- **Models** (official documentation, 1 January 2027): OpenAI `gpt-6-luna` (low cost), `gpt-6.2-sol` (stronger)
  and `text-embedding-3-small` (1536 values); Gemini `gemini-3.5-flash-lite`, `gemini-3.8-flash` and
  `gemini-embedding-2` (768 values). Names are settings. An OpenAI model without a price stops the start.
- **OpenAI chat** uses the Responses API with `store: false`, because current models support tools with
  reasoning only there.
- **Reservations.** One platform-wide lock covers each reservation, because the platform cap is shared. The
  reserved amount counts one token per byte, which no tokenizer exceeds. A call that timed out is charged its
  reservation, because the provider may bill it.
- **Azure OCR** costs are recorded but do not count toward the OpenAI caps.
- **Old index after a provider change.** Free to Paid: the old Gemini index answers until the new one is
  ready, and all personal data is removed from those questions. Paid to Free: the old OpenAI index is not
  searched, because that would be a paid call, so search finds nothing until the new index is ready.
- **New versions** replace the current one only when they are ready. Old versions keep their file and lose
  their search chunks.
- **Policy answers need a source.** If the search finds nothing, the server sends its own "no relevant
  document" message and drops the model's text.
- **HR and IT playbooks** search only documents whose category is mapped to that playbook.
- **Infected uploads** are deleted from storage. The row stays, so the Admin sees the reason.
- **Similarity thresholds** are settings per provider. The Gemini value (0.50) was checked with real embeddings on
  demo documents: right passages scored 0.52 to 0.82 and unrelated ones up to 0.69, so no threshold separates them.
  The model therefore judges the passages and replies NOT_FOUND when none answers, and the server then shows its own
  message without sources. The OpenAI and LM Studio values are still estimates.
- **Sources** list the documents the answer names. If it names none, every passage the model read is listed. The proof
  always covers every passage.
- **Busy models.** If the stronger model fails or takes over 25 seconds, the same provider's lighter model answers.
  The provider itself never changes, and each attempt is reserved and recorded as spending. LM Studio is excluded.
- **Travel and expense questions** ("what can I spend on a hotel?") go to the policy documents, not to cloud spending.
- **AI_PROVIDER_FAKE** gives fixed offline answers for end-to-end and load tests. Production refuses to start with it.

## Interface

Asked for by Dev on 2 January 2027.

- **Colours** are defined only in `frontend/src/app/palette.css`, built from one main teal by Dev's rules. Tailwind's own
  colours are switched off, so a colour outside the palette does not work. The accent marks the one main button.
- **Errors** each have a kind (connection, session, no access, not found, conflict, entry, file, limit, blocked, our
  fault) with its own icon, colours and title. They are all shown by `Problem.tsx`.
- **Status** is always visible: a bar while requests run, a banner while the server is away, a confirmation after a change.
- **Dashboard** is the first page after sign-in. It asks only for what the role may see and loads again when the window
  gets the focus. It does not poll, because that would keep an unattended session alive.
- **File list in CI** also allows `palette.css`, `error.tsx` and `not-found.tsx`.

## Accepted security findings

- **CVE-2026-137940 in Pillow 13.0.0**, accepted by Dev on 1 January 2027. No fixed version exists. It can crash
  programs that use Pillow's `ImageMath`, which neither the app nor its PDF and OCR libraries use. When a fixed
  Pillow is released, upgrade and remove the exception from the CI dependency scan.
