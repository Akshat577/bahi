"""Reports that aren't straight out of the double-entry books: dashboard, GST summary, stock, aging.
The books-based statements (P&L, balance sheet, trial balance, cash & bank, day book, ledger) come from
shared/accounting.py; this module just hands them the business and period."""

from collections import defaultdict
from datetime import date

from sqlalchemy.orm import Session

from app.db.models import Account, Business, Invoice
from app.db.scoping import owned
from app.routers.invoices.schemas import InvoiceSummary
from app.routers.reports import repository
from app.shared.accounting import Books
from app.shared.gst import r2, split_tax
from app.shared.ledger import party_balances


def _month_starts(today: date, count: int) -> list[date]:
    y, m = today.year, today.month
    out = []
    for _ in range(count):
        out.append(date(y, m, 1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def _tax_by_rate(invoices: list[Invoice]) -> tuple[list[dict], dict]:
    """Tax by rate. Credit/debit notes count negative, since they reverse the original supply."""
    buckets: dict[float, dict] = defaultdict(lambda: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0})
    for inv in invoices:
        sign = -1 if inv.is_note else 1
        for line in inv.lines:
            cgst, sgst, igst = split_tax(line.tax_amount, inv.is_interstate)
            b = buckets[line.tax_rate]
            b["taxable"] += sign * line.taxable
            b["cgst"] += sign * cgst
            b["sgst"] += sign * sgst
            b["igst"] += sign * igst
    rows = []
    for rate in sorted(buckets):
        b = {k: r2(v) for k, v in buckets[rate].items()}
        rows.append({"rate": rate, **b, "total_tax": r2(b["cgst"] + b["sgst"] + b["igst"])})
    totals = {k: r2(sum(r[k] for r in rows)) for k in ("taxable", "cgst", "sgst", "igst", "total_tax")}
    return rows, totals


def dashboard(db: Session, business: Business) -> dict:
    today = date.today()
    month_start = today.replace(day=1)
    bid = business.id

    movement = party_balances(db, bid)
    receivable = payable = 0.0
    for party in repository.parties(db, bid):
        bal = party.opening_balance + movement.get(party.id, 0)
        if bal > 0:
            receivable += bal
        else:
            payable -= bal

    months = _month_starts(today, 6)
    trend = {m: {"month": m.strftime("%b %y"), "sales": 0.0, "purchases": 0.0} for m in months}
    for d, kind, total in repository.sales_and_purchases_since(db, bid, months[0]):
        bucket = trend[d.replace(day=1)]
        bucket["sales" if kind == "sale" else "purchases"] += total

    return {
        "receivable": r2(receivable),
        "payable": r2(payable),
        "sales_month": repository.invoice_total(db, bid, "sale", month_start),
        "purchases_month": repository.invoice_total(db, bid, "purchase", month_start),
        "expenses_month": repository.expense_total(db, bid, month_start),
        "received_month": repository.received_total(db, bid, month_start),
        "trend": [{**v, "sales": r2(v["sales"]), "purchases": r2(v["purchases"])} for v in trend.values()],
        "low_stock": [
            {"id": i.id, "name": i.name, "stock_qty": i.stock_qty, "unit": i.unit, "low_stock_alert": i.low_stock_alert}
            for i in repository.low_stock(db, bid)
        ],
        "recent": [InvoiceSummary.model_validate(i) for i in repository.recent_invoices(db, bid)],
    }


def gst_summary(db: Session, business: Business, date_from: date | None, date_to: date | None) -> dict:
    sales = repository.documents_with_lines(db, business.id, ("sale", "credit_note"), date_from, date_to)
    purchases = repository.documents_with_lines(db, business.id, ("purchase", "debit_note"), date_from, date_to)
    outward, outward_total = _tax_by_rate(sales)
    inward, inward_total = _tax_by_rate(purchases)
    b2b = [i for i in sales if i.type == "sale" and i.party and i.party.gstin]
    sales = [i for i in sales if i.type == "sale"]
    return {
        "outward": outward,
        "outward_total": outward_total,
        "inward": inward,
        "inward_total": inward_total,
        "net_payable": r2(outward_total["total_tax"] - inward_total["total_tax"]),
        "b2b_invoices": len(b2b),
        "b2c_invoices": len(sales) - len(b2b),
    }


def books(db: Session, business: Business) -> Books:
    return Books(db, business)


def account_ledger(db: Session, business: Business, account_id: int, date_from: date | None, date_to: date | None):
    owned(db, Account, account_id, business, "Account")
    return Books(db, business).ledger(account_id, date_from, date_to)


def stock_summary(db: Session, business: Business) -> dict:
    rows = [
        {
            "id": i.id,
            "name": i.name,
            "unit": i.unit,
            "stock_qty": i.stock_qty,
            "purchase_price": i.purchase_price,
            "sale_price": i.sale_price,
            "value": r2(max(i.stock_qty, 0) * i.purchase_price),
            "low": i.track_stock and i.stock_qty <= i.low_stock_alert,
        }
        for i in repository.items(db, business.id)
    ]
    return {"items": rows, "total_value": r2(sum(r["value"] for r in rows))}


AGING_BUCKETS = [
    ("current", "Not due"),
    ("d1_30", "1–30 days"),
    ("d31_60", "31–60 days"),
    ("d61_90", "61–90 days"),
    ("d90", "90+ days"),
]


def _bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "d1_30"
    if days_overdue <= 60:
        return "d31_60"
    return "d61_90" if days_overdue <= 90 else "d90"


def aging(db: Session, business: Business, kind: str = "receivable") -> dict:
    """Open balances by how long they're overdue, per party.

    Buckets come from each unpaid invoice's due date (or invoice date). Whatever doesn't sit on an invoice,
    such as opening balances and payments not linked to an invoice, goes under "unallocated", so each
    party's row still adds up to its balance.
    """
    receivable = kind != "payable"
    doc_type, sign = ("sale", 1) if receivable else ("purchase", -1)
    today = date.today()
    movement = party_balances(db, business.id)
    open_docs = repository.party_documents(db, business.id, doc_type)
    by_party: dict[int, list[Invoice]] = defaultdict(list)
    for inv in open_docs:
        if inv.balance_due > 0.005:
            by_party[inv.party_id].append(inv)

    rows, totals = [], {k: 0.0 for k, _ in AGING_BUCKETS} | {"unallocated": 0.0, "total": 0.0}
    for party in repository.parties(db, business.id):
        balance = sign * (party.opening_balance + movement.get(party.id, 0))
        if balance <= 0.005:
            continue
        buckets = {k: 0.0 for k, _ in AGING_BUCKETS}
        invoices, oldest = [], 0
        for inv in by_party.get(party.id, []):
            days = (today - (inv.due_date or inv.date)).days
            buckets[_bucket(days)] += inv.balance_due
            oldest = max(oldest, days)
            invoices.append(
                {
                    "id": inv.id,
                    "number": inv.number,
                    "date": inv.date,
                    "due_date": inv.due_date,
                    "balance_due": inv.balance_due,
                    "days_overdue": max(days, 0),
                }
            )
        buckets = {k: r2(v) for k, v in buckets.items()}
        unallocated = r2(balance - sum(buckets.values()))
        rows.append(
            {
                "party_id": party.id,
                "name": party.name,
                "phone": party.phone,
                "last_reminded_at": party.last_reminded_at.isoformat() + "Z" if party.last_reminded_at else None,
                "total": r2(balance),
                "unallocated": unallocated,
                "oldest_days": max(oldest, 0),
                "overdue": r2(sum(v for k, v in buckets.items() if k != "current")),
                **buckets,
                "invoices": invoices,
            }
        )
        for k in totals:
            totals[k] += rows[-1]["total"] if k == "total" else rows[-1][k]
    rows.sort(key=lambda r: (-r["overdue"], -r["total"]))
    return {
        "kind": "receivable" if receivable else "payable",
        "buckets": [{"key": k, "label": l} for k, l in AGING_BUCKETS],
        "rows": rows,
        "totals": {k: r2(v) for k, v in totals.items()},
    }
