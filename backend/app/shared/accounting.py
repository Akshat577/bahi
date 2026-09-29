"""Double-entry books.

Sales, purchases, payments and expenses are the source of truth. `Books` turns them, plus manual journal
vouchers and opening balances, into balanced journal postings when a report asks. Nothing is copied into
a second ledger table, so the books can never disagree with the invoices.

Conventions:
- Amounts are debit-positive: a positive balance is a debit balance.
- Every posting to Sundry Debtors/Creditors carries a party. Reports net each party's postings and show
  parties who owe us under Debtors and parties we owe under Creditors, matching the party balances.
- Stock is valued the periodic way: purchases are expensed, and closing stock (quantity on the date at
  the item's purchase price) enters the P&L and balance sheet. Stock that existed before the first
  recorded transaction counts as opening capital.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import BadRequest, NotFound
from app.db.models import (
    Account,
    Business,
    Expense,
    Invoice,
    InvoiceLine,
    Item,
    JournalEntry,
    JournalLine,
    Membership,
    Party,
    Payment,
)
from app.shared.gst import r2

# key, name, type, subtype
SYSTEM_ACCOUNTS = [
    ("cash", "Cash in hand", "asset", "cash"),
    ("bank", "Bank account", "asset", "bank"),
    ("ar", "Sundry Debtors", "asset", "receivable"),
    ("input_cgst", "Input CGST", "asset", "tax"),
    ("input_sgst", "Input SGST", "asset", "tax"),
    ("input_igst", "Input IGST", "asset", "tax"),
    ("ap", "Sundry Creditors", "liability", "payable"),
    ("output_cgst", "Output CGST", "liability", "tax"),
    ("output_sgst", "Output SGST", "liability", "tax"),
    ("output_igst", "Output IGST", "liability", "tax"),
    ("capital", "Capital", "equity", None),
    ("obe", "Opening Balance Equity", "equity", None),
    ("sales", "Sales", "income", None),
    ("sales_returns", "Sales Returns", "income", None),
    ("purchases", "Purchases", "expense", None),
    ("purchase_returns", "Purchase Returns", "expense", None),
    ("round_off", "Round Off", "expense", None),
    ("misc_expense", "Miscellaneous Expenses", "expense", None),
]
TYPE_ORDER = {"asset": 0, "liability": 1, "equity": 2, "income": 3, "expense": 4}
CASH_BANK = ("cash", "bank")
PARTY_SUBTYPES = ("receivable", "payable")


# --- chart of accounts -----------------------------------------------------------------------------


def ensure_chart(db: Session, business: Business) -> dict[str, Account]:
    """Create any missing system accounts and return them by key. Safe to call repeatedly."""
    existing = {
        a.system_key: a
        for a in db.scalars(select(Account).where(Account.business_id == business.id, Account.system_key.is_not(None)))
    }
    for key, name, type_, subtype in SYSTEM_ACCOUNTS:
        if key not in existing:
            existing[key] = Account(business_id=business.id, name=name, type=type_, subtype=subtype, system_key=key)
            db.add(existing[key])
    db.flush()
    return existing


def cash_bank_account(db: Session, business: Business, account_id: int | None, mode: str) -> Account:
    """The account a payment moves money through: the one picked, else cash for cash and the main bank otherwise."""
    if account_id is not None:
        account = db.get(Account, account_id)
        if account is None or account.business_id != business.id:
            raise NotFound("Account not found")
        if account.subtype not in CASH_BANK:
            raise BadRequest(f"{account.name} is not a cash or bank account")
        return account
    chart = ensure_chart(db, business)
    return chart["cash"] if mode == "cash" else chart["bank"]


def expense_account(db: Session, business: Business, category: str) -> Account:
    """Expense categories are expense accounts, matched by name. Creates the account the first time."""
    name = category.strip()
    account = db.scalar(
        select(Account).where(
            Account.business_id == business.id, Account.type == "expense", func.lower(Account.name) == name.lower()
        )
    )
    if account is None:
        account = Account(business_id=business.id, name=name, type="expense")
        db.add(account)
        db.flush()
    return account


def backfill(db: Session) -> None:
    """Bring data from before accounting existed into the books: charts, payment accounts, expense heads."""
    for business in db.scalars(select(Business)).all():
        if not db.scalar(
            select(Membership.id).where(Membership.business_id == business.id, Membership.role == "owner")
        ):
            db.add(Membership(user_id=business.owner_id, business_id=business.id, role="owner"))
        chart = ensure_chart(db, business)
        for model in (Payment, Expense):
            for row in db.scalars(select(model).where(model.business_id == business.id, model.account_id.is_(None))):
                row.account_id = chart["cash" if row.mode == "cash" else "bank"].id
        for category in db.scalars(select(Expense.category).where(Expense.business_id == business.id).distinct()):
            expense_account(db, business, category)
    db.commit()


# --- postings --------------------------------------------------------------------------------------


@dataclass
class Line:
    account_id: int
    debit: float = 0.0
    credit: float = 0.0
    party_id: int | None = None

    @property
    def net(self) -> float:
        return self.debit - self.credit


@dataclass
class Voucher:
    kind: str  # Opening | Sale | Purchase | Receipt | Payment | Expense | Journal
    date: date | None  # None for opening balances, which sit before every dated entry
    ref: str | None
    narration: str
    source: str | None = None  # invoice | payment | expense | journal
    source_id: int | None = None
    lines: list[Line] = field(default_factory=list)
    # Bill-wise reference for the party line: ("New Ref" | "Agst Ref" | "On Account", bill name or None)
    bill: tuple[str, str | None] | None = None

    def post(self, account: Account, amount: float, party_id: int | None = None) -> None:
        """Positive amounts debit, negative amounts credit, zero is skipped."""
        amount = r2(amount)
        if amount > 0:
            self.lines.append(Line(account.id, debit=amount, party_id=party_id))
        elif amount < 0:
            self.lines.append(Line(account.id, credit=-amount, party_id=party_id))


_KIND_ORDER = {
    "Opening": 0,
    "Journal": 1,
    "Purchase": 2,
    "Debit Note": 3,
    "Sale": 4,
    "Credit Note": 5,
    "Receipt": 6,
    "Payment": 7,
    "Expense": 8,
}


def _in_range(d: date | None, date_from: date | None, date_to: date | None) -> bool:
    if d is None:
        return date_from is None
    return (date_from is None or d >= date_from) and (date_to is None or d <= date_to)


class Books:
    def __init__(self, db: Session, business: Business):
        self.db = db
        self.business = business
        self.chart = ensure_chart(db, business)
        self.accounts: dict[int, Account] = {
            a.id: a for a in db.scalars(select(Account).where(Account.business_id == business.id))
        }
        self._expense_by_name = {a.name.lower(): a for a in self.accounts.values() if a.type == "expense"}
        self.parties: dict[int, Party] = {
            p.id: p for p in db.scalars(select(Party).where(Party.business_id == business.id))
        }
        self._movements: list[tuple[int, date, float]] | None = None

    # -- vouchers --

    def _cash_bank(self, account_id: int | None, mode: str) -> Account:
        return self.accounts.get(account_id) or self.chart["cash" if mode == "cash" else "bank"]

    def _party_name(self, party_id: int | None) -> str:
        return self.parties[party_id].name if party_id in self.parties else "Cash"

    def opening(self) -> Voucher:
        v = Voucher("Opening", None, None, "Opening balances")
        obe = self.chart["obe"]
        for party in self.parties.values():
            if party.opening_balance:
                control = self.chart["ar" if party.opening_balance > 0 else "ap"]
                v.post(control, party.opening_balance, party.id)
                v.post(obe, -party.opening_balance)
        for account in self.accounts.values():
            if account.opening_balance and account.id != obe.id:
                v.post(account, account.opening_balance)
                v.post(obe, -account.opening_balance)
        return v

    def vouchers(self, date_from: date | None = None, date_to: date | None = None) -> list[Voucher]:
        """All postings in the period. Opening balances are included only when there is no start date."""
        db, bid, c = self.db, self.business.id, self.chart
        out: list[Voucher] = []
        if date_from is None:
            opening = self.opening()
            if opening.lines:
                out.append(opening)

        def dated(column):
            conds = []
            if date_from:
                conds.append(column >= date_from)
            if date_to:
                conds.append(column <= date_to)
            return conds

        for inv in db.scalars(
            select(Invoice)
            .options(selectinload(Invoice.against))
            .where(Invoice.business_id == bid, Invoice.type != "estimate", *dated(Invoice.date))
        ):
            who = self._party_name(inv.party_id)
            # Bill-wise reference for the party: a sale/purchase opens a bill; a note settles the original one.
            if inv.type in ("sale", "purchase"):
                bill = ("New Ref", inv.number)
            else:
                bill = ("Agst Ref", inv.against.number) if inv.against else ("On Account", None)
            if inv.type == "sale":
                v = Voucher("Sale", inv.date, inv.number, f"Sale to {who}", "invoice", inv.id)
                v.post(c["ar"], inv.total, inv.party_id)
                v.post(c["sales"], -inv.subtotal)
                v.post(c["output_cgst"], -inv.cgst)
                v.post(c["output_sgst"], -inv.sgst)
                v.post(c["output_igst"], -inv.igst)
                v.post(c["round_off"], -inv.round_off)
            elif inv.type == "purchase":
                v = Voucher("Purchase", inv.date, inv.number, f"Purchase from {who}", "invoice", inv.id)
                v.post(c["purchases"], inv.subtotal)
                v.post(c["input_cgst"], inv.cgst)
                v.post(c["input_sgst"], inv.sgst)
                v.post(c["input_igst"], inv.igst)
                v.post(c["round_off"], inv.round_off)
                v.post(c["ap"], -inv.total, inv.party_id)
            elif inv.type == "credit_note":  # mirror of a sale
                v = Voucher("Credit Note", inv.date, inv.number, f"Sales return from {who}", "invoice", inv.id)
                v.post(c["sales_returns"], inv.subtotal)
                v.post(c["output_cgst"], inv.cgst)
                v.post(c["output_sgst"], inv.sgst)
                v.post(c["output_igst"], inv.igst)
                v.post(c["round_off"], inv.round_off)
                v.post(c["ar"], -inv.total, inv.party_id)
            else:  # debit note: mirror of a purchase
                v = Voucher("Debit Note", inv.date, inv.number, f"Purchase return to {who}", "invoice", inv.id)
                v.post(c["ap"], inv.total, inv.party_id)
                v.post(c["purchase_returns"], -inv.subtotal)
                v.post(c["input_cgst"], -inv.cgst)
                v.post(c["input_sgst"], -inv.sgst)
                v.post(c["input_igst"], -inv.igst)
                v.post(c["round_off"], -inv.round_off)
            v.bill = bill
            out.append(v)

        for p in db.scalars(
            select(Payment)
            .options(selectinload(Payment.invoice))
            .where(Payment.business_id == bid, *dated(Payment.date))
        ):
            money = self._cash_bank(p.account_id, p.mode)
            ref = p.invoice.number if p.invoice else p.reference
            who = self._party_name(p.party_id)
            if p.direction == "in":
                v = Voucher("Receipt", p.date, ref, f"Received from {who} ({p.mode})", "payment", p.id)
                v.post(money, p.amount)
                v.post(c["ar"], -p.amount, p.party_id)
            else:
                v = Voucher("Payment", p.date, ref, f"Paid to {who} ({p.mode})", "payment", p.id)
                v.post(c["ap"], p.amount, p.party_id)
                v.post(money, -p.amount)
            v.bill = ("Agst Ref", p.invoice.number) if p.invoice else ("On Account", None)
            out.append(v)

        for e in db.scalars(select(Expense).where(Expense.business_id == bid, *dated(Expense.date))):
            head = self._expense_by_name.get(e.category.strip().lower(), c["misc_expense"])
            v = Voucher("Expense", e.date, None, e.category + (f": {e.notes}" if e.notes else ""), "expense", e.id)
            v.post(head, e.amount)
            v.post(self._cash_bank(e.account_id, e.mode), -e.amount)
            out.append(v)

        for j in db.scalars(
            select(JournalEntry)
            .options(selectinload(JournalEntry.lines))
            .where(JournalEntry.business_id == bid, *dated(JournalEntry.date))
        ):
            v = Voucher("Journal", j.date, j.number, j.narration or "Journal entry", "journal", j.id)
            v.lines = [Line(l.account_id, l.debit, l.credit, l.party_id) for l in j.lines]
            v.bill = ("On Account", None)
            out.append(v)

        out.sort(key=lambda v: (v.date or date.min, _KIND_ORDER[v.kind], v.source_id or 0))
        return out

    # -- balances --

    @staticmethod
    def balances(vouchers: list[Voucher]) -> dict[int, float]:
        bal: dict[int, float] = defaultdict(float)
        for v in vouchers:
            for line in v.lines:
                bal[line.account_id] += line.net
        return {k: r2(x) for k, x in bal.items()}

    def party_nets(self, vouchers: list[Voucher]) -> dict[int | None, float]:
        """Net Debtors/Creditors balance per party (None collects cash sales, which net to zero)."""
        control = {self.chart["ar"].id, self.chart["ap"].id}
        nets: dict[int | None, float] = defaultdict(float)
        for v in vouchers:
            for line in v.lines:
                if line.account_id in control:
                    nets[line.party_id] += line.net
        return {k: r2(x) for k, x in nets.items()}

    def debtors_creditors(self, vouchers: list[Voucher]) -> tuple[float, float]:
        nets = self.party_nets(vouchers).values()
        return r2(sum(n for n in nets if n > 0)), r2(-sum(n for n in nets if n < 0))

    # -- stock --

    def _stock_movements(self) -> list[tuple[int, date, float]]:
        if self._movements is None:
            rows = self.db.execute(
                select(InvoiceLine.item_id, Invoice.date, Invoice.type, InvoiceLine.qty)
                .join(Invoice)
                .where(
                    Invoice.business_id == self.business.id,
                    Invoice.type != "estimate",
                    InvoiceLine.item_id.is_not(None),
                )
            )
            inward = {"purchase", "credit_note"}
            self._movements = [(item_id, d, qty if kind in inward else -qty) for item_id, d, kind, qty in rows]
        return self._movements

    def stock_value(self, as_of: date | None) -> float:
        """Closing stock at purchase price on `as_of`. None means before the first transaction (opening stock)."""
        items = self.db.scalars(select(Item).where(Item.business_id == self.business.id, Item.track_stock)).all()
        later: dict[int, float] = defaultdict(float)
        for item_id, d, delta in self._stock_movements():
            if as_of is None or d > as_of:
                later[item_id] += delta
        return r2(sum(max(i.stock_qty - later[i.id], 0) * i.purchase_price for i in items))

    # -- statements --

    def _named(self, account_id: int, amount: float) -> dict:
        a = self.accounts[account_id]
        return {"account_id": a.id, "name": a.name, "amount": r2(amount)}

    def _of(
        self, bal: dict[int, float], *, type_: str, exclude: tuple = (), subtypes: tuple | None = None
    ) -> list[Account]:
        return sorted(
            (
                a
                for a in self.accounts.values()
                if a.type == type_
                and a.system_key not in exclude
                and (subtypes is None or a.subtype in subtypes)
                and abs(bal.get(a.id, 0)) >= 0.005
            ),
            key=lambda a: a.name.lower(),
        )

    def profit_and_loss(self, date_from: date | None, date_to: date | None) -> dict:
        bal = self.balances([v for v in self.vouchers(date_from, date_to) if v.kind != "Opening"])
        c = self.chart
        sales = r2(-bal.get(c["sales"].id, 0))
        sales_returns = r2(bal.get(c["sales_returns"].id, 0))
        purchases = r2(bal.get(c["purchases"].id, 0))
        purchase_returns = r2(-bal.get(c["purchase_returns"].id, 0))
        opening_stock = self.stock_value(date_from - timedelta(days=1) if date_from else None)
        closing_stock = self.stock_value(date_to or date.today())
        net_sales, net_purchases = r2(sales - sales_returns), r2(purchases - purchase_returns)
        gross = r2(net_sales + closing_stock - opening_stock - net_purchases)
        trading = ("sales", "sales_returns", "purchases", "purchase_returns")
        other_income = [self._named(a.id, -bal[a.id]) for a in self._of(bal, type_="income", exclude=trading)]
        expenses = [self._named(a.id, bal[a.id]) for a in self._of(bal, type_="expense", exclude=trading)]
        other_income_total = r2(sum(x["amount"] for x in other_income))
        expense_total = r2(sum(x["amount"] for x in expenses))
        return {
            "sales": sales,
            "sales_returns": sales_returns,
            "net_sales": net_sales,
            "opening_stock": opening_stock,
            "purchases": purchases,
            "purchase_returns": purchase_returns,
            "net_purchases": net_purchases,
            "closing_stock": closing_stock,
            "gross_profit": gross,
            "other_income": other_income,
            "other_income_total": other_income_total,
            "expenses": expenses,
            "expense_total": expense_total,
            "net_profit": r2(gross + other_income_total - expense_total),
        }

    def trial_balance(self, as_of: date) -> dict:
        vouchers = self.vouchers(None, as_of)
        bal = self.balances(vouchers)
        debtors, creditors = self.debtors_creditors(vouchers)
        rows = []
        for a in sorted(self.accounts.values(), key=lambda a: (TYPE_ORDER[a.type], a.name.lower())):
            if a.subtype in PARTY_SUBTYPES:
                amount = debtors if a.subtype == "receivable" else -creditors
            else:
                amount = bal.get(a.id, 0)
            if abs(amount) >= 0.005:
                rows.append(
                    {
                        "account_id": a.id,
                        "name": a.name,
                        "type": a.type,
                        "debit": r2(amount) if amount > 0 else 0.0,
                        "credit": r2(-amount) if amount < 0 else 0.0,
                    }
                )
        debit, credit = r2(sum(r["debit"] for r in rows)), r2(sum(r["credit"] for r in rows))
        return {
            "as_of": as_of,
            "rows": rows,
            "total_debit": debit,
            "total_credit": credit,
            "balanced": abs(debit - credit) < 0.01,
            "closing_stock": self.stock_value(as_of),
            "opening_stock": self.stock_value(None),
        }

    def balance_sheet(self, as_of: date) -> dict:
        vouchers = self.vouchers(None, as_of)
        bal = self.balances(vouchers)
        debtors, creditors = self.debtors_creditors(vouchers)
        c = self.chart
        closing_stock = self.stock_value(as_of)
        opening_stock = self.stock_value(None)

        gst = r2(sum(bal.get(a.id, 0) for a in self.accounts.values() if a.subtype == "tax"))
        income = sum(bal.get(a.id, 0) for a in self.accounts.values() if a.type in ("income", "expense"))
        profit = r2(-income + closing_stock - opening_stock)

        cash_bank = [self._named(a.id, bal[a.id]) for a in self._of(bal, type_="asset", subtypes=CASH_BANK)]
        other_assets = [self._named(a.id, bal[a.id]) for a in self._of(bal, type_="asset", subtypes=(None,))]
        other_liabilities = [self._named(a.id, -bal[a.id]) for a in self._of(bal, type_="liability", subtypes=(None,))]
        capital = [self._named(a.id, -bal[a.id]) for a in self._of(bal, type_="equity", exclude=("obe",))]

        assets = [
            {"group": "Cash & bank", "rows": cash_bank},
            {"group": "Sundry debtors", "rows": [self._named(c["ar"].id, debtors)] if debtors else []},
            {
                "group": "Stock in hand",
                "rows": [{"account_id": None, "name": "Closing stock", "amount": closing_stock}]
                if closing_stock
                else [],
            },
            {
                "group": "Duties & taxes",
                "rows": [{"account_id": None, "name": "GST input credit", "amount": gst}] if gst > 0 else [],
            },
            {"group": "Other assets", "rows": other_assets},
        ]
        obe = r2(-bal.get(c["obe"].id, 0) + opening_stock)
        liabilities = [
            {
                "group": "Capital",
                "rows": capital
                + ([{"account_id": c["obe"].id, "name": "Opening balance equity", "amount": obe}] if obe else [])
                + [{"account_id": None, "name": "Profit & loss account", "amount": profit}],
            },
            {"group": "Sundry creditors", "rows": [self._named(c["ap"].id, creditors)] if creditors else []},
            {
                "group": "Duties & taxes",
                "rows": [{"account_id": None, "name": "GST payable", "amount": -gst}] if gst < 0 else [],
            },
            {"group": "Other liabilities", "rows": other_liabilities},
        ]
        for side in (assets, liabilities):
            for g in side:
                g["total"] = r2(sum(r["amount"] for r in g["rows"]))
        total_assets = r2(sum(g["total"] for g in assets))
        total_liabilities = r2(sum(g["total"] for g in liabilities))
        return {
            "as_of": as_of,
            "assets": [g for g in assets if g["rows"]],
            "liabilities": [g for g in liabilities if g["rows"]],
            "total_assets": total_assets,
            "total_liabilities": total_liabilities,
            "balanced": abs(total_assets - total_liabilities) < 0.01,
        }

    def ledger(self, account_id: int, date_from: date | None, date_to: date | None) -> dict:
        """Entries on one account with a running balance. The balance is debit-positive."""
        account = self.accounts[account_id]
        before = self.vouchers(None, date_from - timedelta(days=1)) if date_from else []
        opening = r2(sum(l.net for v in before for l in v.lines if l.account_id == account_id))
        running, entries = opening, []
        for v in self.vouchers(date_from, date_to):
            mine = [l for l in v.lines if l.account_id == account_id]
            if not mine:
                continue
            net = r2(sum(l.net for l in mine))
            running = r2(running + net)
            others = [self.accounts[l.account_id].name for l in v.lines if l.account_id != account_id]
            parties = {self._party_name(l.party_id) for l in mine if l.party_id}
            entries.append(
                {
                    "date": v.date,
                    "kind": v.kind,
                    "ref": v.ref,
                    "narration": v.narration,
                    "against": ", ".join(dict.fromkeys(others)) or None,
                    "party": ", ".join(sorted(parties)) or None,
                    "source": v.source,
                    "source_id": v.source_id,
                    "debit": net if net > 0 else 0.0,
                    "credit": -net if net < 0 else 0.0,
                    "balance": running,
                }
            )
        return {
            "account": {"id": account.id, "name": account.name, "type": account.type, "subtype": account.subtype},
            "opening": opening,
            "entries": entries,
            "closing": running,
            "total_debit": r2(sum(e["debit"] for e in entries)),
            "total_credit": r2(sum(e["credit"] for e in entries)),
        }

    def cash_and_bank(self, date_from: date | None, date_to: date | None) -> dict:
        money = sorted(
            (a for a in self.accounts.values() if a.subtype in CASH_BANK),
            key=lambda a: (a.subtype != "cash", a.name.lower()),
        )
        money_ids = {a.id for a in money}
        period = self.vouchers(date_from, date_to)
        before = self.vouchers(None, date_from - timedelta(days=1)) if date_from else []
        opening_bal = self.balances(before)

        summary = []
        for a in money:
            lines = [l for v in period if v.kind != "Opening" for l in v.lines if l.account_id == a.id]
            # Without a start date, the opening balance is the account's own opening entry.
            opening = opening_bal.get(a.id, 0) if date_from else a.opening_balance
            inflow = r2(sum(l.debit for l in lines))
            outflow = r2(sum(l.credit for l in lines))
            summary.append(
                {
                    "account_id": a.id,
                    "name": a.name,
                    "subtype": a.subtype,
                    "opening": r2(opening),
                    "inflow": inflow,
                    "outflow": outflow,
                    "closing": r2(opening + inflow - outflow),
                }
            )

        inflows: dict[str, float] = defaultdict(float)
        outflows: dict[str, float] = defaultdict(float)
        for v in period:
            if v.kind == "Opening":
                continue
            delta = r2(sum(l.net for l in v.lines if l.account_id in money_ids))
            if abs(delta) < 0.005:
                continue  # not a cash movement, or a transfer between our own accounts
            if v.kind == "Receipt":
                label = "Received from customers"
            elif v.kind == "Payment":
                label = "Paid to suppliers"
            elif v.kind == "Expense":
                label = next(self.accounts[l.account_id].name for l in v.lines if l.account_id not in money_ids)
            else:
                label = ", ".join(
                    dict.fromkeys(self.accounts[l.account_id].name for l in v.lines if l.account_id not in money_ids)
                )
            (inflows if delta > 0 else outflows)[label] += abs(delta)

        def as_rows(d: dict) -> list[dict]:
            return sorted(({"label": k, "amount": r2(x)} for k, x in d.items()), key=lambda r: -r["amount"])

        total_in, total_out = r2(sum(inflows.values())), r2(sum(outflows.values()))
        return {
            "accounts": summary,
            "opening": r2(sum(s["opening"] for s in summary)),
            "closing": r2(sum(s["closing"] for s in summary)),
            "inflows": as_rows(inflows),
            "total_inflow": total_in,
            "outflows": as_rows(outflows),
            "total_outflow": total_out,
            "net_change": r2(total_in - total_out),
        }

    def day_book(self, date_from: date | None, date_to: date | None, kind: str | None = None) -> list[dict]:
        out = []
        for v in self.vouchers(date_from, date_to):
            if kind and v.kind != kind:
                continue
            out.append(
                {
                    "date": v.date,
                    "kind": v.kind,
                    "ref": v.ref,
                    "narration": v.narration,
                    "source": v.source,
                    "source_id": v.source_id,
                    "total": r2(sum(l.debit for l in v.lines)),
                    "lines": [
                        {
                            "account_id": l.account_id,
                            "account": self.accounts[l.account_id].name,
                            "party": self._party_name(l.party_id) if l.party_id else None,
                            "debit": l.debit,
                            "credit": l.credit,
                        }
                        for l in sorted(v.lines, key=lambda l: l.credit > 0)  # debits first, like a printed voucher
                    ],
                }
            )
        return out

    def account_balances(self) -> dict[int, float]:
        """Closing balance of every account today, with Debtors/Creditors netted by party."""
        vouchers = self.vouchers(None, None)
        bal = self.balances(vouchers)
        debtors, creditors = self.debtors_creditors(vouchers)
        bal[self.chart["ar"].id] = debtors
        bal[self.chart["ap"].id] = -creditors
        return bal


def money_balances(db: Session, business_id: int) -> dict[int, float]:
    """Today's balance of each cash/bank account, from a few SQL totals rather than rebuilding the books.

    Money only moves through payments, expenses and journal lines, so these sums equal the ledger.
    """
    accounts = db.scalars(
        select(Account).where(Account.business_id == business_id, Account.subtype.in_(CASH_BANK))
    ).all()
    bal = {a.id: a.opening_balance for a in accounts}
    ids = list(bal)
    if not ids:
        return {}
    for account_id, direction, total in db.execute(
        select(Payment.account_id, Payment.direction, func.sum(Payment.amount))
        .where(Payment.business_id == business_id, Payment.account_id.in_(ids))
        .group_by(Payment.account_id, Payment.direction)
    ):
        bal[account_id] += total if direction == "in" else -total
    for account_id, total in db.execute(
        select(Expense.account_id, func.sum(Expense.amount))
        .where(Expense.business_id == business_id, Expense.account_id.in_(ids))
        .group_by(Expense.account_id)
    ):
        bal[account_id] -= total
    for account_id, net in db.execute(
        select(JournalLine.account_id, func.sum(JournalLine.debit - JournalLine.credit))
        .join(JournalEntry)
        .where(JournalEntry.business_id == business_id, JournalLine.account_id.in_(ids))
        .group_by(JournalLine.account_id)
    ):
        bal[account_id] += net
    return {k: r2(v) for k, v in bal.items()}
