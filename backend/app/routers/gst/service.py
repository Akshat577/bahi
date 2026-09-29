"""GST returns: build GSTR-1 from sales, and reconcile a GSTR-2B download against purchase bills.

The GSTR-1 JSON follows the section layout of the GSTN offline tool (b2b, b2cl, b2cs, cdnr, hsn, doc_issue).
Validate it in the offline tool before uploading; filing rules change, and a CA should review returns.
"""

import re
from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Business, Invoice, Party
from app.shared.gst import r2, split_tax

# Inter-state invoices to unregistered buyers above this go in B2CL, not B2CS (₹1 lakh since Aug 2024).
B2CL_LIMIT = 100_000

UQC = {
    "PCS": "PCS",
    "NOS": "NOS",
    "BOX": "BOX",
    "KG": "KGS",
    "GM": "GMS",
    "LTR": "LTR",
    "MTR": "MTR",
    "SQFT": "SQF",
    "DOZ": "DOZ",
    "PKT": "PAC",
    "SET": "SET",
    "HRS": "OTH",
}

_GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def valid_gstin(gstin: str | None) -> bool:
    """Format and check digit (the mod-36 algorithm GSTN uses)."""
    if not gstin or not _GSTIN.match(gstin):
        return False
    total = 0
    for i, ch in enumerate(gstin[:14]):
        product = _CHARS.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _CHARS[(36 - total % 36) % 36] == gstin[14]


def state_code(place: str | None) -> str:
    return (place or "")[:2]


def _gst_date(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def _rate_items(inv: Invoice) -> list[dict]:
    by_rate: dict[float, dict] = defaultdict(lambda: {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0})
    for line in inv.lines:
        c, s, i = split_tax(line.tax_amount, inv.is_interstate)
        b = by_rate[line.tax_rate]
        b["txval"] += line.taxable
        b["iamt"] += i
        b["camt"] += c
        b["samt"] += s
    items = []
    for n, (rate, b) in enumerate(sorted(by_rate.items()), start=1):
        det = {"rt": rate, "txval": r2(b["txval"])}
        if inv.is_interstate:
            det["iamt"] = r2(b["iamt"])
        else:
            det["camt"], det["samt"] = r2(b["camt"]), r2(b["samt"])
        det["csamt"] = 0
        items.append({"num": n, "itm_det": det})
    return items


def gstr1(db: Session, business: Business, year: int, month: int) -> dict:
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    docs = db.scalars(
        select(Invoice)
        .options(selectinload(Invoice.lines), selectinload(Invoice.party))
        .where(
            Invoice.business_id == business.id,
            Invoice.type.in_(["sale", "credit_note"]),
            Invoice.date >= start,
            Invoice.date < end,
        )
        .order_by(Invoice.date, Invoice.id)
    ).all()
    home = state_code(business.state)
    warnings: list[str] = []

    b2b: dict[str, list] = defaultdict(list)
    cdnr: dict[str, list] = defaultdict(list)
    b2cl: dict[str, list] = defaultdict(list)
    b2cs: dict[tuple, dict] = defaultdict(lambda: {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0})
    hsn = {
        "b2b": defaultdict(lambda: {"qty": 0.0, "txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0}),
        "b2c": defaultdict(lambda: {"qty": 0.0, "txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0}),
    }

    for inv in docs:
        gstin = (inv.party.gstin or "").strip().upper() if inv.party else ""
        registered = bool(gstin)
        if registered and not valid_gstin(gstin):
            warnings.append(f"{inv.number}: {inv.party.name}'s GSTIN {gstin} looks invalid")
        pos = state_code(inv.place_of_supply) or home
        sign = -1 if inv.type == "credit_note" else 1
        items = _rate_items(inv)

        if inv.type == "sale" and registered:
            b2b[gstin].append(
                {
                    "inum": inv.number,
                    "idt": _gst_date(inv.date),
                    "val": inv.total,
                    "pos": pos,
                    "rchrg": "N",
                    "inv_typ": "R",
                    "itms": items,
                }
            )
        elif inv.type == "credit_note" and registered:
            cdnr[gstin].append(
                {
                    "ntty": "C",
                    "nt_num": inv.number,
                    "nt_dt": _gst_date(inv.date),
                    "val": inv.total,
                    "pos": pos,
                    "rchrg": "N",
                    "inv_typ": "R",
                    "itms": items,
                }
            )
        elif inv.type == "sale" and inv.is_interstate and inv.total > B2CL_LIMIT:
            b2cl[pos].append({"inum": inv.number, "idt": _gst_date(inv.date), "val": inv.total, "itms": items})
        else:
            # Small B2C sales, and credit notes to unregistered buyers, net into B2CS by state and rate.
            for it in items:
                d = it["itm_det"]
                b = b2cs[("INTER" if inv.is_interstate else "INTRA", pos, d["rt"])]
                for k in ("txval", "iamt", "camt", "samt"):
                    b[k] += sign * d.get(k, 0)

        bucket = hsn["b2b" if registered else "b2c"]
        for line in inv.lines:
            if not line.hsn:
                warnings.append(f'{inv.number}: "{line.name}" has no HSN/SAC code')
            code = (line.hsn or "").strip()
            is_service = code.startswith("99")
            uqc = "NA" if is_service else UQC.get((line.unit or "").upper(), "OTH")
            c, s, i = split_tax(line.tax_amount, inv.is_interstate)
            h = bucket[(code, uqc, line.tax_rate)]
            h["qty"] += 0 if is_service else sign * line.qty
            h["txval"] += sign * line.taxable
            h["iamt"] += sign * i
            h["camt"] += sign * c
            h["samt"] += sign * s

    def hsn_rows(bucket) -> list[dict]:
        return [
            {
                "num": n,
                "hsn_sc": code,
                "uqc": uqc,
                "qty": r2(v["qty"]),
                "rt": rt,
                "txval": r2(v["txval"]),
                "iamt": r2(v["iamt"]),
                "camt": r2(v["camt"]),
                "samt": r2(v["samt"]),
                "csamt": 0,
            }
            for n, ((code, uqc, rt), v) in enumerate(sorted(bucket.items()), start=1)
        ]

    def series(kind: str) -> list[dict]:
        nums = [i.number for i in docs if i.type == kind]
        return (
            [{"num": 1, "from": nums[0], "to": nums[-1], "totnum": len(nums), "cancel": 0, "net_issue": len(nums)}]
            if nums
            else []
        )

    doc_det = [
        d
        for d in (
            {"doc_num": 1, "doc_typ": "Invoices for outward supply", "docs": series("sale")},
            {"doc_num": 5, "doc_typ": "Credit Note", "docs": series("credit_note")},
        )
        if d["docs"]
    ]

    payload = {
        "gstin": business.gstin,
        "fp": f"{month:02d}{year}",
        "b2b": [{"ctin": k, "inv": v} for k, v in sorted(b2b.items())],
        "b2cl": [{"pos": k, "inv": v} for k, v in sorted(b2cl.items())],
        "b2cs": [
            {
                "sply_ty": t,
                "pos": p,
                "typ": "OE",
                "rt": rt,
                "txval": r2(v["txval"]),
                **({"iamt": r2(v["iamt"])} if t == "INTER" else {"camt": r2(v["camt"]), "samt": r2(v["samt"])}),
                "csamt": 0,
            }
            for (t, p, rt), v in sorted(b2cs.items())
            if abs(v["txval"]) >= 0.005
        ],
        "cdnr": [{"ctin": k, "nt": v} for k, v in sorted(cdnr.items())],
        "hsn": {"hsn_b2b": hsn_rows(hsn["b2b"]), "hsn_b2c": hsn_rows(hsn["b2c"])},
        "doc_issue": {"doc_det": doc_det},
    }

    def total(section_docs, key="itms") -> dict:
        t = {"count": 0, "value": 0.0, "taxable": 0.0, "tax": 0.0}
        for d in section_docs:
            t["count"] += 1
            t["value"] += d["val"]
            for it in d[key]:
                det = it["itm_det"]
                t["taxable"] += det["txval"]
                t["tax"] += det.get("iamt", 0) + det.get("camt", 0) + det.get("samt", 0)
        return {k: r2(v) if isinstance(v, float) else v for k, v in t.items()}

    b2cs_rows = payload["b2cs"]
    summary = {
        "b2b": total([i for c in payload["b2b"] for i in c["inv"]]),
        "b2cl": total([i for c in payload["b2cl"] for i in c["inv"]]),
        "b2cs": {
            "count": len(b2cs_rows),
            "value": None,
            "taxable": r2(sum(r["txval"] for r in b2cs_rows)),
            "tax": r2(sum(r.get("iamt", 0) + r.get("camt", 0) + r.get("samt", 0) for r in b2cs_rows)),
        },
        "cdnr": total([n for c in payload["cdnr"] for n in c["nt"]]),
    }
    return {
        "period": payload["fp"],
        "summary": summary,
        "warnings": sorted(set(warnings)),
        "ready": bool(business.gstin),
        "json": payload,
    }


# --- GSTR-2B ---


def norm_number(number: str | None) -> str:
    """'INV/0012' and 'inv-12' are the same bill: keep letters and digits, drop leading zeros."""
    # Strip leading zeros per part first, so "2025-26/045" and "2025-26/45" still agree once joined.
    s = re.sub(r"(?<!\d)0+(?=\d)", "", (number or "").upper())
    return re.sub(r"[^A-Z0-9]", "", s)


def _iso(d: str | None) -> str | None:
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(d or "", fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _amounts(items: list[dict]) -> dict:
    t = {"taxable": 0.0, "igst": 0.0, "cgst": 0.0, "sgst": 0.0, "cess": 0.0}
    for it in items or []:
        det = it.get("itm_det", it)  # GSTR-2A nests amounts in itm_det; 2B doesn't
        t["taxable"] += det.get("txval", 0) or 0
        t["igst"] += det.get("igst", det.get("iamt", 0)) or 0
        t["cgst"] += det.get("cgst", det.get("camt", 0)) or 0
        t["sgst"] += det.get("sgst", det.get("samt", 0)) or 0
        t["cess"] += det.get("cess", det.get("csamt", 0)) or 0
    rates: dict[str, float] = defaultdict(float)
    for it in items or []:
        det = it.get("itm_det", it)
        rates[str(det.get("rt", 0))] += det.get("txval", 0) or 0
    return {**{k: r2(v) for k, v in t.items()}, "rates": {k: r2(v) for k, v in rates.items()}}


def parse_2b(data: dict) -> tuple[str, str, list[dict]]:
    """Normalise a GSTR-2B or 2A JSON download. Returns (kind, period MMYYYY, docs)."""
    root = data.get("data", data)
    docdata = root.get("docdata", root)
    kind = "2B" if "docdata" in root or "itcsumm" in root else "2A"
    period = str(root.get("rtnprd") or root.get("fp") or "")
    docs = []
    for supplier in docdata.get("b2b", []) or []:
        ctin, name = supplier.get("ctin"), supplier.get("trdnm")
        for inv in supplier.get("inv", []) or []:
            docs.append(
                {
                    "kind": "invoice",
                    "ctin": ctin,
                    "trade_name": name,
                    "number": inv.get("inum"),
                    "date": _iso(inv.get("dt") or inv.get("idt")),
                    "value": inv.get("val"),
                    "itc_available": inv.get("itcavl", "Y") != "N",
                    "reason": inv.get("rsn") or None,
                    **_amounts(inv.get("items") or inv.get("itms")),
                }
            )
    for supplier in docdata.get("cdnr") or docdata.get("cdn") or []:
        ctin, name = supplier.get("ctin"), supplier.get("trdnm")
        for nt in supplier.get("nt", []) or []:
            typ = nt.get("typ") or nt.get("ntty")
            docs.append(
                {
                    "kind": "credit_note" if typ == "C" else "debit_note",
                    "ctin": ctin,
                    "trade_name": name,
                    "number": nt.get("ntnum") or nt.get("nt_num"),
                    "date": _iso(nt.get("dt") or nt.get("nt_dt")),
                    "value": nt.get("val"),
                    "itc_available": nt.get("itcavl", "Y") != "N",
                    "reason": nt.get("rsn") or None,
                    **_amounts(nt.get("items") or nt.get("itms")),
                }
            )
    for d in docs:
        d["key"] = f"{d['kind']}:{d['ctin']}:{norm_number(d['number'])}"
        d["tax"] = r2(d["igst"] + d["cgst"] + d["sgst"])
    return kind, period, docs


def reconcile_2b(db: Session, business: Business, period: str, docs: list[dict]) -> dict:
    """Compare supplier documents in 2B with purchase bills (and debit notes) in the books."""
    books = db.scalars(
        select(Invoice)
        .options(selectinload(Invoice.party))
        .join(Party, Invoice.party_id == Party.id)
        .where(
            Invoice.business_id == business.id,
            Invoice.type.in_(["purchase", "debit_note"]),
            Party.gstin.is_not(None),
            Party.gstin != "",
        )
    ).all()
    by_key: dict[tuple, list[Invoice]] = defaultdict(list)
    for inv in books:
        by_key[(inv.party.gstin.upper(), inv.type)].append(inv)
    book_kind = {"invoice": "purchase", "credit_note": "debit_note", "debit_note": "purchase"}

    used: set[int] = set()
    rows = []
    for d in docs:
        pool = [i for i in by_key.get(((d["ctin"] or "").upper(), book_kind[d["kind"]]), []) if i.id not in used]
        same_no = [i for i in pool if norm_number(i.number) == norm_number(d["number"])]
        row = {**d, "status": "missing_in_books", "invoice_id": None, "book_number": None, "differences": {}}
        match = same_no[0] if same_no else None
        if match is None and d["kind"] != "invoice":
            # Our debit note and the supplier's credit note carry different numbers: match on amount.
            match = next((i for i in pool if abs(i.subtotal - d["taxable"]) <= 1), None)
        if match is not None:
            diffs = {
                k: [getattr(match, a), d[k]]
                for k, a in (("taxable", "subtotal"), ("tax", "tax_total"))
                if abs(getattr(match, a) - d[k]) > 1
            }
            row.update(status="mismatch" if diffs else "matched", differences=diffs)
        else:
            near = [
                i
                for i in pool
                if abs(i.subtotal - d["taxable"]) <= 1
                and abs(i.tax_total - d["tax"]) <= 1
                and d["date"]
                and abs((i.date - date.fromisoformat(d["date"])).days) <= 10
            ]
            if len(near) == 1:
                match = near[0]
                row["status"] = "probable"
        if match is not None:
            used.add(match.id)
            row.update(invoice_id=match.id, book_number=match.number, book_date=match.date.isoformat())
        rows.append(row)

    # Bills in the books for the 2B month that the supplier hasn't reported: credit at risk.
    month, year = int(period[:2] or 0), int(period[2:] or 0)
    missing_in_2b = []
    if month and year:
        start, end = date(year, month, 1), date(year + (month == 12), month % 12 + 1, 1)
        for inv in books:
            if inv.id not in used and inv.type == "purchase" and start <= inv.date < end:
                missing_in_2b.append(
                    {
                        "invoice_id": inv.id,
                        "number": inv.number,
                        "date": inv.date.isoformat(),
                        "ctin": inv.party.gstin,
                        "trade_name": inv.party.name,
                        "taxable": inv.subtotal,
                        "tax": inv.tax_total,
                        "value": inv.total,
                    }
                )

    def itc(rs) -> float:
        return r2(sum((-1 if r["kind"] == "credit_note" else 1) * r["tax"] for r in rs if r.get("itc_available", True)))

    counts = defaultdict(int)
    for r in rows:
        counts[r["status"]] += 1
    return {
        "period": period,
        "rows": rows,
        "missing_in_2b": missing_in_2b,
        "counts": {**counts, "missing_in_2b": len(missing_in_2b)},
        "itc_2b": itc(rows),
        "itc_matched": itc([r for r in rows if r["status"] == "matched"]),
        "itc_not_in_books": itc([r for r in rows if r["status"] == "missing_in_books"]),
        "itc_at_risk": r2(sum(r["tax"] for r in missing_in_2b)),
    }
