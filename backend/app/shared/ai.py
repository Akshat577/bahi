"""Gemini calls. Every caller must cope with `available()` being False: the app works without a key."""

import functools
import json
import logging
import time

from pydantic import BaseModel

from app.core.config import settings

log = logging.getLogger(__name__)


class AIError(Exception):
    pass


def available() -> bool:
    if settings.GEMINI_BACKEND == "vertex":
        return bool(settings.GOOGLE_CLOUD_PROJECT)
    return bool(settings.GEMINI_API_KEY)


@functools.cache
def _client():
    """One client for the life of the process. It must stay referenced: the SDK closes a client's
    connection when the object is garbage-collected, which breaks a call made on a temporary one."""
    from google import genai  # imported lazily so the app starts even without the SDK configured

    if settings.GEMINI_BACKEND == "vertex":
        # Service account credentials come from GOOGLE_APPLICATION_CREDENTIALS (or the platform's identity).
        return genai.Client(
            vertexai=True, project=settings.GOOGLE_CLOUD_PROJECT, location=settings.GOOGLE_CLOUD_LOCATION
        )
    return genai.Client(api_key=settings.GEMINI_API_KEY)


# Models that told us they aren't available to this key; skipped until the API restarts.
_unavailable: set[str] = set()


def _generate(contents: list, schema, thinking: bool = True):
    from google.genai import types

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema,
        temperature=0,
        **({} if thinking else {"thinking_config": types.ThinkingConfig(thinking_budget=0)}),
    )
    client = _client()
    busy = False
    # When every model is busy, wait and go round again: overload spikes usually pass within seconds.
    for attempt, pause in enumerate(RETRY_PAUSES):
        if attempt:
            time.sleep(pause)
        result = _try_models(client, contents, config)
        if result is not _BUSY:
            return result
        busy = True
    if busy:
        raise AIError("The AI service is busy right now. Try again in a minute.")


RETRY_PAUSES = (0, 10, 30)  # free-tier quotas reset per minute
_BUSY = object()


def _try_models(client, contents, config):
    from google.genai import errors

    busy = False
    for model in [m for m in settings.GEMINI_MODELS if m not in _unavailable]:
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
        except errors.APIError as e:
            log.warning("Gemini %s failed: %s %s", model, e.code, e.message)
            if e.code == 404:  # retired, or not offered to this key
                _unavailable.add(model)
                continue
            if e.code in (429, 500, 503, 504):  # busy or rate-limited: try the next model
                busy = True
                continue
            if e.code in (400, 401, 403) and "key" in (e.message or "").lower():
                raise AIError("The Gemini API key was rejected. Check GEMINI_API_KEY in backend/.env.") from e
            raise AIError(
                f"The AI service returned an error ({e.code}). Try again, or upload the CSV/Excel statement."
            ) from e
        except Exception as e:  # network trouble
            log.warning("Gemini %s failed: %s", model, e)
            raise AIError("Couldn't reach the AI service. Check the internet connection and try again.") from e
        if response.parsed is not None:
            return response.parsed
        try:
            return json.loads(response.text or "")
        except json.JSONDecodeError as e:
            raise AIError("AI returned an unreadable answer. Try again.") from e
    if busy:
        return _BUSY
    raise AIError(
        f"None of the configured AI models ({', '.join(settings.GEMINI_MODELS)}) is available for this API key. Set GEMINI_MODEL in backend/.env."
    )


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
        raise AIError(
            "Reading PDF statements needs AI. Add GEMINI_API_KEY to backend/.env, or upload the CSV/Excel version of the statement."
        )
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


def categorise(
    business_name: str,
    lines: list[dict],
    parties: list[dict],
    expenses: list[dict],
    others: list[dict],
    money: list[dict],
) -> list[dict]:
    if not available() or not lines:
        return []
    prompt = CATEGORISE_PROMPT.format(
        business=business_name,
        parties=json.dumps(parties),
        expenses=json.dumps(expenses),
        others=json.dumps(others),
        money=json.dumps(money),
        lines=json.dumps(lines),
    )
    result = _generate([prompt], list[_Guess], thinking=False)
    return [g.model_dump() if isinstance(g, BaseModel) else g for g in result]


# --- purchase bills ---


class _BillLine(BaseModel):
    description: str
    hsn: str | None = None
    quantity: float | None = None
    unit: str | None = None
    rate: float | None = None  # unit price as printed
    discount_percent: float | None = None
    gst_rate: float | None = None  # total GST % for the line: CGST% + SGST%, or IGST%
    amount: float | None = None  # the line's amount as printed


class _Party(BaseModel):
    name: str | None = None
    gstin: str | None = None
    address: str | None = None
    state: str | None = None
    phone: str | None = None
    email: str | None = None


class _Bill(BaseModel):
    supplier: _Party
    invoice_number: str | None = None
    invoice_date: str | None = None  # YYYY-MM-DD
    due_date: str | None = None
    lines: list[_BillLine]
    rates_include_gst: bool = False
    taxable_total: float | None = None
    cgst: float | None = None
    sgst: float | None = None
    igst: float | None = None
    round_off: float | None = None
    grand_total: float | None = None


BILL_PROMPT = """You are reading a purchase bill (a GST tax invoice) that a supplier in India issued to the buyer
"{business}"{gstin}. Read it exactly as printed; never invent a value, use null when it isn't there.
- supplier: the SELLER who issued the bill (its name, GSTIN, address, state, phone, email). Not the buyer.
- invoice_number and invoice_date of the bill. Dates as YYYY-MM-DD; Indian bills write dates day-first
  (03/04/2026 is 3 April 2026).
- lines: every item row, in order. description as printed; hsn (HSN/SAC code); quantity; unit (PCS, KG, NOS...);
  rate = the unit price as printed; discount_percent if printed; gst_rate = the line's total GST percent
  (CGST% + SGST%, or IGST%); amount = the line amount as printed.
  If only a line amount and quantity are printed, rate = amount / quantity.
- rates_include_gst: true only if the rate column already includes GST (common on retail bills).
- Totals as printed: taxable_total, cgst, sgst, igst, round_off, grand_total.
- Skip rows that are not items: subtotals, tax lines, freight shown only in totals, bank details, notes."""


def extract_bill(content: bytes, mime_type: str, business: str, gstin: str | None) -> dict:
    """Read a supplier's bill (photo or PDF) into structured fields. The caller checks and cleans them."""
    from google.genai import types

    if not available():
        raise AIError("Reading bills needs AI. Add GEMINI_API_KEY to backend/.env.")
    prompt = BILL_PROMPT.format(business=business, gstin=f" (GSTIN {gstin})" if gstin else "")
    # Copying a printed table needs no step-by-step reasoning; without it the read is much faster, same result.
    result = _generate([types.Part.from_bytes(data=content, mime_type=mime_type), prompt], _Bill, thinking=False)
    return result.model_dump() if isinstance(result, BaseModel) else result
