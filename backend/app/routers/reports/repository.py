"""Queries behind the reports that aren't built from the double-entry books (those are in shared/accounting)."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Expense, Invoice, Item, Party, Payment
from app.db.scoping import in_range
from app.shared.gst import r2


def parties(db: Session, business_id: int) -> list[Party]:
    return list(db.scalars(select(Party).where(Party.business_id == business_id)))


def invoice_total(db: Session, business_id: int, kind: str, since: date) -> float:
    return _sum(db, Invoice.total, Invoice.business_id == business_id, Invoice.type == kind, Invoice.date >= since)


def expense_total(db: Session, business_id: int, since: date) -> float:
    return _sum(db, Expense.amount, Expense.business_id == business_id, Expense.date >= since)


def received_total(db: Session, business_id: int, since: date) -> float:
    return _sum(
        db, Payment.amount, Payment.business_id == business_id, Payment.direction == "in", Payment.date >= since
    )


def _sum(db: Session, column, *where) -> float:
    return r2(db.scalar(select(func.coalesce(func.sum(column), 0)).where(*where)))


def sales_and_purchases_since(db: Session, business_id: int, since: date) -> list[tuple[date, str, float]]:
    return list(
        db.execute(
            select(Invoice.date, Invoice.type, Invoice.total).where(
                Invoice.business_id == business_id, Invoice.type.in_(["sale", "purchase"]), Invoice.date >= since
            )
        )
    )


def low_stock(db: Session, business_id: int, limit: int = 8) -> list[Item]:
    return list(
        db.scalars(
            select(Item)
            .where(Item.business_id == business_id, Item.track_stock, Item.stock_qty <= Item.low_stock_alert)
            .order_by(Item.stock_qty)
            .limit(limit)
        )
    )


def recent_invoices(db: Session, business_id: int, limit: int = 8) -> list[Invoice]:
    return list(
        db.scalars(
            select(Invoice)
            .options(selectinload(Invoice.party), selectinload(Invoice.adjustments), selectinload(Invoice.against))
            .where(Invoice.business_id == business_id)
            .order_by(Invoice.date.desc(), Invoice.id.desc())
            .limit(limit)
        )
    )


def documents_with_lines(
    db: Session, business_id: int, kinds: tuple[str, ...], date_from: date | None, date_to: date | None
) -> list[Invoice]:
    return list(
        db.scalars(
            select(Invoice)
            .options(selectinload(Invoice.lines), selectinload(Invoice.party))
            .where(
                Invoice.business_id == business_id, Invoice.type.in_(kinds), *in_range(Invoice.date, date_from, date_to)
            )
        )
    )


def items(db: Session, business_id: int) -> list[Item]:
    return list(db.scalars(select(Item).where(Item.business_id == business_id).order_by(Item.name)))


def party_documents(db: Session, business_id: int, doc_type: str) -> list[Invoice]:
    """Every sale (or purchase) with a party, oldest first, with notes loaded for the balance due."""
    return list(
        db.scalars(
            select(Invoice)
            .options(selectinload(Invoice.adjustments))
            .where(Invoice.business_id == business_id, Invoice.type == doc_type, Invoice.party_id.is_not(None))
            .order_by(Invoice.date)
        )
    )
