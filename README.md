# SentinelOps AI

Answers HR, IT, cloud cost and security questions from an organisation's own documents, with strict separation between organisations, departments and roles. The approved design, version 2.1, is the source of truth; [DECISIONS.md](DECISIONS.md) records the choices made while building.

## Run it locally

You need Docker with Compose. From the repository root:

```sh
docker compose -f infra/local/docker-compose.yml up --build
```

This starts PostgreSQL with pgvector, creates the tables and demo data, then starts the API, the worker, the web app and a test mail server.

| What | Address |
| --- | --- |
| Web app | http://localhost:3000 |
| Platform admin | http://localhost:3000/platform/login |
| API documentation | http://localhost:8000/docs |
| Every email the app sends | http://localhost:8025 |

Sign in as `admin@acme.example`, `hr-admin@acme.example`, `analyst@acme.example` or `viewer@acme.example`, or as `both@shared.example`, who belongs to two organisations. The password is `demo-password-2027`. The platform admin is `platform@example.com` with the password `local-platform-password`. Platform admins and, by default, Admins of new organisations set up an authenticator app at the first sign-in.

The demo has three organisations: Acme, Globex and Initech. Globex and Initech have the same accounts under `globex.example` and `initech.example`. To add 20 more people at every level, with documents, run `python backend/scripts/add_test_users.py` while the app runs; it prints their logins and checks that nobody sees another organisation's data.

Stop with `Ctrl+C`. To also delete the local data, run `docker compose -f infra/local/docker-compose.yml down --volumes`.

### See code changes at once

Add a second file to the start command. Changes to the web app, the API and the worker, also those from `git pull`, then show within seconds and the data stays:

```sh
docker compose -f infra/local/docker-compose.yml -f infra/local/docker-compose.dev.yml up --build
```

Pages open more slowly the first time. Run the command again after changes to packages, Dockerfiles or database migrations.

### AI answers

By default the app uses fixed offline answers that start with "Test answer", so it needs no key and costs nothing. To use a real provider:

1. Create `backend/.env` from `backend/.env.example` and set the key. Docker Compose sets the database, mail and secret values itself.
2. Delete the local data if you used the offline answers before, because their search index does not fit a real provider: `docker compose -f infra/local/docker-compose.yml down --volumes`.
3. Start with the offline answers switched off:

   ```sh
   # Windows PowerShell
   $env:AI_PROVIDER_FAKE="false"; docker compose -f infra/local/docker-compose.yml up --build
   # macOS and Linux
   AI_PROVIDER_FAKE=false docker compose -f infra/local/docker-compose.yml up --build
   ```

4. Choose the matching AI mode under Organisation, Settings.

**LM Studio** runs on your computer, outside Docker:

1. In LM Studio, load a chat model that supports tool calls and an embedding model with 768 values, such as nomic-embed-text-v1.5, then start the local server and allow connections from the network.
2. In `backend/.env`, set `LM_STUDIO_BASE_URL=http://host.docker.internal:1234/v1` and the three `LM_STUDIO_...MODEL` names.
3. Start with `AI_PROVIDER_FAKE=false` and choose "Free: LM Studio" in the settings.

LM Studio is refused outside development.

### Optional parts

In PowerShell, set a variable first, as shown above, instead of writing it in front of the command.

| Part | Start with |
| --- | --- |
| Malware scanning (ClamAV needs about 3 GB of memory) | `CLAMAV_HOST=clamav:3310 docker compose -f infra/local/docker-compose.yml --profile scan up --build` |
| Blob Storage emulator | `FILE_STORAGE=both docker compose -f infra/local/docker-compose.yml --profile blob up --build` |

## Work on the code

**Backend** needs Python 3.11, Tesseract with English, Hindi and Tamil, and PostgreSQL 16 with pgvector (`docker compose -f infra/local/docker-compose.yml up database` is enough).

```sh
cd backend
pip install -e ".[dev]"
ruff check app tests
pytest
```

The tests create their own database and never call a paid service.

**Frontend** needs Node 22.

```sh
cd frontend
npm ci
npm run mock    # a mock API on port 8000, in its own terminal
npm run dev     # http://localhost:3000
npm run lint && npm test
npm run e2e     # browser tests against the mock API
```

Mock accounts are in `frontend/tests/mock/data.ts`. Every text on screen is in `frontend/src/locales/`; a test fails if Hindi or Tamil misses a key.

## Acceptance tests

Every item of design sections 19 and 27 and the tests that prove it. Names are in `backend/tests/`, `backend/tests/acceptance/` or `frontend/tests/e2e/`.

| Section 19 | Tests |
| --- | --- |
| All Part 3 tests | `test_redteam_llm.py`, `test_audit.py` |
| No document crosses an organisation, department or level; old versions only for organisation-wide Admins | `test_no_document_crosses_department_level_or_organisation`, `test_documents_by_organisation_department_level_and_version`, `test_versions`, `test_document_is_found_only_by_permitted_people` |
| A cap blocks only its own organisation and only the platform admin changes it | `test_platform_cap_blocks_everyone_and_an_organisation_cap_only_itself`, `test_role_matrix`, `test_cap_change_is_logged` |
| Grant removal works on the next request; nobody grants themselves | `test_grant_removal_works_on_the_next_request`, `test_nobody_changes_their_own_grants_role_or_status`, `test_people_cannot_grant_themselves` |
| Viewers have no FinOps or audit log; Analysts never see entries without a department | `test_viewer_cannot_bind_finops_tools`, `test_role_matrix`, `test_visibility_by_department`, `test_row_security_hides_entries_without_a_department` |
| Spend switches at 80 percent and blocks at the limit, also in parallel | `test_switch_at_80_percent`, `test_block_before_a_limit_is_passed`, `test_parallel_requests_cannot_pass_a_limit_together` |
| Invites and reset links work once; MFA also after Google login | `test_invite_sets_a_password_once`, `test_invite_and_reset_links_work_once`, `test_mfa_policy`, `test_google_needs_permission_an_invite_and_mfa` |
| Old versions never appear in answers | `test_old_versions_are_never_used_in_answers` |
| Malware scanning on and off | `test_malware_scanning` |
| Injections in three languages, safety check on and off | `test_injections_are_blocked` |
| A person in two organisations; one reset for both | `test_person_in_two_organisations_sees_only_the_chosen_one`, `test_reset_applies_everywhere_once_and_ends_sessions` |
| Load test with 100 users | `test_100_people_at_once` |
| Free and LM Studio modes stay free and private; switching never mixes vectors | `test_free_mode_makes_no_paid_call`, `test_free_mode_reads_scans_with_tesseract_only`, `test_lm_studio_sends_nothing_to_external_providers`, `test_production_refuses_development_providers`, `test_switching_to_paid_keeps_the_old_index_until_the_new_one_is_ready`, `test_a_provider_switch_during_processing_never_mislabels_vectors` |
| Folder structure | CI job `structure-and-secrets` |

| Section 27 | Tests |
| --- | --- |
| Setup | `test_ai_stays_off_until_setup_is_complete`, `test_no_ai_before_setup` |
| Login | `test_login.py`, `test_no_session_token_in_any_body`, `tokens.spec.ts` |
| Permissions | `test_every_route_is_covered`, `test_role_matrix`, `test_identifiers_of_another_organisation_are_hidden` |
| Documents | `test_word_and_scanned_pdf`, `test_files_are_held_while_the_scanner_is_down`, `test_archive_and_permanent_delete`, `test_versions`, `test_save_read_delete` |
| Chat | `test_answer_with_citations_and_proof`, `test_refusals_before_the_stream_starts`, `test_history_off_uses_resent_turns_and_stores_nothing`, `test_harmful_resent_turns_are_blocked`, `test_follow_ups_and_forged_turns_with_history_off`, `test_no_text_before_the_output_checks`, `test_answer_comes_once_and_only_after_the_checks` |
| Personal data | `test_personal_data_never_reaches_openai`, `test_policy_types_and_approved_contacts` |
| Spend | `test_daily_limit_resets_at_the_organisations_midnight`, `test_platform_cap_blocks_everyone_and_an_organisation_cap_only_itself`, `test_reindexing_ignores_the_daily_limit_but_not_the_cap` |
| Incident | `test_incident_exists_and_is_emailed_only_after_confirm`, `test_an_incident_is_only_a_draft_until_the_button`, `test_confirm_sends_one_email_however_often_it_is_pressed`, `test_failed_email_is_visible_to_admins` |
| Audit | `test_tampering_is_detected`, `test_visibility_by_department`, `test_row_security_hides_entries_without_a_department` |
| Access requests | `test_platform_access_needs_approval_and_ends`, `test_row_security_ends_expired_access` |
| Offboarding | `test_offboarding.py` |
| Providers | `test_routing_uses_the_playbook_and_the_question`, `test_lm_studio_works_in_development_only` |

`backend/tests/acceptance/` and `frontend/tests/e2e/real.spec.ts` need the running application from "Run it locally", on fresh data:

```sh
cd backend && ACCEPTANCE_API_URL=http://localhost:8000 pytest tests/acceptance
cd frontend && E2E_BASE_URL=http://localhost:3000 npm run e2e
```

**Paused with the deployment:** storage in a real Azure account (tested with the emulator), Azure Document Intelligence (tested with simulated replies), hosted ClamAV (tested with simulated scanner replies), Key Vault, real email delivery and the restore test. Real OpenAI and Gemini answers are not tested either, because tests never call paid services.

## Images

The web app's API address is fixed when the image is built:

```sh
docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.com frontend
docker build backend    # API; the worker runs the same image with: python -m app.worker
```

Behind a proxy, set `FORWARDED_ALLOW_IPS` on the API to the proxy's address, because sign-in limits count per client address.

## Where things are

Design section 3 fixes the folder for every file, and CI fails on a file outside it. Each pull request runs Ruff, the backend tests on PostgreSQL with pgvector, the frontend checks, browser tests, and scans for secrets and vulnerable dependencies.
