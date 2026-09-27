from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Business, JournalEntry, JournalLine
from ..schemas import JournalIn, JournalOut
from ..security import get_business
from ..services import journals as jv_svc
from ..services.permissions import guard
from .common import in_range, owned

router = APIRouter(prefix="/journals", dependencies=[guard("accounting")], tags=["accounting"])


def _load(db: Session, business: Business, entry_id: int) -> JournalEntry:
    return owned(db, JournalEntry, entry_id, business, "Journal entry")


@router.get("", response_model=list[JournalOut])
def list_journals(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(JournalEntry)
        .options(
            selectinload(JournalEntry.lines).selectinload(JournalLine.account),
            selectinload(JournalEntry.lines).selectinload(JournalLine.party),
        )
        .where(JournalEntry.business_id == business.id, *in_range(JournalEntry.date, date_from, date_to))
        .order_by(JournalEntry.date.desc(), JournalEntry.id.desc())
    ).all()


@router.post("", response_model=JournalOut, status_code=201)
def create(data: JournalIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    entry = jv_svc.create_journal(db, business, data)
    db.commit()
    return entry


@router.get("/{entry_id}", response_model=JournalOut)
def get(entry_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return _load(db, business, entry_id)


@router.put("/{entry_id}", response_model=JournalOut)
def update(entry_id: int, data: JournalIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    entry = jv_svc.update_journal(db, business, entry_id, data)
    db.commit()
    return entry


@router.delete("/{entry_id}", status_code=204)
def delete(entry_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    jv_svc.delete_journal(db, business, entry_id)
    db.commit()
    return Response(status_code=204)
