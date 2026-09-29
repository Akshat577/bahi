# Bahi

GST billing, inventory and accounting for Indian small businesses: a Vyapar-style app with a public
landing page and a logged-in workspace.

## Run it

```bash
./run.sh
```

Open http://localhost:5173. The first run creates a virtualenv, installs packages and seeds a demo
business. Logins, all with password **demo1234**: `demo@bahi.app` (owner), `staff@bahi.app` (billing staff),
`ca@bahi.app` (chartered accountant). API docs are at http://localhost:8000/docs.

### Turning on AI (optional)

Bank statement PDFs and AI booking suggestions use Google Gemini (`gemini-2.5-flash` by default). Add your key
to `backend/.env` (copy `.env.example` first) and restart the API:

```
GEMINI_API_KEY=your-key
GEMINI_MODEL=gemini-2.5-flash,gemini-3.8-flash,gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-flash-latest
```

### GSTIN lookup (optional)

Typing a GSTIN in the party form fills the name, address and state from GST records. Get a free key
(100 lookups, no card) at [gstinapi.in](https://www.gstinapi.in) and add `GSTIN_API_KEY=...` to `backend/.env`.
The GST portal's own search needs a captcha and has no free API, so a GSP-backed service is the practical source.
Invalid GSTINs are caught by the check digit before any lookup, and results are cached for 30 days, so
repeated lookups don't spend credits. Without a key, the state, PAN and entity type are still filled from
the GSTIN itself, and a supplier's name from any GSTR-2B you've uploaded.

`GEMINI_MODEL` is a list tried in order. Google no longer offers `gemini-2.5-flash` to newer API keys, so
Bahi falls through to the next model when one is unavailable or busy.

Without a key everything else works: CSV/Excel statements are read directly, and suggestions come from your
booking history, party names and bank rules.

## Deploy (free): Render + Neon PostgreSQL

The app runs on [Render](https://render.com)'s free plan and keeps its data in [Neon](https://neon.com)'s
free PostgreSQL. The app server holds no data, so Render putting it to sleep loses nothing.

**1. Database (Neon, free):** 0.5 GB, 100 compute-hours a month, 6-hour point-in-time restore, no expiry.
   Sign up at neon.com, create a project in **AWS Singapore** (next to Render's Singapore region) and copy
   the connection string (`postgresql://...neon.tech/neondb?sslmode=require`).

**2. App (Render, free):** render.com → **New → Blueprint** → this repo. When asked, paste:
   - `DATABASE_URL`: the Neon connection string
   - `GEMINI_API_KEY`, `GSTIN_API_KEY`: optional
   - `SEED_DEMO`: `true` to include the demo business (good for showing it off), `false` for real use only

   Check it's on PostgreSQL: `https://<your-app>.onrender.com/api/health` shows `"database": "postgresql"`.

**3. Move existing data (optional):** copy a local database into the new, empty one:

```bash
cd backend
.venv/bin/python scripts/copy_database.py sqlite:///./bahi.db "postgresql://...neon.tech/neondb?sslmode=require"
```

It creates the tables, copies every row, and checks the counts match.

**4. Backups (free):** add a GitHub secret `DATABASE_URL` (repo → Settings → Secrets and variables →
Actions). `.github/workflows/backup.yml` then saves a `pg_dump` every night, kept 30 days; run it any time from
the Actions tab. Neon also keeps 6 hours of history for undoing a mistake.

Free-plan limits: the app sleeps after 15 minutes idle (the next visit takes about a minute); Neon pauses an
idle database and wakes it on the next query. Both upgrade in place when you outgrow them; nothing to migrate.

## Database migrations

The schema is managed by Alembic (`backend/migrations`) and upgraded automatically on startup. After changing
`app/models.py`, add a migration and commit it:

```bash
cd backend && .venv/bin/alembic revision --autogenerate -m "what changed"
```

`tests/test_migrations.py` fails if the models and migrations disagree. To run the tests against PostgreSQL:
`TEST_DATABASE_URL=postgresql://localhost/empty_db .venv/bin/python -m pytest`.

## What's in it

| Area | What it does |
| --- | --- |
| Landing page | Hero, features, pricing, FAQ, sign up / log in |
| Parties | Customers and suppliers, opening balance, running statement (ledger) with CSV export |
| Items | Products and services with HSN, GST rate, sale/purchase price, stock and low-stock alerts |
| Credit & debit notes | Sale returns and purchase returns, linked to the original invoice. They reverse stock, reduce GST and the invoice's balance, and post to Sales/Purchase Returns |
| Sale invoices | GST invoices with CGST+SGST or IGST chosen by place of supply, discounts, round-off, partial payments, print/PDF, WhatsApp share |
| Estimates | Quotations that convert to a sale invoice in one click |
| Purchase bills | Supplier bills that add stock and build your payable |
| Payments | Money in and out, against an invoice or on account |
| Expenses | Categorised expenses |
| Aging & reminders | Receivables and payables by days overdue (not due, 1–30 … 90+), with one-tap WhatsApp reminders that list overdue invoices |
| Banking | Import CSV/Excel/PDF statements, auto-match to existing entries, AI and rule suggestions, bulk booking, bank reconciliation statement |
| GST returns | GSTR-1 JSON (offline tool format) with validation warnings; GSTR-2B upload matched against purchase bills, with one-click fixes |
| Team & roles | Owner, accountant, billing staff and CA roles, enforced by the API. One login can work across several businesses (a CA with many clients) |
| Period lock | Lock the books up to a date after filing; nothing dated on or before it can change until the owner or CA unlocks |
| Accounts | Chart of accounts, multiple cash & bank accounts with opening balances, manual journal vouchers |
| Reports | Profit & loss (trading + P&L), balance sheet, trial balance, cash & bank statement with cash-flow summary, day book, ledger for any account, GST summary, stock value |
| Tally | TallyPrime XML export (masters with openings and GST details, then vouchers with bill-wise references), ledger name/group mapping, and a PowerShell connector that pushes straight into TallyPrime on port 9000 |
| Clients | For chartered accountants only (anyone who is the CA on a business): one dashboard across the businesses where they're the CA, with receivables, overdue, cash & bank, bank lines to review, GST status and lock date per client, plus adding a new client with their own login |
| Audit Log | Every create, edit and delete with who, when and a field-by-field before/after. Also shown as a History panel on each invoice and party |

## Layout

```
backend/    FastAPI + SQLAlchemy (PostgreSQL in production, SQLite locally). Structure: docs/architecture.md
  app/main.py           wiring: logging, middleware, error handler, routers, the built web app
  app/worker.py         background tasks (TaskIQ): in-process by default, Redis + separate worker if REDIS_URL
  app/core/             config (one Settings object), domain errors, security, logging, rate limits
  app/db/               engine and session, models (tables), business scoping helpers, migrations runner
  app/shared/           domain logic several features use: the books, permissions, audit log, GST maths, mail
  app/routers/<feature> router.py (HTTP) → service.py (rules) → repository.py (queries), schemas.py, tasks.py
  migrations/           Alembic, applied on startup under a lock
  scripts/              copy_database.py (move data between databases)
  seed.py               demo data (python seed.py --reset to rebuild it)
  tests/                pytest: .venv/bin/python -m pytest (TEST_DATABASE_URL=... for PostgreSQL)
frontend/   React 19 + Vite + Tailwind v4 + React Router; pages load on demand
  src/pages/            one file per screen
  src/components/       UI primitives, layout, shared modals, bulk-selection kit
  src/lib/              API client, auth, formatting, search, GST maths
docs/architecture.md    the backend's layers, rules and where new code goes
docker-compose.yml      PostgreSQL + Redis + API + worker, for a VM or AWS
.github/workflows/      ci.yml (lint + tests on SQLite and PostgreSQL + frontend build), backup.yml
```

Checks before pushing (CI runs the same): `cd backend && ruff check . && ruff format --check . && python -m pytest`
and `cd frontend && npm run build`.

## How the numbers work

- Every document (sale, purchase, estimate) is a row in `invoices` with its lines in `invoice_lines`.
  Lines keep their own copy of name, rate and tax, so editing or deleting an item never changes past invoices.
- Party balance = opening balance + sales − purchases − payments in + payments out. Positive means the
  party owes you.
- Stock moves on save: sales subtract, purchases add, estimates do nothing. Editing an invoice reverses
  the old quantities before applying the new ones, and deleting one restores stock and removes its payments.
- A sale with no party is a cash sale and is marked paid on creation.

## Accounting

Double-entry books, built by `backend/app/services/accounting.py`.

- **Nothing is posted twice.** Sales, purchases, payments and expenses stay the source of truth, and
  `Books` turns them into journal postings when a report runs. Manual journal vouchers (`journal_entries`)
  are the only stored postings. The ledger can't drift from the invoices because there's no second copy.
- **Postings:** a sale debits the party (Sundry Debtors) and credits Sales, Output CGST/SGST/IGST and Round
  Off. A purchase is the mirror image, using Input GST and Sundry Creditors. Receipts, payments and expenses
  move money through the cash/bank account chosen on the payment (Cash in hand for cash, the main bank otherwise).
- **Parties:** every Debtors/Creditors posting carries a party. The balance sheet shows parties who owe you
  as Sundry Debtors and parties you owe as Sundry Creditors, so it always agrees with the party balances.
- **Expense categories are expense accounts,** matched by name. Renaming the account renames the category
  on past expenses too.
- **Stock uses the periodic method,** as Tally does: purchases are expensed, and closing stock (quantity on
  the date × the item's current purchase price) goes into the P&L and balance sheet. Stock that existed
  before the first recorded transaction counts as opening capital. Manual stock edits on an item change
  that opening figure, and repricing an item revalues all its stock.
- **Opening balances** of accounts and parties post against Opening Balance Equity.
- `tests/test_accounting.py` checks a hand-worked scenario end to end: P&L, balance sheet, trial balance,
  cash & bank, journal validation and account rules.

## Banking and reconciliation

`services/bank_import.py` reads statements. CSV/Excel headers are matched against the column names Indian
banks use (Narration/Particulars, Withdrawal Amt./Debit/Dr, Cr/Dr flags); dates are read day-first. PDFs, and
layouts it doesn't recognise, go to Gemini. Each row gets a fingerprint, so re-importing a statement or an
overlapping period skips rows already imported.

`services/reconcile.py` then, for each line:
1. **Matches** it to an existing payment, expense or journal on the same account with the same amount within
   3 days, automatically when there is exactly one candidate.
2. **Suggests** a booking for the rest, from (in order) how a similar narration was booked before, a party
   name in the narration (tolerating UPI's truncation), bank patterns (charges, interest, ATM, cash deposit,
   salary, utilities), then Gemini.
3. **Books** through the normal payment/expense/journal endpoints, so validation, the period lock and the
   audit log all apply. Undo deletes the entry created from the line.

The reconciliation statement explains the gap between the bank balance and the books: deposits and payments
recorded but not yet in the bank, and bank lines not yet booked.

## GST returns

- **GSTR-1** (`services/gstr.py`) sorts a month's sales and credit notes into B2B, B2CL (inter-state to
  unregistered over ₹1 lakh), B2CS, CDNR, HSN (split B2B/B2C) and the document summary. GSTINs are checked
  with the official check digit. Validate the JSON in the GSTN offline tool before uploading.
- **GSTR-2B**: upload the JSON from the portal. Supplier documents match purchase bills by GSTIN and a
  normalised invoice number (`INV/0012` = `inv-12`). Rows are marked matched, amount differs, probable (same
  amounts, different number) or not in books. Bills for the month missing from 2B are listed as credit at risk.
  "Create bill" books a missing invoice (one line per GST rate); "Accept" renumbers a probable match.

## Roles and period lock

Access is checked on the server (`services/permissions.py`) for every request. The UI only hides what the
server would refuse.

| | Owner | Accountant | Billing staff | CA |
| --- | --- | --- | --- | --- |
| Sales, purchases, parties, items, payments, expenses | full | full | add/edit, no delete | view |
| Accounts, journals, banking, GST | full | full | none | full |
| Reports, audit log | yes | yes | dashboard only | yes |
| Team, business settings | yes | view settings | view settings | view settings |
| Lock/unlock books | yes | no | no | yes |

Bank booking goes through the same checks as the Payments/Expenses screens, so a CA (who can view but
not change payments and expenses) can book transfers and journals from a statement, but not receipts,
payments or expenses. To let CAs book those too, give the `ca` role `payments`/`expenses` WRITE in
`services/permissions.py`.

Requests carry an `X-Business-Id` header, so one login can switch between businesses. Anything dated on or
before the lock date, and all opening balances, are frozen while locked (HTTP 423).

## TallyPrime

TallyPrime runs on the user's Windows PC and its XML server only listens locally, so a hosted app can't
call it. Bahi offers two ways in, both using Tally's own XML import format (`services/tally.py`):

1. **Files** (Tally page → Masters, then Transactions): import with *Alt+O Import → Masters*, then
   *Alt+O → Transactions*. Works in any TallyPrime edition, including the free/educational mode.
2. **Connector** (`GET /api/tally/connector.ps1`): a PowerShell script run on the Tally PC with a sync key.
   It fetches the same XML and posts it to `http://localhost:9000`, printing created/altered/errors.
   Enable it in TallyPrime under *F1 Help → Settings → Connectivity* (port 9000). Keys only read this
   business's export, are stored hashed and can be revoked.

What's exported:
- **Ledgers:** chart accounts, parties under Sundry Debtors/Creditors (with GSTIN, state, address, and
  bill-wise on), and tax ledgers under Duties & Taxes with their GST duty head.
- **Opening balances** as on the export's start date. Earlier profit goes to "Retained Earnings (Bahi)",
  so the openings always balance.
- **Vouchers:** Sales, Purchase, Credit/Debit Note, Receipt, Payment, Journal, and Contra for cash/bank
  transfers, in accounting-voucher view.
  - Bill allocations: New Ref for invoices, Agst Ref for payments and notes against an invoice.
  - Each voucher has a fixed REMOTEID, so re-importing a period alters those vouchers instead of
    duplicating them.
- **Name mapping:** rename or regroup any ledger to match an existing Tally company. Names that clash with
  Tally's reserved group names get " A/c" appended.

Not exported:
- Stock items and quantities. Vouchers are accounting-only; keep inventory in Bahi, or create stock items
  in Tally separately.
- GST tax classification details on sales ledgers, so Tally's own GSTR reports won't be complete. File
  GST from Bahi.

Always do the first import into a test company or a backup.

## Audit log

- Every write endpoint calls `services/audit.record()` in the same transaction as the change, so a change
  and its log entry are saved together or not at all. Requests that fail leave no entry.
- Entries store readable snapshots (party names rather than ids, invoice lines as text), so they still make
  sense after the record is deleted.
- Edits that change nothing are not logged. The API has no way to edit or delete log entries.
- Stock changes caused by invoices appear on the invoice's entry, not as separate item edits.

## Sign-in and account recovery

- **Passwords:** at least 8 characters, hashed with PBKDF2-SHA256 (390k rounds). Failed logins and
  sign-ups are rate limited.
- **Sessions:** 72-hour tokens. Changing or resetting a password signs out every other session.
- **Forgot password:** emails a link that works once, for 30 minutes.
  - The reply is the same whether or not the account exists, so nobody learns who uses Bahi.
  - Links are signed with a key separate from login tokens, and store nothing in the database. A reset link
    dies when the password changes.
- **Email confirmation:** sent at sign-up. Unconfirmed users see a banner with "Resend".
- **Continue with Google:** the server verifies Google's ID token itself (signature, audience, issuer,
  expiry, verified email).
  - An existing account with the same email is linked, so team members and CAs keep their access.
  - A new person is asked for a business name.
  - Google-only users can set a password later through "Forgot password".
- **Setup:**
  - Email needs `BREVO_API_KEY` and `MAIL_FROM` (a sender verified in Brevo). Without them, links are
    written to the server log.
  - Google needs `GOOGLE_CLIENT_ID`, with the site's address under the OAuth client's
    *Authorised JavaScript origins*.

## Configuration

Copy `backend/.env.example` to `backend/.env` for local development. In production (`APP_ENV=production`,
which the Docker image sets):

| Setting | |
| --- | --- |
| `SECRET_KEY` | **Required**, 32+ random characters. The app refuses to start without it. |
| `DATABASE_URL` | PostgreSQL connection string (Neon, RDS, ...). Without it data lives in the container and is lost. |
| `SEED_DEMO` | `true` adds the demo business with shared logins. Off by default in production. |
| `WEB_CONCURRENCY` | Server processes: 1 on SQLite, 2-4 on PostgreSQL. |
| `FORWARDED_ALLOW_IPS` | The load balancer's address range, so client IPs (used by rate limits) can't be spoofed. |
| `CORS_ORIGINS` | Only if the frontend is served from a different domain than the API. |
| `GEMINI_API_KEY` or `GEMINI_BACKEND=vertex` | AI. Use a billed project for real data; Vertex takes a service account (see `.env.example`). |
| `GSTIN_API_KEY` | GSTIN autofill. |
| `BREVO_API_KEY`, `MAIL_FROM` | Password-reset and confirmation emails. |
| `GOOGLE_CLIENT_ID` | "Continue with Google". |
| `APP_URL` | The site's address for emailed links (defaults to Render's URL). |
| `REDIS_URL` | Background tasks through a Redis queue and a separate `taskiq worker app.worker:broker` process. Empty: tasks run in the web process. |
| `LOG_LEVEL` | `INFO` by default. Production logs are JSON lines with a request id. |

Limits: 10 failed logins per email or IP per 15 minutes, 10 sign-ups per IP per hour, 60 GSTIN lookups and
30 statement imports per business per hour, 15 MB statements, 50,000 rows. They're kept in memory per server
process; with several servers, move them to Redis.

## Not built yet

- No financial-year closing entries. Periods can be locked, but books run continuously and profit carries into the balance sheet.
- No depreciation schedules, TDS/TCS or cost centres.
- Money is stored as floats rounded to 2 decimals. Move to integer paise or `Numeric` before production.
- Team members are added with a password shown once; there's no email invitation yet (they can use "Forgot password").
- No two-step login (authenticator app) yet.
- No e-invoice (IRN) or e-way bill. Both need a GST Suvidha Provider (GSP) partner.
- No GSTR-3B yet. GSTR-1 and 2B cover sales and input credit, so 3B is mostly a summary of the two.
- Unlinked payments reduce the party balance but aren't auto-allocated to specific invoices.
