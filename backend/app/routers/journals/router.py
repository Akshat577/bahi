from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.journals import service as jv_svc
from app.routers.journals.schemas import JournalIn, JournalOut
from app.shared.permissions import guard

router = APIRouter(prefix="/journals", dependencies=[guard("accounting")], tags=["accounting"])


@router.get("", response_model=list[JournalOut])
def list_journals(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return jv_svc.list_journals(db, business, date_from, date_to)


@router.post("", response_model=JournalOut, status_code=201)
def create(data: JournalIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    entry = jv_svc.create_journal(db, business, data)
    db.commit()
    return entry


@router.get("/{entry_id}", response_model=JournalOut)
def get(entry_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return jv_svc.get_journal(db, business, entry_id)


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
