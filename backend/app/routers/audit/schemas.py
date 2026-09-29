from datetime import datetime

from pydantic import BaseModel, field_serializer

from app.shared.schemas import ORM


class AuditOut(ORM):
    id: int
    created_at: datetime
    user_name: str
    action: str
    entity_type: str
    entity_id: int
    label: str
    changes: dict[str, list]
    exists: bool = True  # whether the record can still be opened

    @field_serializer("created_at")
    def _utc(self, value: datetime) -> str:
        # SQLite drops the timezone; stored values are UTC, so say so for the browser.
        return value.replace(tzinfo=None).isoformat() + "Z"


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
