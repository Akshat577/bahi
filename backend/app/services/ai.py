"""Gemini calls. Every caller must cope with `available()` being False: the app works without a key."""

import functools
import json
import logging

from pydantic import BaseModel

from ..config import GEMINI_API_KEY, GEMINI_MODEL

log = logging.getLogger(__name__)


class AIError(Exception):
    pass


def available() -> bool:
    return bool(GEMINI_API_KEY)


@functools.cache
def _client():
    """One client for the life of the process. It must stay referenced: the SDK closes a client's
    connection when the object is garbage-collected, which breaks a call made on a temporary one."""
    from google import genai  # imported lazily so the app starts even without the SDK configured

    return genai.Client(api_key=GEMINI_API_KEY)


def _generate(contents: list, schema, thinking: bool = True):
    from google.genai import types

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema,
        temperature=0,
        **({} if thinking else {"thinking_config": types.ThinkingConfig(thinking_budget=0)}),
    )
    client = _client()
    try:
        response = client.models.generate_content(model=GEMINI_MODEL, contents=contents, config=config)
    except Exception as e:  # network, quota, bad key
        log.warning("Gemini call failed: %s", e)
        raise AIError(f"AI service error: {e}") from e
    if response.parsed is not None:
        return response.parsed
    try:
        return json.loads(response.text or "")
    except json.JSONDecodeError as e:
        raise AIError("AI returned an unreadable answer") from e


# --- statement extraction ---

class _Txn(BaseModel):
    date: str  # YYYY-MM-DD
    description: str
    reference: str | None = None
    debit: float | None = None  # money out
    credit: float | None = None  # money in
    balance: float | None = None


class _Statement(BaseModel):
    account_number: str | None = None
    opening_balance: float | None = None
    closing_balance: float | None = None
    transactions: list[_Txn]


EXTRACT_PROMPT = """You are reading an Indian bank account statement.
Return every transaction row in order, exactly as printed. Rules:
- date as YYYY-MM-DD. Indian statements write dates day-first (03/04/2026 is 3 April 2026).
- description: the full narration text, joined into one line.
- reference: cheque number, UTR or reference number if printed in its own column, else null.
- debit = money going out (withdrawal), credit = money coming in (deposit). Exactly one of them per row.
- balance: the running balance after the row if printed. If marked "Dr" it is negative.
- Skip opening/closing balance lines, page headers, totals and summaries; report them only in
  opening_balance and closing_balance."""


def extract_statement(content: bytes, mime_type: str) -> dict:
    """Read transactions from a statement file (PDF, or a spreadsheet the column detector couldn't read)."""
    from google.genai import types

    if not available():
        raise AIError("Reading PDF statements needs AI. Add GEMINI_API_KEY to backend/.env, or upload the CSV/Excel version of the statement.")
    if mime_type.startswith("text/"):
        part = EXTRACT_PROMPT + "\n\nStatement:\n" + content.decode("utf-8", "replace")[:200_000]
        result = _generate([part], _Statement)
    else:
        result = _generate([types.Part.from_bytes(data=content, mime_type=mime_type), EXTRACT_PROMPT], _Statement)
    return result.model_dump() if isinstance(result, BaseModel) else result


# --- categorisation ---

class _Guess(BaseModel):
    line_id: int
    kind: str  # receipt | payment | expense | transfer | journal
    party_id: int | None = None
    account_id: int | None = None
    new_account_name: str | None = None
    confidence: float
    reason: str


CATEGORISE_PROMPT = """You are an Indian accountant booking bank statement lines into the books of "{business}".
For each line choose how to book it:
- "receipt": money received from a customer or party (amount > 0). Set party_id.
- "payment": money paid to a supplier or party (amount < 0). Set party_id.
- "expense": a business expense (amount < 0). Set account_id to an expense account, or new_account_name
  (short, e.g. "Bank Charges", "Fuel", "Software Subscriptions") if none fits.
- "transfer": movement between the business's own cash/bank accounts (ATM withdrawal, cash deposit,
  self transfer). Set account_id to the other cash/bank account.
- "journal": anything else: interest received, loans, capital introduced, tax payments, refunds.
  Set account_id, or new_account_name with the account it should go to.
Only use party_id / account_id values from the lists below. Match parties by name, including
abbreviations in UPI/NEFT narrations (e.g. "UPI/SHARMA TRAD/..." is "Sharma Traders").
confidence is 0 to 1: be honest, use below 0.5 when guessing. reason: under 12 words.

Parties: {parties}
Expense accounts: {expenses}
Other accounts: {others}
Cash/bank accounts: {money}

Lines (amount > 0 is money in):
{lines}"""


def categorise(business_name: str, lines: list[dict], parties: list[dict], expenses: list[dict],
               others: list[dict], money: list[dict]) -> list[dict]:
    if not available() or not lines:
        return []
    prompt = CATEGORISE_PROMPT.format(
        business=business_name, parties=json.dumps(parties), expenses=json.dumps(expenses),
        others=json.dumps(others), money=json.dumps(money), lines=json.dumps(lines),
    )
    result = _generate([prompt], list[_Guess], thinking=False)
    return [g.model_dump() if isinstance(g, BaseModel) else g for g in result]
