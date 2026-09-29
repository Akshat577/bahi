from pydantic import BaseModel, Field

from app.core.config import PASSWORD_MIN_LENGTH
from app.routers.business.schemas import BusinessOut, BusinessRef
from app.shared.schemas import ORM


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)
    business_name: str = Field(min_length=1, max_length=200)


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(ORM):
    id: int
    name: str
    email: str
    email_verified: bool = False


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MeOut(BaseModel):
    user: UserOut
    business: BusinessOut
    role: str
    role_label: str
    permissions: dict[str, str]  # area → read | write | full
    can_lock: bool
    businesses: list[BusinessRef]  # every business this user can switch to


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class ForgotIn(BaseModel):
    email: str = Field(max_length=255)


class ResetIn(BaseModel):
    token: str = Field(max_length=2000)
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class TokenIn(BaseModel):
    token: str = Field(max_length=2000)


class GoogleIn(BaseModel):
    credential: str = Field(max_length=4000)
    business_name: str | None = Field(default=None, max_length=200)
