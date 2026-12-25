# Golf Leaderboard API

![CI](https://github.com/jmoon10/golf-leaderboard-api/actions/workflows/ci.yml/badge.svg)

A production-style REST API for managing golf tournaments, hole-by-hole scoring, and live leaderboards—built with **FastAPI**, **SQLAlchemy 2.0**, **PostgreSQL (Neon)**, **Alembic**, **JWT/Argon2id authentication**, **pytest**, **Docker**, and **GitHub Actions CI**.

## Live Demo

- **API Base URL:** https://golf-leaderboard-api-9gdi.onrender.com
- **Interactive Docs (Swagger UI):** https://golf-leaderboard-api-9gdi.onrender.com/docs
- **Sample Leaderboard (`Pinehurst Open`):** https://golf-leaderboard-api-9gdi.onrender.com/tournaments/1/leaderboard
- **Database Health Check:** https://golf-leaderboard-api-9gdi.onrender.com/health/db

> *Hosted on Render's free tier paired with serverless Neon PostgreSQL—the first request after an idle period may take ~30–60 seconds to wake up.*

## Key Engineering Highlights

- **Accurate Leaderboard SQL (`leaderboard.py`):** Uses PostgreSQL CTEs, `SUM(strokes - par)` for `to_par`, `COUNT(...) FILTER (WHERE ...)` for current-round `thru` progress, `RANK()` window functions for competition ties (`T1`, `T1`, `3`), and `CASE` grouping so `CUT` and `WD` players always stay below active contenders (even with a lower score).
- **Filter-Safe Tie Labels:** Computes `tie_count` in SQL *before* applying player `search` or `LIMIT`/`OFFSET`, so searching for a tied leader preserves `"T1"` instead of falsely displaying `"1"`.
- **Atomic Hole-Score Upserts:** Uses PostgreSQL `INSERT ... ON CONFLICT DO UPDATE` on `(entry_id, round_number, hole_number)` so submitting or correcting hole scores happens in a single atomic query.
- **Defense-in-Depth Validation & Database Constraints:** Enforces rules at both the Pydantic v2 layer (`extra="forbid"` to block mass assignment, strict date/hole/stroke checks, duplicate-hole checks) and the PostgreSQL layer (`CheckConstraint` and `UniqueConstraint` across all tables).
- **Authentication & Authorization:** Passwords are hashed with **Argon2id** (`pwdlib[argon2]`) with dummy-hash verification for missing/placeholder accounts. Protected write routes require expiring **PyJWT** bearer tokens and enforce strict resource-owner checks (`403 Forbidden` against cross-account edits / BOLA) plus completed-tournament locks (`409 Conflict`).
- **Operational Hardening:** Explicit `CORS_ORIGINS` allowlist (no wildcard credentials), per-IP `slowapi` rate limiting with reverse-proxy header support (`--proxy-headers`), non-root Docker runtime, pooled vs. direct Neon connection separation, and automated migrations on startup.
- **Isolated Integration Testing & CI:** `pytest` runs against real PostgreSQL inside rolled-back savepoint transactions (`join_transaction_mode="create_savepoint"`), leaving database state spotless. GitHub Actions runs **Ruff** lint/format checks and **Alembic + pytest** against an ephemeral `postgres:17` service container on every push and pull request.

## Tech Stack

| Layer | Tools |
| :--- | :--- |
| **API & Validation** | FastAPI, Pydantic v2, `pydantic-settings`, `email-validator` |
| **Database & ORM** | PostgreSQL (Neon), SQLAlchemy 2.0, `psycopg` v3, Alembic |
| **Auth & Security** | `pwdlib[argon2]`, PyJWT (`HS256`), `OAuth2PasswordBearer`, `slowapi`, CORS |
| **Tooling & Testing** | `uv`, `pytest`, `httpx` (`TestClient`), Ruff |
| **CI/CD & Hosting** | GitHub Actions (`postgres:17` service), Docker, Render |

## Database Schema

All 6 tables are managed via Alembic migrations in `alembic/versions/`:

- **`users`** — organizer accounts (`email` unique/indexed, Argon2id `password_hash`, server-assigned `role`, `created_at`).
- **`tournaments`** — owned events with `CHECK` constraints on dates (`end_date >= start_date`), `total_rounds` (1–4), and `status` (`draft`, `active`, `completed`).
- **`course_holes`** — unique `(tournament_id, hole_number)` layout (`1–18`, `par` `3–5`).
- **`players`** — owner-scoped golfer profiles (`full_name`, optional ISO `country_code`).
- **`tournament_entries`** — unique `(tournament_id, player_id)` roster rows with `status` (`active`, `cut`, `withdrawn`).
- **`hole_scores`** — unique `(entry_id, round_number, hole_number)` records (`round_number` `1–4`, `hole_number` `1–18`, `strokes` `1–15`).

## API Endpoints

| Method | Endpoint | Auth | Rate Limit | Description |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/` | Public | — | Lightweight service health check |
| `GET` | `/health/db` | Public | — | Verifies live PostgreSQL connectivity (`SELECT 1`) |
| `POST` | `/auth/register` | Public | `10/min` | Register a new organizer account (`201`, `409` duplicate) |
| `POST` | `/auth/login` | Public | `10/min` | OAuth2 password form login returning Bearer JWT |
| `GET` | `/users/me` | Bearer | — | Fetch the authenticated user's profile |
| `GET` | `/tournaments` | Public | — | List tournaments sorted by `start_date` desc |
| `GET` | `/tournaments/{tournament_id}/leaderboard` | Public | `60/min` | Computed leaderboard (`?round=`, `?status=`, `?search=`, `?limit=`, `?offset=`) |
| `POST` | `/tournaments` | Bearer | — | Create a tournament with all 18 course holes atomically |
| `PATCH` | `/tournaments/{tournament_id}` | Owner | — | Update tournament metadata/status (`409` once `completed`) |
| `POST` | `/players` | Bearer | — | Create a player owned by the authenticated user |
| `GET` | `/players` | Bearer | — | List players owned by the authenticated user |
| `POST` | `/tournaments/{tournament_id}/entries` | Owner | — | Enter an owned player into an owned tournament |
| `POST` | `/tournaments/{tournament_id}/scores` | Owner | — | Atomically upsert 1–18 hole scores for a round |

### Trying Protected Endpoints

1. Open **`/docs`** in your browser.
2. Call **`POST /auth/register`** with a new email and 8+ character password.
3. Click **Authorize** (top right), enter your email in **`username`** and your password in **`password`**, and sign in.
4. Create a tournament (`POST /tournaments`), add a player (`POST /players`), enter them (`POST /tournaments/{id}/entries`), submit scores (`POST /tournaments/{id}/scores`), and view **`GET /tournaments/{id}/leaderboard`**.

## Project Structure

```text
golf-leaderboard-api/
├── .github/workflows/ci.yml   # Parallel Ruff + Alembic/pytest (Postgres 17) CI
├── alembic/
│   ├── env.py                 # Configured to run migrations via DIRECT_URL + NullPool
│   └── versions/              # Database migration scripts
├── tests/
│   ├── conftest.py            # Savepoint-rolled-back DB session & TestClient fixtures
│   └── test_api.py            # Auth, BOLA, validation, upsert, leaderboard, CORS & rate-limit tests
├── alembic.ini
├── config.py                  # Typed pydantic-settings loader
├── database.py                # Pooled SQLAlchemy engine, SessionLocal & get_db
├── Dockerfile                 # Lean non-root container using uv & proxy-aware uvicorn
├── .dockerignore
├── .env.example               # Safe environment variable template
├── leaderboard.py             # CTE/window-function SQL & display formatting
├── main.py                    # FastAPI app, middleware, rate limiter & routes
├── models.py                  # SQLAlchemy 2.0 ORM models & constraints
├── pyproject.toml             # Dependencies, pytest & Ruff configuration
├── schemas.py                 # Pydantic v2 input/output contracts
├── security.py                # Argon2id hashing, JWT creation/verification & get_current_user
├── seed.py                    # Idempotent sample data loader (Pinehurst Open)
└── uv.lock
```

## Environment Variables

Copy `.env.example` to `.env` for local development (never commit `.env`):

| Variable | Description |
| :--- | :--- |
| `DATABASE_URL` | Pooled PostgreSQL URL (`postgresql+psycopg://...`) used by FastAPI runtime |
| `DIRECT_URL` | Direct (non-pooled) PostgreSQL URL (`postgresql+psycopg://...`) used by Alembic migrations |
| `SECRET_KEY` | Random 64-character hex signing key (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| `JWT_ALGORITHM` | JWT signing algorithm (default: `HS256`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Bearer token lifetime in minutes (default: `30`) |
| `CORS_ORIGINS` | Comma-separated allowed browser origins (no trailing slashes) |

## Local Development

**Prerequisites:** Python 3.12+, [`uv`](https://docs.astral.sh/uv/), and a PostgreSQL database (such as a free [Neon](https://neon.com) project).

```bash
git clone [https://github.com/](https://github.com/)jmoon10/golf-leaderboard-api.git
cd golf-leaderboard-api

# Install runtime and dev dependencies from uv.lock
uv sync --frozen

# Create .env from template and fill in your credentials
cp .env.example .env

# Apply database migrations (uses DIRECT_URL)
uv run alembic upgrade head

# Optional: seed the sample "Pinehurst Open" tournament (idempotent)
uv run python seed.py

# Start the development server (Swagger UI at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs))
uv run fastapi dev main.py
```

### Tests & Code Quality

```bash
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
```

## Deployment & CI

- **Docker (`Dockerfile`):** Installs production-only dependencies via `uv sync --frozen --no-dev --no-install-project`, runs as non-root `appuser`, applies pending migrations with `alembic upgrade head`, and hands PID 1 to `uvicorn` bound to `${PORT:-10000}` with `--proxy-headers` for accurate rate-limit IPs behind Render's proxy.
- **Render:** Configured with `DATABASE_URL` (pooled Neon URL), `DIRECT_URL` (direct Neon URL), a dedicated production `SECRET_KEY`, and `/` as the health check path so idle checks do not wake Neon compute.
- **GitHub Actions (`.github/workflows/ci.yml`):** Runs `ruff check`/`ruff format --check` alongside `alembic upgrade head` and `pytest` against a disposable `postgres:17` container—no production secrets required in CI.

## Notes & Future Roadmap

- In-memory `slowapi` rate limiting works for a single-instance deployment; multi-instance deployments should swap to a shared Redis backend.
- Schema migrations run on container startup for single-instance simplicity; multi-replica deployments should move `alembic upgrade head` into a dedicated pre-deploy/CI job.
- Planned enhancements: player scorecard endpoint (`GET /tournaments/{id}/players/{player_id}/scorecard`), cursor pagination, Redis caching/rate limiting, and tournament deletion/admin endpoints.