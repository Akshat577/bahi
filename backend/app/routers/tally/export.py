"""Export the books to TallyPrime.

Produces Tally's own XML import format (the same file works for Import > Masters/Transactions in TallyPrime
and for posting to TallyPrime's HTTP server on port 9000):

  masters   one LEDGER per Bahi account and party, under Tally's standard groups, with opening balances
            as at the start of the export period. Income and expense balances from earlier periods are
            carried into a "Retained Earnings (Bahi)" ledger, since Tally starts P&L ledgers at zero.
  vouchers  every sale, purchase, receipt, payment, expense, journal, contra and credit/debit note in the
            period, as accounting vouchers. Party lines carry bill-wise references (New Ref / Agst Ref /
            On Account) and every voucher has a stable REMOTEID, so re-importing a period updates vouchers
            instead of duplicating them.

Tally's signs: a debit is a negative AMOUNT with ISDEEMEDPOSITIVE=Yes; a credit is positive with No.
Stock is not exported: closing stock in Tally comes from its own inventory or a manual closing-stock entry.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from xml.sax.saxutils import escape, quoteattr

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, InternalError
from app.db.models import Account, Business, Party, TallyLedgerName
from app.shared.accounting import CASH_BANK, Books, Voucher
from app.shared.gst import r2

# Tally's predefined groups a Bahi ledger can go under (shown as choices when mapping).
TALLY_GROUPS = [
    "Bank Accounts",
    "Bank OD A/c",
    "Capital Account",
    "Cash-in-Hand",
    "Current Assets",
    "Current Liabilities",
    "Deposits (Asset)",
    "Direct Expenses",
    "Direct Incomes",
    "Duties & Taxes",
    "Fixed Assets",
    "Indirect Expenses",
    "Indirect Incomes",
    "Investments",
    "Loans & Advances (Asset)",
    "Loans (Liability)",
    "Provisions",
    "Purchase Accounts",
    "Reserves & Surplus",
    "Sales Accounts",
    "Secured Loans",
    "Sundry Creditors",
    "Sundry Debtors",
    "Suspense A/c",
    "Unsecured Loans",
]
# Names Tally already uses for groups: a ledger can't share one.
_RESERVED = {g.lower() for g in TALLY_GROUPS} | {
    "primary",
    "profit & loss a/c",
    "branch / divisions",
    "stock-in-hand",
    "misc. expenses (asset)",
    "sales accounts",
    "purchase accounts",
}
GST_HEAD = {
    "input_cgst": "Central Tax",
    "output_cgst": "Central Tax",
    "input_sgst": "State Tax",
    "output_sgst": "State Tax",
    "input_igst": "Integrated Tax",
    "output_igst": "Integrated Tax",
}
VCH_TYPE = {
    "Sale": "Sales",
    "Purchase": "Purchase",
    "Receipt": "Receipt",
    "Payment": "Payment",
    "Expense": "Payment",
    "Credit Note": "Credit Note",
    "Debit Note": "Debit Note",
    "Journal": "Journal",
}
NUMBER_PREFIX = {"Receipt": "RCPT", "Payment": "PAY", "Expense": "EXP"}
WALKIN = "Walk-in Customers"
RETAINED = "Retained Earnings (Bahi)"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _default_group(a: Account) -> str:
    if a.subtype == "cash":
        return "Cash-in-Hand"
    if a.subtype == "bank":
        return "Bank Accounts"
    if a.subtype == "tax":
        return "Duties & Taxes"
    if a.system_key in ("sales", "sales_returns"):
        return "Sales Accounts"
    if a.system_key in ("purchases", "purchase_returns"):
        return "Purchase Accounts"
    return {
        "asset": "Current Assets",
        "liability": "Current Liabilities",
        "equity": "Capital Account",
        "income": "Indirect Incomes",
        "expense": "Indirect Expenses",
    }[a.type]


def _state_name(state: str | None) -> str | None:
    return state.split("-", 1)[1] if state and "-" in state else state


def _x(text) -> str:
    return escape(_CONTROL.sub("", str(text)))


def _amt(debit_positive: float) -> str:
    """Tally writes debits as negative amounts."""
    return f"{-r2(debit_positive) + 0:.2f}"  # + 0 turns -0.00 into 0.00


def _tally_date(d: date) -> str:
    return d.strftime("%Y%m%d")


@dataclass
class Ledger:
    key: tuple  # ("account", id) | ("party", id) | ("walkin", 0) | ("retained", 0)
    name: str
    group: str
    default_name: str
    default_group: str
    party: Party | None = None
    account: Account | None = None


class TallyExport:
    def __init__(self, db: Session, business: Business):
        self.db, self.business = db, business
        self.books = Books(db, business)
        self.ledgers = self._ledgers()

    # -- names --

    def _ledgers(self) -> dict[tuple, Ledger]:
        overrides = {
            (o.kind, o.ref_id): o
            for o in self.db.scalars(select(TallyLedgerName).where(TallyLedgerName.business_id == self.business.id))
        }
        chart = self.books.chart
        control = {chart["ar"].id, chart["ap"].id}
        items: list[Ledger] = []
        for a in sorted(self.books.accounts.values(), key=lambda a: (a.type, a.name.lower())):
            if a.id in control:
                continue  # parties are the ledgers under Sundry Debtors/Creditors
            items.append(Ledger(("account", a.id), a.name, _default_group(a), a.name, _default_group(a), account=a))
        for p in sorted(self.books.parties.values(), key=lambda p: p.name.lower()):
            group = "Sundry Creditors" if p.party_type == "supplier" else "Sundry Debtors"
            items.append(Ledger(("party", p.id), p.name, group, p.name, group, party=p))
        items.append(Ledger(("walkin", 0), WALKIN, "Sundry Debtors", WALKIN, "Sundry Debtors"))
        items.append(Ledger(("retained", 0), RETAINED, "Reserves & Surplus", RETAINED, "Reserves & Surplus"))

        used: set[str] = set()
        out = {}
        for led in items:
            o = overrides.get((led.key[0], led.key[1]))
            if o and o.tally_group:
                led.group = o.tally_group
            name = (o.tally_name if o and o.tally_name else led.name).strip()
            if name.lower() in _RESERVED:
                name = f"{name} A/c"
            base, n = name, 2
            while name.lower() in used:  # Tally ledger names are unique, ignoring case
                name = f"{base} ({n})"
                n += 1
            used.add(name.lower())
            led.name = name
            out[led.key] = led
        return out

    def _ledger_for(self, account_id: int, party_id: int | None) -> Ledger:
        chart = self.books.chart
        if account_id in (chart["ar"].id, chart["ap"].id):
            return self.ledgers[("party", party_id)] if party_id else self.ledgers[("walkin", 0)]
        return self.ledgers[("account", account_id)]

    # -- masters --

    def opening_balances(self, date_from: date | None) -> dict[tuple, float]:
        """Debit-positive balance of each ledger as the export period starts."""
        before = (
            [self.books.opening()] if date_from is None else self.books.vouchers(None, date_from - timedelta(days=1))
        )
        bal: dict[tuple, float] = defaultdict(float)
        for v in before:
            for line in v.lines:
                led = self._ledger_for(line.account_id, line.party_id)
                if led.account is not None and led.account.type in ("income", "expense"):
                    bal[("retained", 0)] += line.net  # last period's profit, carried forward
                else:
                    bal[led.key] += line.net
        return {k: r2(v) for k, v in bal.items() if abs(r2(v)) >= 0.005}

    def masters_xml(
        self, date_from: date | None, with_openings: bool = True, billwise: bool = True, company: str | None = None
    ) -> str:
        openings = self.opening_balances(date_from) if with_openings else {}
        start = date_from or self._first_date()
        msgs = []
        for led in self.ledgers.values():
            if led.key[0] in ("walkin", "retained") and led.key not in openings and not self._used(led):
                continue  # only create helper ledgers that are needed
            parts = [f"<NAME>{_x(led.name)}</NAME>", f"<PARENT>{_x(led.group)}</PARENT>"]
            is_party = led.key[0] in ("party", "walkin")
            if is_party:
                parts.append(f"<ISBILLWISEON>{'Yes' if billwise else 'No'}</ISBILLWISEON>")
            opening = openings.get(led.key, 0.0)
            if opening:
                parts.append(f"<OPENINGBALANCE>{_amt(opening)}</OPENINGBALANCE>")
                if is_party and billwise:
                    parts.append(
                        "<BILLALLOCATIONS.LIST>"
                        f"<BILLDATE>{_tally_date(start)}</BILLDATE><NAME>Opening Balance</NAME>"
                        f"<ISADVANCE>No</ISADVANCE><OPENINGBALANCE>{_amt(opening)}</OPENINGBALANCE>"
                        "</BILLALLOCATIONS.LIST>"
                    )
            if led.account is not None and led.account.system_key in GST_HEAD:
                parts.append(f"<TAXTYPE>GST</TAXTYPE><GSTDUTYHEAD>{GST_HEAD[led.account.system_key]}</GSTDUTYHEAD>")
            if led.account is not None and led.account.details:
                parts.append(f"<NARRATION>{_x(led.account.details)}</NARRATION>")
            p = led.party
            if p is not None:
                if p.address:
                    lines = [ln.strip() for ln in p.address.splitlines() if ln.strip()][:5]
                    parts.append(
                        '<ADDRESS.LIST TYPE="String">'
                        + "".join(f"<ADDRESS>{_x(ln)}</ADDRESS>" for ln in lines)
                        + "</ADDRESS.LIST>"
                    )
                parts.append("<COUNTRYNAME>India</COUNTRYNAME>")
                if p.state:
                    parts.append(f"<LEDSTATENAME>{_x(_state_name(p.state))}</LEDSTATENAME>")
                if p.phone:
                    parts.append(f"<LEDGERMOBILE>{_x(p.phone)}</LEDGERMOBILE>")
                if p.email:
                    parts.append(f"<EMAIL>{_x(p.email)}</EMAIL>")
                if p.gstin:
                    parts.append(
                        f"<GSTREGISTRATIONTYPE>Regular</GSTREGISTRATIONTYPE><PARTYGSTIN>{_x(p.gstin)}</PARTYGSTIN>"
                    )
                else:
                    kind = "Unregistered" if p.party_type == "supplier" else "Consumer"
                    parts.append(f"<GSTREGISTRATIONTYPE>{kind}</GSTREGISTRATIONTYPE>")
            msgs.append(
                f'<LEDGER NAME={quoteattr(_CONTROL.sub("", led.name))} ACTION="Create">{"".join(parts)}</LEDGER>'
            )
        return _envelope("All Masters", msgs, company)

    def _first_date(self) -> date:
        dated = [v.date for v in self.books.vouchers() if v.date]
        return min(dated) if dated else date.today()

    def _used(self, led: Ledger) -> bool:
        if not hasattr(self, "_used_keys"):
            self._used_keys = {
                self._ledger_for(line.account_id, line.party_id).key for v in self.books.vouchers() for line in v.lines
            }
        return led.key in self._used_keys

    # -- vouchers --

    def voucher_type(self, v: Voucher) -> str:
        if v.kind == "Journal" and all(self.books.accounts[line.account_id].subtype in CASH_BANK for line in v.lines):
            return "Contra"  # a transfer between the business's own cash and bank accounts
        return VCH_TYPE[v.kind]

    def vouchers_xml(
        self, date_from: date | None, date_to: date | None, billwise: bool = True, company: str | None = None
    ) -> tuple[str, int]:
        msgs = []
        for v in self.books.vouchers(date_from, date_to):
            if v.kind == "Opening":
                continue
            msgs.append(self._voucher(v, billwise))
        return _envelope("Vouchers", msgs, company), len(msgs)

    def _voucher(self, v: Voucher, billwise: bool) -> str:
        # Merge lines per ledger: Tally shows one line per ledger in a voucher.
        merged: dict[str, dict] = {}
        for line in v.lines:
            led = self._ledger_for(line.account_id, line.party_id)
            m = merged.setdefault(led.name, {"net": 0.0, "party": led.key[0] in ("party", "walkin")})
            m["net"] += line.net
        total = r2(sum(m["net"] for m in merged.values()))
        if abs(total) >= 0.01:
            raise InternalError(f"Voucher {v.kind} {v.ref or v.source_id} doesn't balance ({total}); not exported")

        vtype = self.voucher_type(v)
        number = (
            v.ref
            if v.kind in ("Sale", "Purchase", "Credit Note", "Debit Note", "Journal") and v.ref
            else f"{NUMBER_PREFIX.get(v.kind, 'JV')}-{v.source_id}"
        )
        party_names = [name for name, m in merged.items() if m["party"]]
        entries = []
        # Debits first, like Tally prints a voucher.
        for name, m in sorted(merged.items(), key=lambda kv: kv[1]["net"] <= 0):
            net = r2(m["net"])
            if abs(net) < 0.005:
                continue
            entry = [
                f"<LEDGERNAME>{_x(name)}</LEDGERNAME>",
                f"<ISDEEMEDPOSITIVE>{'Yes' if net > 0 else 'No'}</ISDEEMEDPOSITIVE>",
            ]
            if m["party"]:
                entry.append("<ISPARTYLEDGER>Yes</ISPARTYLEDGER>")
            entry.append(f"<AMOUNT>{_amt(net)}</AMOUNT>")
            if m["party"] and billwise and v.bill:
                bill_type, bill_name = v.bill
                entry.append(
                    "<BILLALLOCATIONS.LIST>"
                    + (f"<NAME>{_x(bill_name)}</NAME>" if bill_name else "")
                    + f"<BILLTYPE>{bill_type}</BILLTYPE><AMOUNT>{_amt(net)}</AMOUNT></BILLALLOCATIONS.LIST>"
                )
            entries.append(f"<LEDGERENTRIES.LIST>{''.join(entry)}</LEDGERENTRIES.LIST>")

        remote_id = f"bahi-{self.business.id}-{v.source}-{v.source_id}"
        head = [
            f"<DATE>{_tally_date(v.date)}</DATE>",
            f"<EFFECTIVEDATE>{_tally_date(v.date)}</EFFECTIVEDATE>",
            f"<VOUCHERTYPENAME>{vtype}</VOUCHERTYPENAME>",
            f"<VOUCHERNUMBER>{_x(number)}</VOUCHERNUMBER>",
            "<PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>",
            "<ISINVOICE>No</ISINVOICE>",
        ]
        if party_names:
            head.append(f"<PARTYLEDGERNAME>{_x(party_names[0])}</PARTYLEDGERNAME>")
        if v.kind in ("Receipt", "Payment") and v.ref:
            head.append(f"<REFERENCE>{_x(v.ref)}</REFERENCE>")
        head.append(f"<NARRATION>{_x(v.narration)}</NARRATION>")
        return (
            f'<VOUCHER REMOTEID={quoteattr(remote_id)} VCHTYPE={quoteattr(vtype)} ACTION="Create">'
            + "".join(head)
            + "".join(entries)
            + "</VOUCHER>"
        )


def _envelope(report: str, messages: list[str], company: str | None) -> str:
    static = f"<STATICVARIABLES><SVCURRENTCOMPANY>{_x(company)}</SVCURRENTCOMPANY></STATICVARIABLES>" if company else ""
    body = "".join(f'<TALLYMESSAGE xmlns:UDF="TallyUDF">{m}</TALLYMESSAGE>' for m in messages)
    return (
        "<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>"
        f"<REQUESTDESC><REPORTNAME>{report}</REPORTNAME>{static}</REQUESTDESC>"
        f"<REQUESTDATA>{body}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"
    )


def ledger_list(db: Session, business: Business, date_from: date | None) -> list[dict]:
    """Every ledger the export will create, for the mapping screen."""
    ex = TallyExport(db, business)
    openings = ex.opening_balances(date_from)
    return [
        {
            "kind": led.key[0],
            "ref_id": led.key[1],
            "name": led.name,
            "group": led.group,
            "default_name": led.default_name,
            "default_group": led.default_group,
            "opening": openings.get(led.key, 0.0),
            "gstin": led.party.gstin if led.party else None,
        }
        for led in ex.ledgers.values()
    ]


def save_mapping(db: Session, business: Business, kind: str, ref_id: int, name: str | None, group: str | None) -> None:
    if group and group not in TALLY_GROUPS:
        raise BadRequest(f"Unknown Tally group: {group}")
    row = db.scalar(
        select(TallyLedgerName).where(
            TallyLedgerName.business_id == business.id, TallyLedgerName.kind == kind, TallyLedgerName.ref_id == ref_id
        )
    )
    name = (name or "").strip() or None
    if name is None and group is None:
        if row:
            db.delete(row)
        return
    if row is None:
        row = TallyLedgerName(business_id=business.id, kind=kind, ref_id=ref_id)
        db.add(row)
    row.tally_name, row.tally_group = name, group
