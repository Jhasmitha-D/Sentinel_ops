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

The demo accounts are listed in `backend/scripts/seed.py`. The platform admin is `platform@example.com` with the password `local-platform-password`. Platform admins and, by default, organisation Admins set up an authenticator app at the first sign-in.

Stop with `Ctrl+C`. To also delete the local data, run `docker compose -f infra/local/docker-compose.yml down --volumes`.

### AI answers

By default the app uses fixed offline answers, so it needs no key and costs nothing. To use a real provider, create `backend/.env` from `backend/.env.example`, set the key, and start with `AI_PROVIDER_FAKE=false` in front of the command. Then choose the matching AI mode under Organisation, Settings.

**LM Studio** runs on your computer, outside Docker:

1. In LM Studio, load a chat model that supports tool calls and an embedding model, then start the local server and allow connections from the network.
2. In `backend/.env`, set `LM_STUDIO_BASE_URL=http://host.docker.internal:1234/v1` and the three `LM_STUDIO_...MODEL` names.
3. Start with `AI_PROVIDER_FAKE=false` and choose "Free: LM Studio" in the settings.

LM Studio is refused outside development.

### Optional parts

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

## Images

The web app's API address is fixed when the image is built:

```sh
docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.com frontend
docker build backend    # API; the worker runs the same image with: python -m app.worker
```

## Where things are

Design section 3 fixes the folder for every file, and CI fails on a file outside it. Each pull request runs Ruff, the backend tests on PostgreSQL with pgvector, the frontend checks, browser tests, and scans for secrets and vulnerable dependencies.
