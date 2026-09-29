from pydantic import BaseModel, Field

from app.core.config import PASSWORD_MIN_LENGTH


class MemberOut(BaseModel):
    id: int
    user_id: int
    name: str
    email: str
    role: str
    role_label: str
    is_you: bool


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    role: str
    password: str | None = Field(default=None, min_length=PASSWORD_MIN_LENGTH, max_length=128)


class MemberAdded(BaseModel):
    member: MemberOut
    # Only when a new login was created without a chosen password: shown once, share it privately.
    temporary_password: str | None = None


class RoleIn(BaseModel):
    role: str
