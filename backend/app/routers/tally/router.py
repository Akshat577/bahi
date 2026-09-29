from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.tally import service
from app.routers.tally.connector import CONNECTOR
from app.routers.tally.schemas import KeyIn, MappingIn

router = APIRouter(prefix="/tally", tags=["tally"])


def _xml_response(xml: str, filename: str) -> Response:
    return Response(
        xml.encode("utf-8"),
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- files for TallyPrime's Import screen ---


@router.get("/export")
def export(
    part: Literal["masters", "vouchers"],
    date_from: date | None = None,
    date_to: date | None = None,
    company: str | None = None,
    openings: bool = True,
    billwise: bool = True,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return _xml_response(*service.export_file(db, business, part, date_from, date_to, company, openings, billwise))


@router.get("/summary")
def summary(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    """What an export of this period contains, before downloading it."""
    return service.summary(db, business, date_from, date_to)


# --- ledger names and groups as they should appear in Tally ---


@router.get("/ledgers")
def ledgers(date_from: date | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.ledgers(db, business, date_from)


@router.put("/ledgers")
def save_ledgers(items: list[MappingIn], business: Business = Depends(get_business), db: Session = Depends(get_db)):
    service.save_ledgers(db, business, items)
    db.commit()
    return {"ledgers": service.ledgers(db, business, None)["ledgers"]}


# --- sync keys for the connector that pushes straight into TallyPrime ---


@router.get("/keys")
def list_keys(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.list_keys(db, business)


@router.post("/keys", status_code=201)
def create_key(data: KeyIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """A key is shown once. It can only read this business's Tally export, nothing else."""
    key = service.create_key(db, business, data.label)
    db.commit()
    return {"key": key}


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(key_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    service.revoke_key(db, business, key_id)
    db.commit()
    return Response(status_code=204)


@router.get("/sync/export")
def sync_export(
    part: Literal["masters", "vouchers"],
    date_from: date | None = None,
    date_to: date | None = None,
    company: str | None = None,
    openings: bool = True,
    billwise: bool = True,
    x_tally_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """What the connector script fetches. Authenticated by a sync key instead of a login."""
    business = service.business_for_key(db, x_tally_key)
    db.commit()  # records when the key was last used
    return _xml_response(*service.export_file(db, business, part, date_from, date_to, company, openings, billwise))


@router.get("/connector.ps1")
def connector(request: Request):
    """The PowerShell connector (Windows has PowerShell built in). The Bahi address is filled in."""
    script = CONNECTOR.replace("__BAHI_URL__", str(request.base_url).rstrip("/"))
    return Response(
        script.encode("utf-8-sig"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bahi-tally-sync.ps1"'},
    )
