# Bahi

GST billing, inventory and accounting for Indian small businesses: a Vyapar-style app with a public
landing page and a logged-in workspace.

## Run it

```bash
./run.sh
```

Open http://localhost:5173. The first run creates a virtualenv, installs packages and seeds a demo
account: **demo@bahi.app / demo1234**. API docs are at http://localhost:8000/docs.

## What's in it

| Area | What it does |
| --- | --- |
| Landing page | Hero, features, pricing, FAQ, sign up / log in |
| Parties | Customers and suppliers, opening balance, running statement (ledger) with CSV export |
| Items | Products and services with HSN, GST rate, sale/purchase price, stock and low-stock alerts |
| Sale invoices | GST invoices with CGST+SGST or IGST chosen by place of supply, discounts, round-off, partial payments, print/PDF, WhatsApp share |
| Estimates | Quotations that convert to a sale invoice in one click |
| Purchase bills | Supplier bills that add stock and build your payable |
| Payments | Money in and out, against an invoice or on account |
| Expenses | Categorised expenses |
| Reports | Dashboard, GST summary by rate (output vs input tax), profit & loss, stock value |
| Audit Log | Every create, edit and delete with who, when and a field-by-field before/after. Also shown as a History panel on each invoice and party |

## Layout

```
backend/    FastAPI + SQLAlchemy (SQLite by default)
  app/models.py         tables
  app/services/gst.py   invoice arithmetic (mirrored in frontend/src/lib/gst.ts for live preview)
  app/routers/          one file per resource, all under /api
  seed.py               demo data (python seed.py --reset to rebuild it)
  tests/                pytest suite: .venv/bin/python -m pytest
frontend/   React 19 + Vite + Tailwind v4 + React Router
  src/pages/            one file per screen
  src/components/       UI primitives, layout, shared modals
```

## How the numbers work

- Every document (sale, purchase, estimate) is a row in `invoices` with its lines in `invoice_lines`.
  Lines keep their own copy of name, rate and tax, so editing or deleting an item never changes past invoices.
- Party balance = opening balance + sales − purchases − payments in + payments out. Positive means the
  party owes you.
- Stock moves on save: sales subtract, purchases add, estimates do nothing. Editing an invoice reverses
  the old quantities before applying the new ones, and deleting one restores stock and removes its payments.
- A sale with no party is a cash sale and is marked paid on creation.

## Audit log

- Every write endpoint calls `services/audit.record()` in the same transaction as the change, so a change
  and its log entry are saved together or not at all. Requests that fail leave no entry.
- Entries store readable snapshots (party names rather than ids, invoice lines as text), so they still make
  sense after the record is deleted.
- Edits that change nothing are not logged. The API has no way to edit or delete log entries.
- Stock changes caused by invoices appear on the invoice's entry, not as separate item edits.

## Configuration

Copy `backend/.env.example` to `backend/.env`. Set a long random `SECRET_KEY` before deploying anywhere
real. `DATABASE_URL` takes any SQLAlchemy URL, so Postgres works too (install `psycopg`).

## Not built yet

- Money is stored as floats rounded to 2 decimals. Move to integer paise or `Numeric` before production.
- No migrations yet (tables are created on startup). Add Alembic before the schema changes with real data in it.
- One user per business, no roles or staff accounts.
- No e-invoice (IRN), e-way bill or GSTR JSON export.
- No sale/purchase returns (credit and debit notes).
- Unlinked payments reduce the party balance but aren't auto-allocated to specific invoices.
