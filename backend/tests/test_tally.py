"""The Tally export must import cleanly: well-formed XML, balanced vouchers, consistent names and openings."""

import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from app.main import app
from tests.test_accounting import books  # noqa: F401  (hand-worked scenario in January 2026)
from tests.test_api import client  # noqa: F401
from tests.test_roles_lock import _member


def _xml(client, part, **params):
    r = client.get("/api/tally/export", params={"part": part, **params})
    assert r.status_code == 200, r.text
    assert "attachment" in r.headers["content-disposition"]
    return ET.fromstring(r.content)  # raises if the XML isn't well-formed


def _ledgers(root):
    return {l.get("NAME"): l for l in root.iter("LEDGER")}


def _vouchers(root):
    return list(root.iter("VOUCHER"))


def _amount(el):
    return float(el.findtext("AMOUNT") if el.tag != "LEDGER" else el.findtext("OPENINGBALANCE") or 0)


def test_masters_are_consistent(client, books):
    root = _xml(client, "masters")
    assert root.findtext(".//REPORTNAME") == "All Masters"
    leds = _ledgers(root)
    names = [n.lower() for n in leds]
    assert len(names) == len(set(names))  # Tally ledger names are unique, ignoring case
    assert leds["S"].findtext("PARENT") == "Sundry Creditors" and leds["C"].findtext("PARENT") == "Sundry Debtors"
    assert (
        leds["C"].findtext("LEDSTATENAME") == "Maharashtra" and leds["C"].findtext("GSTREGISTRATIONTYPE") == "Consumer"
    )
    assert (
        leds["Input CGST"].findtext("GSTDUTYHEAD") == "Central Tax"
        and leds["Input CGST"].findtext("PARENT") == "Duties & Taxes"
    )
    assert leds["Cash in hand"].findtext("PARENT") == "Cash-in-Hand"
    # Openings as at the very start: cash 10,000 Dr (negative in Tally), supplier 500 Cr, and they balance.
    assert leds["Cash in hand"].findtext("OPENINGBALANCE") == "-10000.00"
    assert leds["S"].findtext("OPENINGBALANCE") == "500.00"
    assert leds["S"].find("BILLALLOCATIONS.LIST/OPENINGBALANCE").text == "500.00"
    assert round(sum(float(l.findtext("OPENINGBALANCE") or 0) for l in leds.values()), 2) == 0


def test_every_voucher_balances_and_links_bills(client, books):
    root = _xml(client, "vouchers", date_from="2026-01-01", date_to="2026-01-31")
    vouchers = _vouchers(root)
    types = sorted(v.findtext("VOUCHERTYPENAME") for v in vouchers)
    assert types == ["Journal", "Journal", "Payment", "Payment", "Payment", "Purchase", "Receipt", "Sales"]
    for v in vouchers:
        entries = v.findall("LEDGERENTRIES.LIST")
        assert round(sum(float(e.findtext("AMOUNT")) for e in entries), 2) == 0, v.findtext("VOUCHERNUMBER")
        for e in entries:  # debit ⇔ negative amount ⇔ ISDEEMEDPOSITIVE Yes
            assert (float(e.findtext("AMOUNT")) < 0) == (e.findtext("ISDEEMEDPOSITIVE") == "Yes")
        assert v.findtext("PERSISTEDVIEW") == "Accounting Voucher View" and v.findtext("ISINVOICE") == "No"
    sale = next(v for v in vouchers if v.findtext("VOUCHERTYPENAME") == "Sales")
    party = next(e for e in sale.findall("LEDGERENTRIES.LIST") if e.findtext("ISPARTYLEDGER") == "Yes")
    bill = party.find("BILLALLOCATIONS.LIST")
    assert (party.findtext("LEDGERNAME"), party.findtext("AMOUNT")) == ("C", "-888.00")
    assert (bill.findtext("BILLTYPE"), bill.findtext("NAME"), bill.findtext("AMOUNT")) == (
        "New Ref",
        sale.findtext("VOUCHERNUMBER"),
        "-888.00",
    )
    receipt = next(v for v in vouchers if v.findtext("VOUCHERTYPENAME") == "Receipt")
    rbill = receipt.find(".//BILLALLOCATIONS.LIST")
    assert (rbill.findtext("BILLTYPE"), rbill.findtext("NAME")) == ("Agst Ref", sale.findtext("VOUCHERNUMBER"))
    discount = next(v for v in vouchers if "Discount" in (v.findtext("NARRATION") or ""))
    assert discount.find(".//BILLALLOCATIONS.LIST/BILLTYPE").text == "On Account"
    # Stable ids: exporting again gives the same REMOTEIDs, so Tally updates instead of duplicating.
    again = [
        v.get("REMOTEID") for v in _vouchers(_xml(client, "vouchers", date_from="2026-01-01", date_to="2026-01-31"))
    ]
    assert again == [v.get("REMOTEID") for v in vouchers] and len(set(again)) == len(again)


def test_mid_year_openings_carry_profit_forward(client, books):
    leds = _ledgers(_xml(client, "masters", date_from="2026-01-15"))
    # Before 15 Jan: cash 10,000 + 300 received on the 10th.
    assert leds["Cash in hand"].findtext("OPENINGBALANCE") == "-10300.00"
    # Income and expenses before the 15th land in retained earnings, never on P&L ledgers.
    assert "Retained Earnings (Bahi)" in leds and leds["Sales"].findtext("OPENINGBALANCE") is None
    assert round(sum(float(l.findtext("OPENINGBALANCE") or 0) for l in leds.values()), 2) == 0


def test_transfers_are_contra_and_names_follow_the_mapping(client, books):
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
    client.post("/api/accounts", json={"name": "Sales Accounts", "type": "income"})  # clashes with a Tally group
    r = client.put(
        "/api/tally/ledgers",
        json=[
            {
                "kind": "account",
                "ref_id": acc["bank"]["id"],
                "tally_name": "HDFC Bank A/c",
                "tally_group": "Bank Accounts",
            }
        ],
    )
    assert r.status_code == 200
    assert (
        client.put(
            "/api/tally/ledgers", json=[{"kind": "account", "ref_id": acc["bank"]["id"], "tally_group": "Nonsense"}]
        ).status_code
        == 400
    )
    leds = _ledgers(_xml(client, "masters"))
    assert "HDFC Bank A/c" in leds and "Bank account" not in leds and "Sales Accounts A/c" in leds
    vouchers = _vouchers(_xml(client, "vouchers"))
    contra = next(v for v in vouchers if v.findtext("NARRATION") == "Cash deposited")
    assert contra.findtext("VOUCHERTYPENAME") == "Contra"
    assert {e.findtext("LEDGERNAME") for e in contra.findall("LEDGERENTRIES.LIST")} == {"HDFC Bank A/c", "Cash in hand"}


def test_sync_keys(client, books):
    key = client.post("/api/tally/keys", json={"label": "Office PC"}).json()["key"]
    anon = TestClient(app)
    r = anon.get("/api/tally/sync/export", params={"part": "vouchers"}, headers={"X-Tally-Key": key})
    assert r.status_code == 200 and b"<VOUCHER" in r.content
    assert (
        anon.get("/api/tally/sync/export", params={"part": "vouchers"}, headers={"X-Tally-Key": key + "x"}).status_code
        == 401
    )
    assert anon.get("/api/tally/sync/export", params={"part": "vouchers"}).status_code == 401
    listed = client.get("/api/tally/keys").json()
    assert (
        listed[0]["label"] == "Office PC" and listed[0]["last_used_at"] and key not in str(listed)
    )  # never shown again
    client.delete(f"/api/tally/keys/{listed[0]['id']}")
    assert (
        anon.get("/api/tally/sync/export", params={"part": "vouchers"}, headers={"X-Tally-Key": key}).status_code == 401
    )
    script = anon.get("/api/tally/connector.ps1").text
    assert "$Key" in script and "http://testserver" in script and "localhost:9000" in script


def test_tally_permissions(client, books):
    staff = _member(client, "staff")
    assert staff.get("/api/tally/export", params={"part": "masters"}).status_code == 403
    assert staff.post("/api/tally/keys", json={"label": "x"}).status_code == 403
    ca = _member(client, "ca")
    assert ca.get("/api/tally/export", params={"part": "masters"}).status_code == 200
