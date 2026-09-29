import io
import json

from app.routers.gst.service import norm_number, valid_gstin
from tests.test_api import client  # noqa: F401

ME = "29AAACB1234B1Z3"


def _fix(gstin14: str) -> str:
    """Append the correct check digit to a 14-character GSTIN."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = sum((lambda p: p // 36 + p % 36)(chars.index(c) * (2 if i % 2 else 1)) for i, c in enumerate(gstin14))
    return gstin14 + chars[(36 - total % 36) % 36]


def _business(client):
    client.put("/api/business", json={"name": "B", "state": "29-Karnataka", "gstin": _fix(ME[:14])}).raise_for_status()
    return client.get("/api/business").json()["gstin"]


def test_gstin_and_numbers():
    assert valid_gstin("27AAPFU0939F1ZV") and not valid_gstin("27AAPFU0939F1ZX") and not valid_gstin("hello")
    assert norm_number("INV/0012") == norm_number("inv-12") == "INV12"
    assert norm_number("2025-26/045") == norm_number("2025-26/45") == "20252645"


def test_gstr1_sections(client):
    _business(client)
    reg_ka = client.post(
        "/api/parties", json={"name": "Reg KA", "gstin": _fix("29AAACR1111R1Z"), "state": "29-Karnataka"}
    ).json()
    reg_bad = client.post(
        "/api/parties", json={"name": "Typo", "gstin": "29AAACR1111R1ZZ", "state": "29-Karnataka"}
    ).json()
    b2c_mh = client.post("/api/parties", json={"name": "Retail MH", "state": "27-Maharashtra"}).json()
    line = lambda rate, qty=1, hsn="8414": {
        "name": "Fan",
        "hsn": hsn,
        "unit": "PCS",
        "qty": qty,
        "rate": rate,
        "tax_rate": 18,
    }  # noqa: E731
    sale = lambda party, rate, d="2026-04-05", **kw: client.post(
        "/api/invoices",
        json={  # noqa: E731
            "type": "sale",
            "date": d,
            "party_id": party and party["id"],
            "lines": [line(rate, **kw)],
        },
    ).json()

    s1 = sale(reg_ka, 1000)  # B2B intra-state
    sale(reg_bad, 500)  # B2B, invalid GSTIN warning
    sale(b2c_mh, 150000)  # B2CL: inter-state, over ₹1 lakh
    sale(b2c_mh, 2000)  # B2CS inter-state
    sale(None, 300, hsn="")  # B2CS intra-state cash sale, missing HSN
    sale(reg_ka, 999, d="2026-05-01")  # next month: excluded
    client.post(
        "/api/invoices",
        json={
            "type": "credit_note",
            "date": "2026-04-20",
            "party_id": reg_ka["id"],
            "against_invoice_id": s1["id"],
            "lines": [line(1000)],
        },
    )

    r = client.get("/api/gst/gstr1", params={"month": "2026-04"}).json()
    j = r["json"]
    assert j["fp"] == "042026"
    assert [c["ctin"] for c in j["b2b"]] == sorted([reg_ka["gstin"], "29AAACR1111R1ZZ"])
    inv = next(c for c in j["b2b"] if c["ctin"] == reg_ka["gstin"])["inv"][0]
    assert (
        inv["pos"] == "29"
        and inv["idt"] == "05-04-2026"
        and inv["itms"][0]["itm_det"] == {"rt": 18, "txval": 1000, "camt": 90, "samt": 90, "csamt": 0}
    )
    assert j["b2cl"][0]["pos"] == "27" and j["b2cl"][0]["inv"][0]["itms"][0]["itm_det"]["iamt"] == 27000
    b2cs = {(r["sply_ty"], r["pos"]): r for r in j["b2cs"]}
    assert b2cs[("INTER", "27")]["iamt"] == 360 and b2cs[("INTRA", "29")]["txval"] == 300
    assert j["cdnr"][0]["nt"][0]["ntty"] == "C" and j["cdnr"][0]["nt"][0]["val"] == 1180
    hsn_b2b = {h["hsn_sc"]: h for h in j["hsn"]["hsn_b2b"]}
    assert hsn_b2b["8414"]["qty"] == 1 and hsn_b2b["8414"]["txval"] == 500  # 1000 + 500 − 1000 returned
    assert j["doc_issue"]["doc_det"][0]["docs"][0]["totnum"] == 5
    assert any("looks invalid" in w for w in r["warnings"]) and any("no HSN" in w for w in r["warnings"])

    dl = client.get("/api/gst/gstr1/download", params={"month": "2026-04"})
    assert dl.status_code == 200 and "attachment" in dl.headers["content-disposition"]


def _2b(me, supplier, **overrides):
    docs = {
        "b2b": [
            {
                "ctin": supplier,
                "trdnm": "SUPPLIER CO",
                "inv": [
                    {
                        "inum": "S/0001",
                        "dt": "03-04-2026",
                        "val": 1180,
                        "typ": "R",
                        "pos": "29",
                        "rev": "N",
                        "itcavl": "Y",
                        "items": [{"num": 1, "rt": 18, "txval": 1000, "igst": 0, "cgst": 90, "sgst": 90, "cess": 0}],
                    },
                    {
                        "inum": "S/0002",
                        "dt": "10-04-2026",
                        "val": 590,
                        "typ": "R",
                        "pos": "29",
                        "rev": "N",
                        "itcavl": "Y",
                        "items": [{"num": 1, "rt": 18, "txval": 500, "igst": 0, "cgst": 45, "sgst": 45, "cess": 0}],
                    },
                    {
                        "inum": "S/0003",
                        "dt": "12-04-2026",
                        "val": 236,
                        "typ": "R",
                        "pos": "29",
                        "rev": "N",
                        "itcavl": "Y",
                        "items": [{"num": 1, "rt": 18, "txval": 200, "igst": 0, "cgst": 18, "sgst": 18, "cess": 0}],
                    },
                    {
                        "inum": "S/0004",
                        "dt": "15-04-2026",
                        "val": 1060,
                        "typ": "R",
                        "pos": "29",
                        "rev": "N",
                        "itcavl": "Y",
                        "items": [
                            {"num": 1, "rt": 12, "txval": 500, "igst": 0, "cgst": 30, "sgst": 30, "cess": 0},
                            {"num": 2, "rt": 18, "txval": 400, "igst": 0, "cgst": 36, "sgst": 36, "cess": 0},
                        ],
                    },
                ],
            }
        ],
        **overrides,
    }
    return {"chksum": "x", "data": {"gstin": me, "rtnprd": "042026", "version": "1.0", "docdata": docs}}


def test_gstr2b_reconciliation(client):
    me = _business(client)
    supplier = _fix("29AAACS9999S1Z")
    sup = client.post(
        "/api/parties",
        json={"name": "Supplier Co", "party_type": "supplier", "gstin": supplier, "state": "29-Karnataka"},
    ).json()
    bill = lambda number, rate, d: client.post(
        "/api/invoices",
        json={  # noqa: E731
            "type": "purchase",
            "number": number,
            "date": d,
            "party_id": sup["id"],
            "lines": [{"name": "x", "qty": 1, "rate": rate, "tax_rate": 18}],
        },
    ).json()
    bill("S-1", 1000, "2026-04-03")  # matches S/0001 despite formatting
    bill("S-2", 550, "2026-04-10")  # same number as S/0002, wrong amount
    bill("SUP3", 200, "2026-04-13")  # different number, same amounts: probable for S/0003
    bill("S-9", 700, "2026-04-20")  # not in 2B at all: credit at risk

    up = client.post(
        "/api/gst/2b/import",
        files={"file": ("2b.json", io.BytesIO(json.dumps(_2b(me, supplier)).encode()), "application/json")},
    )
    assert up.status_code == 201, up.text
    rec = client.get(f"/api/gst/2b/{up.json()['id']}").json()
    status = {r["number"]: r for r in rec["rows"]}
    assert status["S/0001"]["status"] == "matched"
    assert status["S/0002"]["status"] == "mismatch" and status["S/0002"]["differences"]["taxable"] == [550, 500]
    assert status["S/0003"]["status"] == "probable" and status["S/0003"]["book_number"] == "SUP3"
    assert status["S/0004"]["status"] == "missing_in_books"
    assert [m["number"] for m in rec["missing_in_2b"]] == ["S-9"] and rec["itc_at_risk"] == 126
    assert rec["itc_2b"] == 180 + 90 + 36 + 132

    # One click fixes: renumber the probable match, create the missing bill (one line per rate).
    iid = up.json()["id"]
    client.post(
        f"/api/gst/2b/{iid}/accept", json={"key": status["S/0003"]["key"], "invoice_id": status["S/0003"]["invoice_id"]}
    ).raise_for_status()
    made = client.post(f"/api/gst/2b/{iid}/create-bill", json={"key": status["S/0004"]["key"]})
    assert made.status_code == 201, made.text
    assert client.get(f"/api/invoices/{made.json()['invoice_id']}").json()["tax_total"] == 132
    after = {r["number"]: r["status"] for r in client.get(f"/api/gst/2b/{iid}").json()["rows"]}
    assert after == {"S/0001": "matched", "S/0002": "mismatch", "S/0003": "matched", "S/0004": "matched"}


def test_2b_rejects_wrong_files(client):
    _business(client)
    bad = client.post("/api/gst/2b/import", files={"file": ("x.json", b"not json", "application/json")})
    assert bad.status_code == 400
    other = _2b("27AAPFU0939F1ZV", _fix("29AAACS9999S1Z"))
    r = client.post("/api/gst/2b/import", files={"file": ("x.json", json.dumps(other).encode(), "application/json")})
    assert r.status_code == 400 and "not yours" in r.json()["detail"]
