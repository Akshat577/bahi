from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.common import run_bulk
from app.routers.parties import service
from app.routers.parties.schemas import LedgerOut, PartyIn, PartyOut
from app.shared.permissions import FULL, guard, require

router = APIRouter(prefix="/parties", dependencies=[guard("masters")], tags=["parties"])


@router.get("", response_model=list[PartyOut])
def list_parties(
    q: str | None = None,
    party_type: str | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return service.list_parties(db, business, q, party_type)


@router.post("", response_model=PartyOut, status_code=201)
def create(data: PartyIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    party = service.create_party(db, business, data)
    db.commit()
    return service.to_out(party, 0)


@router.get("/{party_id}", response_model=PartyOut)
def get(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.with_balance(db, business, service.get_party(db, business, party_id))


@router.put("/{party_id}", response_model=PartyOut)
def update(party_id: int, data: PartyIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    party = service.update_party(db, business, party_id, data)
    db.commit()
    return service.with_balance(db, business, party)


@router.delete("/{party_id}", status_code=204)
def delete(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    service.delete_party(db, business, party_id)
    db.commit()
    return Response(status_code=204)


@router.get("/{party_id}/ledger", response_model=LedgerOut)
def ledger(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.statement(db, business, party_id)


@router.post("/{party_id}/reminded", response_model=PartyOut)
def mark_reminded(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Record that a payment reminder was just sent, so the aging report can show when."""
    party = service.mark_reminded(db, business, party_id)
    db.commit()
    return service.with_balance(db, business, party)


class PartyBulkIn(BaseModel):
    ids: list[int]
    action: Literal["update", "delete"]
    party_type: Literal["customer", "supplier"] | None = None
    state: str | None = None


@router.post("/bulk")
def bulk(data: PartyBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Change type or state for many parties, or delete them. Parties with transactions are refused one by one."""
    if data.action == "delete":
        require(business, "masters", FULL)
        return run_bulk(db, data.ids, lambda i: service.delete_party(db, business, i))
    changes = service.bulk_changes(data.party_type, data.state)
    return run_bulk(db, data.ids, lambda i: service.apply_changes(db, business, i, changes))
