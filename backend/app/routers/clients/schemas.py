from pydantic import BaseModel, Field


class ClientIn(BaseModel):
    business_name: str = Field(min_length=1, max_length=200)
    owner_name: str = Field(min_length=1, max_length=100)
    owner_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    gstin: str | None = Field(default=None, max_length=15)
    state: str | None = None
    phone: str | None = None
