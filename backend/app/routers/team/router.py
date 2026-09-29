from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.team import service
from app.routers.team.schemas import MemberAdded, MemberIn, MemberOut, RoleIn
from app.shared.permissions import guard

router = APIRouter(prefix="/team", dependencies=[guard("team")], tags=["team"])


@router.get("", response_model=list[MemberOut])
def list_members(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.list_members(db, business)


@router.post("", response_model=MemberAdded, status_code=201)
def add_member(data: MemberIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Give someone access. An existing Bahi user (say, a CA with other clients) is simply added."""
    member, temporary = service.add_member(db, business, data)
    db.commit()
    return MemberAdded(member=service.to_out(member, business), temporary_password=temporary)


@router.put("/{member_id}", response_model=MemberOut)
def change_role(
    member_id: int, data: RoleIn, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    member = service.change_role(db, business, member_id, data.role)
    db.commit()
    return service.to_out(member, business)


@router.delete("/{member_id}", status_code=204)
def remove(member_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    service.remove_member(db, business, member_id)
    db.commit()
    return Response(status_code=204)
