from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Business, Expense, Invoice, Item, Party, Payment
from ..schemas import InvoiceSummary
from ..security import get_business
from ..services.gst import r2, split_tax
from ..services.ledger import party_balances
from .common import in_range

router = APIRouter(prefix="/reports", tags=["reports"])


def _sum(db: Session, column, *where) -> float:
    return r2(db.scalar(select(func.coalesce(func.sum(column), 0)).where(*where)))


def _month_starts(today: date, count: int) -> list[date]:
    y, m = today.year, today.month
    out = []
    for _ in range(count):
        out.append(date(y, m, 1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


@router.get("/dashboard")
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
        .options(selectinload(Invoice.party))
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
    buckets: dict[float, dict] = defaultdict(lambda: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0})
    for inv in invoices:
        for line in inv.lines:
            cgst, sgst, igst = split_tax(line.tax_amount, inv.is_interstate)
            b = buckets[line.tax_rate]
            b["taxable"] += line.taxable
            b["cgst"] += cgst
            b["sgst"] += sgst
            b["igst"] += igst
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
    def load(kind: str) -> list[Invoice]:
        return db.scalars(
            select(Invoice)
            .options(selectinload(Invoice.lines), selectinload(Invoice.party))
            .where(Invoice.business_id == business.id, Invoice.type == kind, *in_range(Invoice.date, date_from, date_to))
        ).all()

    sales, purchases = load("sale"), load("purchase")
    outward, outward_total = _tax_by_rate(sales)
    inward, inward_total = _tax_by_rate(purchases)
    b2b = [i for i in sales if i.party and i.party.gstin]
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
    bid = business.id

    def taxable(kind: str) -> float:
        return _sum(
            db, Invoice.subtotal, Invoice.business_id == bid, Invoice.type == kind,
            *in_range(Invoice.date, date_from, date_to),
        )

    sales, purchases = taxable("sale"), taxable("purchase")
    by_category = db.execute(
        select(Expense.category, func.sum(Expense.amount))
        .where(Expense.business_id == bid, *in_range(Expense.date, date_from, date_to))
        .group_by(Expense.category)
        .order_by(func.sum(Expense.amount).desc())
    ).all()
    expenses = [{"category": c, "amount": r2(a)} for c, a in by_category]
    expense_total = r2(sum(e["amount"] for e in expenses))
    return {
        "sales": sales,
        "purchases": purchases,
        "gross_profit": r2(sales - purchases),
        "expenses": expenses,
        "expense_total": expense_total,
        "net_profit": r2(sales - purchases - expense_total),
    }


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
