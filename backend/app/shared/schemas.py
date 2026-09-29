from typing import Literal

from pydantic import BaseModel, ConfigDict

InvoiceType = Literal["sale", "purchase", "estimate", "credit_note", "debit_note"]


PartyType = Literal["customer", "supplier"]


PaymentMode = Literal["cash", "upi", "bank", "cheque", "card"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


AccountType = Literal["asset", "liability", "equity", "income", "expense"]
