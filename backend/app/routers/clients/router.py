from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.routers.clients import service
from app.routers.clients.schemas import ClientIn

router = APIRouter(prefix="/clients", tags=["clients"])


@router.get("")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every business where you are the CA, with what needs attention. CAs only."""
    return service.overview(db, user)


@router.post("", status_code=201)
def add_client(data: ClientIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Set up a new client's business and login, with you on their team as CA. CAs only."""
    business, temporary = service.add_client(db, user, data)
    db.commit()
    return {"business_id": business.id, "owner_email": business.email, "temporary_password": temporary}
