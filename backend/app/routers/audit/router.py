from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.audit import service
from app.routers.audit.schemas import AuditPage
from app.shared.permissions import guard

router = APIRouter(prefix="/audit", dependencies=[guard("audit")], tags=["audit"])


@router.get("", response_model=AuditPage)
def list_audit(
    entity_type: str | None = Query(None, description="One type, or several separated by commas"),
    entity_id: int | None = None,
    action: str | None = None,
    q: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return service.list_entries(
        db,
        business,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        q=q,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )
