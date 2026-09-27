"""Double-entry checks on a hand-worked scenario. Expected figures are derived in the comments."""

import pytest

from tests.test_api import client  # noqa: F401  (fixture: fresh business in 29-Karnataka)


def _accounts(client):
    return {a["system_key"] or a["name"]: a for a in client.get("/api/accounts").json()}


@pytest.fixture()
def books(client):
    acc = _accounts(client)
    cash, bank = acc["cash"], acc["bank"]
    client.put(f"/api/accounts/{cash['id']}", json={**cash, "opening_balance": 10000}).raise_for_status()

    item = client.post(
        "/api/items", json={"name": "Widget", "purchase_price": 100, "sale_price": 150, "tax_rate": 18, "stock_qty": 10}
    ).json()  # opening stock 1,000
    supplier = client.post(
        "/api/parties", json={"name": "S", "party_type": "supplier", "state": "29-Karnataka", "opening_balance": -500}
    ).json()
    customer = client.post("/api/parties", json={"name": "C", "state": "27-Maharashtra"}).json()
    line = {"item_id": item["id"], "name": "Widget", "tax_rate": 18}

    # Purchase: 20 × 100 = 2,000 + CGST 180 + SGST 180 = 2,360; 1,000 paid from bank.
    client.post(
        "/api/invoices",
        json={
            "type": "purchase",
            "date": "2026-01-05",
            "party_id": supplier["id"],
            "lines": [{**line, "qty": 20, "rate": 100}],
            "amount_received": 1000,
            "payment_mode": "bank",
        },
    ).raise_for_status()
    # Sale (inter-state): 5 × 150.50 = 752.50 + IGST 135.45 = 887.95 → 888 (round off 0.05); 300 cash.
    sale = client.post(
        "/api/invoices",
        json={
            "type": "sale",
            "date": "2026-01-10",
            "party_id": customer["id"],
            "lines": [{**line, "qty": 5, "rate": 150.5}],
            "amount_received": 300,
        },
    )
    assert sale.json()["total"] == 888
    client.post("/api/expenses", json={"category": "Rent", "date": "2026-01-15", "amount": 400}).raise_for_status()
    capital = client.post(
        "/api/journals",
        json={
            "date": "2026-01-20",
            "narration": "Capital introduced",
            "lines": [{"account_id": bank["id"], "debit": 5000}, {"account_id": acc["capital"]["id"], "credit": 5000}],
        },
    )
    assert capital.status_code == 201, capital.text
    discount = client.post("/api/accounts", json={"name": "Discount Allowed", "type": "expense"}).json()
    client.post(
        "/api/journals",
        json={
            "date": "2026-01-25",
            "narration": "Discount to C",
            "lines": [
                {"account_id": discount["id"], "debit": 88},
                {"account_id": acc["ar"]["id"], "party_id": customer["id"], "credit": 88},
            ],
        },
    ).raise_for_status()
    client.post(
        "/api/payments",
        json={"direction": "out", "party_id": supplier["id"], "date": "2026-01-28", "amount": 600, "mode": "bank"},
    ).raise_for_status()
    return {"acc": _accounts(client), "customer": customer, "supplier": supplier, "discount": discount}


JAN = {"date_from": "2026-01-01", "date_to": "2026-01-31"}


def test_profit_and_loss(client, books):
    pnl = client.get("/api/reports/pnl", params=JAN).json()
    assert (pnl["sales"], pnl["purchases"]) == (752.5, 2000)
    assert (pnl["opening_stock"], pnl["closing_stock"]) == (1000, 2500)  # 10 → 25 widgets at 100
    assert pnl["gross_profit"] == 252.5  # 752.50 + 2,500 − 1,000 − 2,000
    expenses = {e["name"]: e["amount"] for e in pnl["expenses"]}
    assert expenses == {"Rent": 400, "Discount Allowed": 88, "Round Off": -0.05}
    assert pnl["net_profit"] == -235.45


def test_balance_sheet_balances(client, books):
    bs = client.get("/api/reports/balance-sheet", params={"as_of": "2026-01-31"}).json()
    assert bs["balanced"] and bs["total_assets"] == bs["total_liabilities"] == 16524.55
    rows = {r["name"]: r["amount"] for g in bs["assets"] + bs["liabilities"] for r in g["rows"]}
    assert rows["Cash in hand"] == 9900  # 10,000 + 300 − 400
    assert rows["Bank account"] == 3400  # −1,000 + 5,000 − 600
    assert rows["Sundry Debtors"] == 500  # 888 − 300 − 88
    assert rows["Sundry Creditors"] == 1260  # 500 + 2,360 − 1,000 − 600
    assert rows["GST input credit"] == 224.55  # 360 input − 135.45 output
    assert rows["Closing stock"] == 2500
    assert rows["Capital"] == 5000
    assert rows["Opening balance equity"] == 10500  # cash 10,000 − supplier 500 + opening stock 1,000
    assert rows["Profit & loss account"] == -235.45


def test_trial_balance_and_party_balances_agree(client, books):
    tb = client.get("/api/reports/trial-balance", params={"as_of": "2026-01-31"}).json()
    assert tb["balanced"] and tb["total_debit"] == tb["total_credit"]
    # The journal entry against C moves C's own balance too.
    assert client.get(f"/api/parties/{books['customer']['id']}").json()["balance"] == 500
    kinds = [e["kind"] for e in client.get(f"/api/parties/{books['customer']['id']}/ledger").json()["entries"]]
    assert kinds == ["Sale", "Payment in", "Journal"]


def test_cash_and_bank_statement(client, books):
    cb = client.get("/api/reports/cash-bank", params=JAN).json()
    by_name = {a["name"]: a for a in cb["accounts"]}
    assert by_name["Cash in hand"] | {} == {
        **by_name["Cash in hand"],
        "opening": 10000,
        "inflow": 300,
        "outflow": 400,
        "closing": 9900,
    }
    assert (by_name["Bank account"]["opening"], by_name["Bank account"]["closing"]) == (0, 3400)
    assert {r["label"]: r["amount"] for r in cb["inflows"]} == {"Capital": 5000, "Received from customers": 300}
    assert {r["label"]: r["amount"] for r in cb["outflows"]} == {"Paid to suppliers": 1600, "Rent": 400}
    assert cb["net_change"] == 3300

    ledger = client.get(f"/api/reports/ledger/{books['acc']['cash']['id']}").json()
    assert ledger["entries"][0]["kind"] == "Opening" and ledger["closing"] == 9900


def test_day_book_vouchers_balance(client, books):
    vouchers = client.get("/api/reports/day-book").json()
    assert [v["kind"] for v in vouchers][:1] == ["Opening"]
    for v in vouchers:
        assert round(sum(l["debit"] for l in v["lines"]), 2) == round(sum(l["credit"] for l in v["lines"]), 2), v


def test_contra_transfer_is_not_a_cash_flow(client, books):
    acc = books["acc"]
    client.post(
        "/api/journals",
        json={
            "date": "2026-01-30",
            "narration": "Cash deposited",
            "lines": [
                {"account_id": acc["bank"]["id"], "debit": 1000},
                {"account_id": acc["cash"]["id"], "credit": 1000},
            ],
        },
    )
    cb = client.get("/api/reports/cash-bank", params=JAN).json()
    assert cb["net_change"] == 3300 and cb["closing"] == 13300


@pytest.mark.parametrize(
    "lines, error",
    [
        ([{"debit": 100}, {"credit": 90}], "must be equal"),
        ([{"debit": 100, "credit": 100}, {"credit": 0}], "either a debit or a credit"),
        ([{"debit": 100, "key": "ar"}, {"credit": 100}], "pick the party"),
        ([{"debit": 100, "party": True}, {"credit": 100}], "only be set on Sundry"),
    ],
)
def test_journal_validation(client, books, lines, error):
    acc = books["acc"]
    body = [
        {
            "account_id": acc[l.get("key", "cash" if i == 0 else "capital")]["id"],
            "debit": l.get("debit", 0),
            "credit": l.get("credit", 0),
            "party_id": books["customer"]["id"] if l.get("party") else None,
        }
        for i, l in enumerate(lines)
    ]
    r = client.post("/api/journals", json={"date": "2026-01-31", "lines": body})
    assert r.status_code == 400 and error in r.json()["detail"]


def test_account_rules(client, books):
    acc = books["acc"]
    assert client.delete(f"/api/accounts/{acc['cash']['id']}").status_code == 400  # system
    assert client.delete(f"/api/accounts/{acc['Rent']['id']}").status_code == 409  # has expenses
    spare = client.post("/api/accounts", json={"name": "Spare", "type": "asset"}).json()
    assert client.delete(f"/api/accounts/{spare['id']}").status_code == 204
    assert client.post("/api/accounts", json={"name": "Rent", "type": "expense"}).status_code == 409
    assert client.post("/api/accounts", json={"name": "X", "type": "income", "subtype": "bank"}).status_code == 400

    # Renaming an expense head carries its expenses along.
    rent = acc["Rent"]
    client.put(f"/api/accounts/{rent['id']}", json={**rent, "name": "Office Rent"}).raise_for_status()
    assert client.get("/api/expenses").json()[0]["category"] == "Office Rent"
    names = {e["name"] for e in client.get("/api/reports/pnl", params=JAN).json()["expenses"]}
    assert "Office Rent" in names and "Rent" not in names

    # System accounts keep their role even if a request tries to change it.
    r = client.put(f"/api/accounts/{acc['bank']['id']}", json={**acc["bank"], "name": "HDFC", "type": "income"})
    assert r.json()["type"] == "asset" and r.json()["subtype"] == "bank"


def test_payment_goes_to_chosen_bank(client, books):
    sbi = client.post("/api/accounts", json={"name": "SBI", "type": "asset", "subtype": "bank"}).json()
    client.post(
        "/api/payments",
        json={
            "direction": "in",
            "party_id": books["customer"]["id"],
            "date": "2026-01-31",
            "amount": 200,
            "mode": "upi",
            "account_id": sbi["id"],
        },
    ).raise_for_status()
    assert _accounts(client)["SBI"]["balance"] == 200
    bad = client.post(
        "/api/payments",
        json={
            "direction": "in",
            "party_id": books["customer"]["id"],
            "date": "2026-01-31",
            "amount": 1,
            "account_id": books["discount"]["id"],
        },
    )
    assert bad.status_code == 400
