from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Account, Business, Expense, Invoice, Item, Party, Payment
from ..schemas import InvoiceSummary
from ..security import get_business
from ..services.accounting import Books
from ..services.gst import r2, split_tax
from ..services.ledger import party_balances
from ..services.permissions import guard
from .common import in_range, owned

router = APIRouter(prefix="/reports", dependencies=[guard("reports")], tags=["reports"])
# The dashboard is everyone's home page, so it isn't behind the reports permission.
public = APIRouter(prefix="/reports", tags=["reports"])


def _sum(db: Session, column, *where) -> float:
    return r2(db.scalar(select(func.coalesce(func.sum(column), 0)).where(*where)))


def _month_starts(today: date, count: int) -> list[date]:
    y, m = today.year, today.month
    out = []
    for _ in range(count):
        out.append(date(y, m, 1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


@public.get("/dashboard")
def dashboard(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    today = date.today()
    month_start = today.replace(day=1)
    bid = business.id

    movement = party_balances(db, bid)
    receivable = payable = 0.0
    for party in db.scalars(select(Party).where(Party.business_id == bid)):
        bal = party.opening_balance + movement.get(party.id, 0)
        if bal > 0:
            receivable += bal
        else:
            payable -= bal

    def month_total(kind: str) -> float:
        return _sum(db, Invoice.total, Invoice.business_id == bid, Invoice.type == kind, Invoice.date >= month_start)

    months = _month_starts(today, 6)
    trend = {m: {"month": m.strftime("%b %y"), "sales": 0.0, "purchases": 0.0} for m in months}
    rows = db.execute(
        select(Invoice.date, Invoice.type, Invoice.total).where(
            Invoice.business_id == bid, Invoice.type.in_(["sale", "purchase"]), Invoice.date >= months[0]
        )
    )
    for d, kind, total in rows:
        bucket = trend[d.replace(day=1)]
        bucket["sales" if kind == "sale" else "purchases"] += total

    low_stock = db.scalars(
        select(Item)
        .where(Item.business_id == bid, Item.track_stock, Item.stock_qty <= Item.low_stock_alert)
        .order_by(Item.stock_qty)
        .limit(8)
    ).all()
    recent = db.scalars(
        select(Invoice)
        .options(selectinload(Invoice.party), selectinload(Invoice.adjustments), selectinload(Invoice.against))
        .where(Invoice.business_id == bid)
        .order_by(Invoice.date.desc(), Invoice.id.desc())
        .limit(8)
    ).all()

    return {
        "receivable": r2(receivable),
        "payable": r2(payable),
        "sales_month": month_total("sale"),
        "purchases_month": month_total("purchase"),
        "expenses_month": _sum(db, Expense.amount, Expense.business_id == bid, Expense.date >= month_start),
        "received_month": _sum(
            db, Payment.amount, Payment.business_id == bid, Payment.direction == "in", Payment.date >= month_start
        ),
        "trend": [{**v, "sales": r2(v["sales"]), "purchases": r2(v["purchases"])} for v in trend.values()],
        "low_stock": [
            {"id": i.id, "name": i.name, "stock_qty": i.stock_qty, "unit": i.unit, "low_stock_alert": i.low_stock_alert}
            for i in low_stock
        ],
        "recent": [InvoiceSummary.model_validate(i) for i in recent],
    }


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


@router.get("/gst")
def gst_summary(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    def load(*kinds: str) -> list[Invoice]:
        return db.scalars(
            select(Invoice)
            .options(selectinload(Invoice.lines), selectinload(Invoice.party))
            .where(
                Invoice.business_id == business.id, Invoice.type.in_(kinds), *in_range(Invoice.date, date_from, date_to)
            )
        ).all()

    sales, purchases = load("sale", "credit_note"), load("purchase", "debit_note")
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


@router.get("/pnl")
def profit_and_loss(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return Books(db, business).profit_and_loss(date_from, date_to)


@router.get("/balance-sheet")
def balance_sheet(as_of: date | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return Books(db, business).balance_sheet(as_of or date.today())


@router.get("/trial-balance")
def trial_balance(as_of: date | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return Books(db, business).trial_balance(as_of or date.today())


@router.get("/cash-bank")
def cash_and_bank(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return Books(db, business).cash_and_bank(date_from, date_to)


@router.get("/day-book")
def day_book(
    date_from: date | None = None,
    date_to: date | None = None,
    kind: str | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return Books(db, business).day_book(date_from, date_to, kind)


@router.get("/ledger/{account_id}")
def ledger(
    account_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    owned(db, Account, account_id, business, "Account")
    return Books(db, business).ledger(account_id, date_from, date_to)


@router.get("/stock")
def stock_summary(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    items = db.scalars(select(Item).where(Item.business_id == business.id).order_by(Item.name)).all()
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
        for i in items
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


@router.get("/aging")
def aging(kind: str = "receivable", business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Open balances by how long they're overdue, per party.

    Buckets come from each unpaid invoice's due date (or invoice date). Whatever doesn't sit on an invoice,
    such as opening balances and payments not linked to an invoice, goes under "unallocated", so each
    party's row still adds up to its balance.
    """
    receivable = kind != "payable"
    doc_type, sign = ("sale", 1) if receivable else ("purchase", -1)
    today = date.today()
    movement = party_balances(db, business.id)
    open_docs = db.scalars(
        select(Invoice)
        .options(selectinload(Invoice.adjustments))
        .where(Invoice.business_id == business.id, Invoice.type == doc_type, Invoice.party_id.is_not(None))
        .order_by(Invoice.date)
    ).all()
    by_party: dict[int, list[Invoice]] = defaultdict(list)
    for inv in open_docs:
        if inv.balance_due > 0.005:
            by_party[inv.party_id].append(inv)

    rows, totals = [], {k: 0.0 for k, _ in AGING_BUCKETS} | {"unallocated": 0.0, "total": 0.0}
    for party in db.scalars(select(Party).where(Party.business_id == business.id)):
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
