from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.security import create_token, get_business, get_current_user
from app.db.models import Business, User
from app.db.session import get_db
from app.routers.auth import service
from app.routers.auth.schemas import (
    ForgotIn,
    GoogleIn,
    LoginIn,
    MeOut,
    PasswordIn,
    RegisterIn,
    ResetIn,
    TokenIn,
    TokenOut,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _token(user: User) -> TokenOut:
    return TokenOut(access_token=create_token(user), user=user)


@router.get("/options")
def options(db: Session = Depends(get_db)):
    return service.options(db)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, request: Request, db: Session = Depends(get_db)):
    user = service.register(db, data, _ip(request))
    db.commit()
    service.send_verification(user)
    return _token(user)


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    return _token(service.login(db, data.email, data.password, _ip(request)))


@router.get("/me", response_model=MeOut)
def me(
    user: User = Depends(get_current_user), business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    return service.me(db, user, business)


@router.post("/password", response_model=TokenOut)
def change_password(data: PasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Change the password and sign out every other session. Returns a fresh token for this one."""
    service.change_password(user, data.current_password, data.new_password)
    db.commit()
    return _token(user)


@router.post("/forgot")
def forgot_password(data: ForgotIn, request: Request, db: Session = Depends(get_db)):
    """Email a reset link. Same answer whether or not the account exists."""
    service.forgot_password(db, data.email, _ip(request))
    return {"ok": True}


@router.post("/reset", response_model=TokenOut)
def reset_password(data: ResetIn, db: Session = Depends(get_db)):
    """Set a new password from an emailed link, sign out every session, and log in here."""
    user = service.reset_password(db, data.token, data.new_password)
    db.commit()
    return _token(user)


@router.post("/verify-email")
def verify_email(data: TokenIn, db: Session = Depends(get_db)):
    user = service.verify_email(db, data.token)
    db.commit()
    return {"ok": True, "email": user.email}


@router.post("/verify-email/resend")
def resend_verification(user: User = Depends(get_current_user)):
    return {"ok": True, "sent": service.resend_verification(user)}


@router.post("/google")
def google(data: GoogleIn, request: Request, db: Session = Depends(get_db)):
    """Log in with a Google ID token. A new person gets `{"signup": ...}` back and is asked for a business name."""
    result = service.google(db, data.credential, data.business_name, _ip(request))
    if isinstance(result, dict):
        return result
    db.commit()
    return {"access_token": create_token(result), "token_type": "bearer", "user": UserOut.model_validate(result)}
