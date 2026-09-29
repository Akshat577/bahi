# Backend architecture

How `backend/app` is organised, the rules that keep it that way, and where new code goes. The layout follows
the Nirmaan backend (router → service → repository, one folder per feature, a TaskIQ worker). The places where
Bahi deliberately differs are listed at the end, each with the reason.

## The layers

```
HTTP request
    │
    ▼
router.py        HTTP only: parse and validate input, call the service, commit once, shape the response.
    │            Never runs a query. (tests/test_structure.py fails if it does.)
    ▼
service.py       The rules: permissions, the period lock, validation, the audit log, writes.
    │            Raises domain errors (core/errors.py), never HTTP ones. Flushes; never commits.
    ▼
repository.py    Queries: lists, searches, lookups, aggregates. Plain functions taking the session.
    │
    ▼
db/models.py     SQLAlchemy tables. Field definitions and relationships only.
```

Each layer calls only the one below it. Two consequences matter most:

- **One transaction per request.** Services flush and the router commits once, so an action (booking a bank line
  creates a payment *and* marks the line) is saved whole or not at all. Bulk actions use `run_bulk`
  (`routers/common.py`), which commits or rolls back each item on its own.
- **Services don't know about HTTP.** The same service runs from a route, a background task or a script. A
  service says what went wrong (`NotFound`, `PeriodLocked`, `Conflict`). One handler in `main.py` turns that
  into a response with the same `{"detail": "..."}` body the frontend has always read.

## Folders

```
app/
  main.py                wiring only: logging, middleware, error handler, routers, the built web app
  worker.py              TaskIQ broker and enqueue(): background tasks (see below)
  core/                  infrastructure every feature uses
    config.py            Settings: every environment variable, read once. Use settings.X, never os.getenv
    errors.py            domain errors and the handler that maps them to HTTP status codes
    security.py          password hashing, login tokens, get_current_user / get_business dependencies
    logging.py           log setup and the request-id middleware
    ratelimit.py         login, sign-up and paid-lookup limits
  db/
    session.py           engine, SessionLocal, get_db
    models.py            every table
    scoping.py           owned() and in_range(): the helpers that keep reads inside one business
    migrate.py           applies Alembic migrations at startup
  shared/                domain logic several features use
    accounting.py        the double-entry books (Books), chart of accounts, cash/bank balances
    permissions.py       roles, guard()/require(), the period lock
    audit.py             record() and snapshot() for the audit log
    gst.py, ledger.py, numbering.py, banklinks.py, states.py, ai.py, mail.py, schemas.py
  routers/<feature>/     one folder per feature: everything about it in one place
    router.py            the endpoints
    service.py           its rules (a large feature may split them: bank/imports.py, gst/returns.py)
    repository.py        its queries
    schemas.py           its request and response shapes
    tasks.py             its background tasks, if any
```

Features: `auth`, `business`, `team`, `clients`, `parties`, `items`, `invoices`, `payments`, `expenses`,
`journals`, `accounts`, `bank`, `gst`, `gstin`, `reports`, `audit`, `tally`.

A feature may use another feature's service or repository (sign-in reads users through
`routers/team/repository.py`; GST creates bills through the invoices service). Code that three or more
features need moves to `shared/`.

## Keeping every business's data separate

Every table carries `business_id`. Every id that arrives in a request is loaded with
`owned(db, Model, id, business)`, which reports a row from another business as *not found*. A 403 would
confirm that the id exists. Repository functions take `business_id` and filter on it. `get_business`
(`core/security.py`) decides the business from the `X-Business-Id` header and the user's memberships, and
attaches the user's role to it for the permission checks.

## Configuration

`core/config.py` has one `Settings` class. Every variable is listed there with a comment. Read
`settings.X` when the code runs instead of copying it at import, so tests can override it:
`monkeypatch.setattr(settings, "BREVO_API_KEY", "")`. Production (`APP_ENV=production`) refuses to start
without a 32+ character `SECRET_KEY`.

## Background tasks (TaskIQ)

Slow side effects go through `app/worker.py`: sending email now, and later reminders or reading statements.

```python
# routers/auth/tasks.py
@broker.task(task_name="auth.send_reset_email", retry_on_error=True, max_retries=3)
def send_reset_email(email: str, name: str, token: str) -> None: ...

# in a service, after the data it needs is committed
enqueue(tasks.send_reset_email, user.email, user.name, token)
```

- **`REDIS_URL` empty** (local, the free Render plan): tasks run inside the web process, right after
  `enqueue` returns. There's no Redis and no second process.
- **`REDIS_URL` set**: tasks go onto a Redis queue and a separate worker process runs them, with retries.
  Start it with `taskiq worker app.worker:broker`; `docker-compose.yml` runs it as the `worker` service.
  Scale workers separately from the API.
- **Tests** set `APP_ENV=test`, so tasks run to completion before `enqueue` returns and a test can check
  what they did.

Rules for tasks:
- Pass ids and strings, never ORM objects: arguments cross Redis as JSON.
- Make tasks safe to run twice: a retried task runs again.
- A task that needs the database opens its own `SessionLocal()` and commits.
- Always set an explicit `task_name`, and import each new `tasks.py` at the bottom of `worker.py` so the
  worker finds it.

## Logging and request ids

Every request gets an id. It's reused from an incoming `X-Request-ID` if safe, is returned in the
`X-Request-ID` header, and is stamped on every log line written while handling the request. Use
`logging.getLogger("bahi.<area>")`. Production writes JSON lines; development writes plain text.

## Migrations

Alembic, in `backend/migrations`, applied at startup under a lock. After changing `db/models.py`:
`cd backend && .venv/bin/alembic revision --autogenerate -m "what changed"`. Read the generated file before
committing it. On SQLite, only add columns or indexes: anything that rebuilds a table (for example a unique
constraint via `batch_alter_table`) can cascade-delete data. Migrations run with foreign keys off as a safety
net, and `test_upgrades_never_delete_data_on_sqlite` checks it.

## Adding a feature

To add `orders`:

1. Tables in `db/models.py`, then a migration.
2. `routers/orders/schemas.py`: request and response shapes.
3. `routers/orders/repository.py`: queries, each filtered by `business_id`.
4. `routers/orders/service.py`: rules, permission checks (`require`), `ensure_open` for dated entries,
   `record()` for the audit log, domain errors. Flush, don't commit.
5. `routers/orders/router.py`: thin endpoints that call the service and commit.
6. Register the router in `main.py`.
7. Tests in `backend/tests/`: through the API with `TestClient`, on SQLite and on PostgreSQL in CI.

## Where Bahi differs from Nirmaan, and why

| Nirmaan | Bahi | Why |
| --- | --- | --- |
| Tortoise ORM + Aerich, async | SQLAlchemy 2 + Alembic, sync | The accounting code is built on SQLAlchemy queries and row locks. Switching would mean rewriting every query for no gain. Sync routes run in FastAPI's thread pool. |
| InjectQ container | FastAPI `Depends` and plain module functions | Does the same job without another library. Nirmaan's own guide lists import cycles the container causes. |
| An abstract interface per repository, fake repositories in tests | Plain repository functions; tests run against real SQLite and PostgreSQL | For accounting, testing the real SQL (sums, locks, rounding) is worth more than fast fakes. The suite runs in about 10 seconds. |
| Repositories return Pydantic schemas | Repositories return ORM rows; routers shape responses with `response_model` | This is what `from_attributes` schemas are for. Mapping by hand would duplicate every model. |
| Every query in a repository | List and search queries, and any query used in more than one place, are in repositories. A one-line lookup inside a large domain service (the books, bank matching, Tally export) may stay there. | Those services were written and tested with their queries in place. Moving each one adds risk without changing behaviour. New code follows the strict rule. |
| Snowflake ids | Database integer ids | Changing every id and foreign key in the live database, and treating ids as strings in the frontend (64-bit ids don't fit in JavaScript numbers), costs more than it gains while every read is already scoped to one business. A Snowflake generator can be added for new public-facing references (such as shareable invoice links). |
| Always a Redis-backed worker | Redis worker when `REDIS_URL` is set, in-process otherwise | Keeps the free hosting plan working; the same task code runs in both modes. |
| Soft delete on every table | Hard delete, with a full before/after snapshot in the audit log | Deletions are already recorded, and the books are computed from current rows. |
