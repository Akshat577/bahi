from datetime import date

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, PayloadTooLarge
from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.bank import imports
from app.routers.bank import service as reconcile
from app.routers.common import run_bulk
from app.shared import ai
from app.shared.permissions import guard

router = APIRouter(prefix="/bank", dependencies=[guard("banking")], tags=["banking"])


@router.get("/status")
def status():
    return {"ai_available": ai.available()}


@router.post("/import", status_code=201)
def import_statement(
    account_id: int = Form(...),
    file: UploadFile = File(...),
    use_ai: bool = Form(True),
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    # A plain `def`: FastAPI runs it in a worker thread, so a slow AI read doesn't freeze other requests.
    content = file.file.read(imports.MAX_UPLOAD + 1)  # never hold more than the cap in memory
    if len(content) > imports.MAX_UPLOAD:
        raise PayloadTooLarge("File is larger than 15 MB")
    result = imports.import_statement(db, business, account_id, file.filename, content, use_ai)
    db.commit()
    return result


@router.get("/statements")
def list_statements(
    account_id: int | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    return imports.list_statements(db, business, account_id)


@router.delete("/statements/{statement_id}", status_code=204)
def delete_statement(statement_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Remove an import. Entries already booked from it stay in the books."""
    imports.delete_statement(db, business, statement_id)
    db.commit()
    return Response(status_code=204)


@router.get("/lines")
def list_lines(
    account_id: int,
    status: str | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return reconcile.list_lines(db, business, account_id, status)


@router.get("/lines/{line_id}/candidates")
def line_candidates(line_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return reconcile.candidates(db, business, reconcile.get_line(db, business, line_id))


class MatchIn(BaseModel):
    type: str
    id: int


@router.post("/lines/{line_id}/match")
def match(line_id: int, data: MatchIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    line = reconcile.match_line(db, business, line_id, data.type, data.id)
    db.commit()
    return reconcile.line_out(db, line)


class BookItem(BaseModel):
    line_id: int
    kind: str
    party_id: int | None = None
    account_id: int | None = None
    account_name: str | None = None


class BookIn(BaseModel):
    items: list[BookItem]


@router.post("/book")
def book(data: BookIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Book several lines at once. Each line is saved on its own; failures come back with the reason."""
    items = {i.line_id: i for i in data.items}

    def book_one(line_id: int):
        item = items[line_id]
        line = reconcile.get_line(db, business, line_id)
        reconcile.book(db, business, line, item.kind, item.party_id, item.account_id, item.account_name)

    return run_bulk(db, list(items), book_one)


@router.post("/lines/{line_id}/undo")
def undo(line_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    line = reconcile.undo_line(db, business, line_id)
    db.commit()
    return reconcile.line_out(db, line)


@router.post("/lines/{line_id}/ignore")
def ignore(line_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    line = reconcile.ignore_line(db, business, line_id)
    db.commit()
    return reconcile.line_out(db, line)


class BulkIn(BaseModel):
    action: str  # ignore | undo
    line_ids: list[int]


@router.post("/lines/bulk")
def bulk(data: BulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Ignore or undo many lines at once. Each line is saved on its own."""
    if data.action == "ignore":
        return run_bulk(db, data.line_ids, lambda i: reconcile.ignore_line(db, business, i, strict=False))
    if data.action == "undo":
        return run_bulk(db, data.line_ids, lambda i: reconcile.undo_line(db, business, i))
    raise BadRequest("action must be ignore or undo")


@router.post("/suggest")
def resuggest(account_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Run matching and suggestions again, e.g. after adding parties or an AI key."""
    result = reconcile.rematch(db, business, account_id)
    db.commit()
    return result


@router.get("/reconciliation")
def reconciliation(
    account_id: int,
    as_of: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    imports.money_account(db, business, account_id)
    return reconcile.statement(db, business, account_id, as_of or date.today())
