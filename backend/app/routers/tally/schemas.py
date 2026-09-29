from typing import Literal

from pydantic import BaseModel, Field


class MappingIn(BaseModel):
    kind: Literal["account", "party", "walkin", "retained"]
    ref_id: int = 0
    tally_name: str | None = Field(default=None, max_length=200)
    tally_group: str | None = None


class KeyIn(BaseModel):
    label: str = Field(min_length=1, max_length=100)
