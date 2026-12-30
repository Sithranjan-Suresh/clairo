# CLΔIRO

CLAIRO helps a medical practice respond to denied insurance claims. Upload a denial letter as a PDF and it pulls out the claim details, scores the denial risk, finds the insurer's policy, and drafts an appeal letter that cites it. A person reviews the letter before it goes out.

**[Try the live demo](https://clairo-claims.vercel.app)** or read the [API docs](https://clairo-4bgp.onrender.com/docs). Both run on free hosting. The API goes to sleep when nobody is using it, so the first request can take up to a minute. Every account can see the shared demo claims.

Built by a team of two. [Sithranjan Suresh](https://github.com/Sithranjan-Suresh) did the backend.

## What it does

- **Denial letters:** reads the PDF, extracts the payer, patient ID, procedure codes, amounts and denial reason, and sorts the denial into one of six types. You can correct any field, and later appeals use your corrections.
- **Risk score:** 0 to 100. Up to 60 points come from fixed rules (prior authorization, code bundling, stricter payers, incomplete notes) and up to 40 from a language model's review of the documentation. If the model is unavailable, the claim gets a neutral 20 of 40 and a note asking for manual review.
- **Appeal letters:** drafted from the claim and the policy sections it retrieved, with the sources listed. You can edit the letter and export it as a PDF.
- **Prior authorization:** compares clinical notes or uploaded documents with the payer's policy and lists which requirements are met, missing or unclear.
- **Claims:** search, filter and sort, with each claim's risk history, letters and activity.
- **Policies:** browse the indexed policies or search them by meaning.
- **Analytics:** denials by payer, procedure, type and month, plus the total denied.
- **Voice API:** transcribes a spoken request, then scores a claim or reads back your totals.
- **MCP server:** seven tools that let an AI agent run the same steps.
- **Admin:** an audit log, metrics and a demo data reset.

## How it works

```
React client  --HTTPS + JWT-->  FastAPI
                                  |-- PostgreSQL: users, claims, documents, appeals,
                                  |               risk history, audit log, jobs, policies
                                  |-- Chroma: policy search index
                                  |-- Redis (optional): cache and rate-limit counters

Background worker, for each job in PostgreSQL:
  PDF -> extract -> classify -> score
  claim -> find policy sections -> draft appeal
```

### Background jobs

Uploads and appeals call a language model, so they run in the background while the client polls for the result. Jobs are rows in PostgreSQL, claimed with `SELECT ... FOR UPDATE SKIP LOCKED`, so several workers can share the queue without taking the same job. A job is saved in the same transaction as its claim, and the queue needs no extra service.

Temporary failures get two more tries, after 5 and 10 seconds. Permanent ones, such as an unreadable PDF, fail right away with a reason the user can see. If a worker dies mid-job, another picks the job up. A job that keeps killing its worker is eventually marked as failed.

By default the worker is a thread inside the API process. Docker Compose runs it as a separate container.

`scripts/benchmark_queue.py` times how fast separate worker processes empty a queue of 200 jobs on PostgreSQL. Each job is a stand-in that waits half a second, about like an AI call. One worker took 101.5 seconds, four took 25.9 and eight took 13.3 (7.6 times faster). Every job succeeded and none ran twice.

### Finding the right policy

The index holds 22 policy PDFs, split into overlapping chunks of whole sentences and embedded with MiniLM. A search looks through the claim's own payer first, along with the general policies, then ranks the results by meaning and shared keywords. "UnitedHealthcare", "United Healthcare" and "UHC" all count as the same payer. If a payer has no indexed policy, CLAIRO may use another insurer's, and the prompt tells the model to name that insurer.

`scripts/eval_retrieval.py` checks this with 40 made-up denials, each labeled with the one policy PDF that covers it:

| | right policy ranked first | right policy in the top 3 |
|---|---|---|
| plain vector search | 31 of 40 (78%) | 34 of 40 (85%) |
| CLAIRO | 38 of 40 (95%) | 40 of 40 (100%) |

The denials were written for this test, and every one names an insurer in the index. Real letters are messier, so expect lower numbers on them.

### Accounts and access

Passwords are hashed with bcrypt, and logins use JWTs. Users see their own claims and the demo claims. Another user's claim returns a 404. The only admin is the one set through environment variables, so nobody can sign up as an admin.

### Fitting in 512 MB

The first version used `sentence-transformers`, which loads PyTorch, and it ran out of memory on a 512 MB server. The ONNX build of the same MiniLM model produces the same 384-number vectors without PyTorch. Loading it and embedding one sentence takes about 223 MB, against about 920 MB for a PyTorch model of the same size. In a Linux container, the API uses about 240 MB after startup and about 370 MB once it has run searches.

### Speed of policy search

`scripts/benchmark_cache.py` runs 60 different lookups on the real index, once with an empty cache and once with a full one. In a cloud Linux container:

| | mean | median | p95 |
|---|---|---|---|
| empty cache | 49.9 ms | 45.8 ms | 53.4 ms |
| cached in memory | 0.01 ms | 0.01 ms | 0.04 ms |

With Redis, each cached lookup also costs a network round trip. If Redis goes down, the API carries on without the cache.

### Migrations, logs and limits

- Alembic migrations run at startup. Tests cover upgrading an old database without losing rows, and fail if the models and migrations disagree.
- Logs are JSON with a request ID. `/metrics` has Prometheus metrics for requests, model calls, jobs and the cache.
- Uploads are checked for type, contents and size, then saved under a generated name.
- Errors from outside services are logged, and users see a plain message instead.

## Tech stack

| Layer | Tools |
|---|---|
| Frontend | React 19, Vite, Tailwind 4, Recharts, Three.js |
| API | FastAPI, SQLAlchemy 2, Pydantic 2, slowapi |
| Data | PostgreSQL (hosted by [InsForge](https://insforge.dev), with SQLite for local use), Alembic, ChromaDB |
| AI | Groq: `openai/gpt-oss-120b` for text, Whisper large-v3 for voice. MiniLM-L6-v2 on ONNX for search |
| Hosting | Render, Vercel, Docker Compose |
| Checks | pytest, ruff, ESLint, GitHub Actions |

## Run it

### With Docker

```bash
cp .env.example .env            # add GROQ_API_KEY
docker compose up --build
```

The app is at http://localhost:5173 and the API docs are at http://localhost:8000/docs. The first build takes a few minutes because it builds the policy index. To get an admin account, set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `.env`.

### Without Docker

Use Python 3.11.

```bash
cd clairo-backend
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                 # add GROQ_API_KEY
python run_ingest.py                                 # builds the policy index, a few minutes
uvicorn app.main:app --reload                        # also runs migrations and the worker
```

In a second terminal:

```bash
cd clairo-frontend/clairo-frontend
npm install
npm run dev                                          # http://localhost:5173
```

It uses a SQLite file unless you set `INSFORGE_DATABASE_URL`. To get an InsForge connection string, run `npx @insforge/cli login`, then `link`, then `npx @insforge/cli db connection-string`.

### Tests

```bash
cd clairo-backend
pytest -q
TEST_DATABASE_URL=postgresql://user:pw@localhost/clairo_test pytest -q
ruff check .
```

GitHub Actions runs all 161 tests on both SQLite and PostgreSQL on every push, then lints and builds the frontend and builds both Docker images. The language model is mocked, so the tests need no API key and don't measure the quality of its writing.

## API

Everything except `/`, `/health`, `/auth/register` and `/auth/login` needs `Authorization: Bearer <token>`. The full reference is at `/docs`.

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | returns a token and the user |
| GET | `/auth/me` | current user |
| POST | `/claims` | PDF upload. Returns `202` with a claim ID and job ID |
| GET | `/claims` | search, filter, sort and paginate |
| GET, PATCH | `/claims/{id}` | read a claim, or correct its extracted fields |
| POST | `/claims/{id}/analyze`, `/claims/{id}/appeal` | starts a job. Owner or admin only |
| GET | `/claims/{id}/audit` | claim activity |
| GET | `/jobs/{id}` | `queued`, `running`, `succeeded` or `failed` |
| GET | `/policies`, `/policies/search?q=` | list or search policies |
| GET | `/analytics/summary`, `/by-payer`, `/by-cpt`, `/by-classification`, `/by-month` | your claims plus the demo data |
| POST | `/analytics/seed` | admin. Resets the demo claims only |
| POST | `/risk/score-claim`, `/risk/score-queue` | score without saving. Up to 25 claims in a queue |
| GET | `/rag/retrieve` | policy sections for a claim |
| POST | `/appeal/generate-from-claim`, `/export/export-pdf`, `/export/viability` | draft, export or rate an appeal without saving |
| POST | `/api/prior-auth-check`, `/api/prior-auth-check-documents` | prior authorization check |
| POST | `/voice/process` | spoken request |
| GET, POST | `/insforge/status`, `/insforge/live-claims`, `/insforge/agent-run` | database status, latest claims, questions about your claims |
| GET | `/audit-logs`, `/metrics` | admin |

The default limit is 120 requests a minute. Searches, logins, sign-ups and anything that calls the language model have lower limits, between 3 and 30. Going over returns a `429`.

## MCP server

`clairo-backend/mcp_server.py` gives MCP clients seven tools over stdio: `score_claim`, `generate_appeal`, `retrieve_policy`, `check_appeal_viability`, `get_analytics_summary`, `insforge_query` and `run_full_pipeline`.

```bash
cd clairo-backend
export CLAIRO_API_BASE_URL=http://127.0.0.1:8000     # the deployed API if unset
export CLAIRO_API_TOKEN=<token from POST /auth/login>
npx @modelcontextprotocol/inspector python mcp_server.py
```

## Configuration

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | required for every AI feature |
| `INSFORGE_DATABASE_URL` or `DATABASE_URL` | PostgreSQL. SQLite if unset |
| `JWT_SECRET` | signs logins. Set it in production, or every restart signs everyone out |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | creates the admin account at startup |
| `ADMIN_API_KEY` | lets scripts call `/metrics` and `/analytics/seed` |
| `REDIS_URL` | shared cache and rate limits |
| `CORS_ORIGINS` | more allowed frontend addresses. Vercel, Netlify, Render and Railway domains already work |
| `GROQ_CHAT_MODEL` | use a different chat model |
| `WORKER_ENABLED`, `AUTO_MIGRATE`, `ALLOW_REGISTRATION`, `LOG_LEVEL`, `LOG_JSON`, `JWT_EXPIRE_MINUTES` | see `.env.example` |
| `VITE_API_URL` | API address, set when building the frontend. `VITE_*` values are public, so never put a secret in one |

## Deploying

For the API, create a Render web service from this repo with the root folder `clairo-backend`. Use the settings in `render.yaml`, then fill in `GROQ_API_KEY`, `INSFORGE_DATABASE_URL`, `ADMIN_EMAIL` and `ADMIN_PASSWORD`.

For the frontend, create a Vercel project with the root folder `clairo-frontend/clairo-frontend` and set `VITE_API_URL` to the API address.

GitHub Actions can also deploy after the checks pass on `main`. It needs the repo secret `RENDER_DEPLOY_HOOK_URL` for the API, and `VERCEL_TOKEN`, `VERCEL_ORG_ID` and `VERCEL_PROJECT_ID` for the frontend. Without them it skips that step.

## Known limits

- It is not HIPAA compliant. Don't upload real patient data.
- Scanned PDFs aren't supported because there is no OCR. They fail with a clear message.
- The appeal strength rating is a rule of thumb. CLAIRO has no data on which appeals won.
- Uploaded PDFs are stored on local disk, so the API and worker have to share a volume.
- A login stays valid until it expires. There is no way to revoke one early.

## Policies in the index

The 22 PDFs come from UHC, Aetna, BCBS of Texas, Arkansas BCBS, Excellus BCBS, Cigna, eviCore, Medicare, CHPW, Centene/Health Net, Molina, Kaiser Permanente, Carelon, Humana and Florida Medicaid. To add one, put the PDF in `clairo-backend/app/data/policies/`, add a line to `run_ingest.py` and run it again.

## Project layout

```
clairo-backend/
  app/routes/          HTTP endpoints
  app/services/        claims, risk, appeals, prior auth, analytics, PDF export
  app/repositories/    database queries
  app/models/          one file per table
  app/jobs/            background worker
  app/rag/             policy index and search
  app/security/        passwords, tokens, access checks
  alembic/versions/    migrations
  tests/
  mcp_server.py
clairo-frontend/clairo-frontend/src/
```
