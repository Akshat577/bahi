"""Invoice arithmetic. The frontend mirrors this for live previews, but these numbers are the ones saved."""

from decimal import ROUND_HALF_UP, Decimal


def r2(x: float) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP))


def split_tax(tax: float, interstate: bool) -> tuple[float, float, float]:
    """Return (cgst, sgst, igst). Intra-state tax is halved between the centre and the state."""
    if interstate:
        return 0.0, 0.0, tax
    cgst = r2(tax / 2)
    return cgst, r2(tax - cgst), 0.0


def compute_invoice(lines: list[dict], interstate: bool) -> dict:
    out, subtotal, discount, tax = [], 0.0, 0.0, 0.0
    for line in lines:
        gross = line["qty"] * line["rate"]
        disc = r2(gross * line.get("discount_pct", 0) / 100)
        taxable = r2(gross - disc)
        line_tax = r2(taxable * line.get("tax_rate", 0) / 100)
        out.append({**line, "taxable": taxable, "tax_amount": line_tax, "amount": r2(taxable + line_tax)})
        subtotal += taxable
        discount += disc
        tax += line_tax

    subtotal, discount, tax = r2(subtotal), r2(discount), r2(tax)
    cgst, sgst, igst = split_tax(tax, interstate)
    raw = r2(subtotal + tax)
    total = float(Decimal(str(raw)).quantize(Decimal("1"), ROUND_HALF_UP))
    return {
        "lines": out,
        "subtotal": subtotal,
        "discount_total": discount,
        "tax_total": tax,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "round_off": r2(total - raw),
        "total": total,
    }
