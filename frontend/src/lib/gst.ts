import type { Line } from "./types";

// Mirrors backend/app/services/gst.py so the form can preview totals. The server's numbers are the ones saved.
const r2 = (x: number) => Math.round((x + Number.EPSILON) * 100) / 100;

export const GST_RATES = [0, 0.25, 3, 5, 12, 18, 28, 40];
export const UNITS = ["PCS", "NOS", "BOX", "KG", "GM", "LTR", "MTR", "SQFT", "DOZ", "PKT", "SET", "HRS"];

export function computeLine(l: Pick<Line, "qty" | "rate" | "discount_pct" | "tax_rate">) {
  const gross = (l.qty || 0) * (l.rate || 0);
  const discount = r2((gross * (l.discount_pct || 0)) / 100);
  const taxable = r2(gross - discount);
  const tax = r2((taxable * (l.tax_rate || 0)) / 100);
  return { discount, taxable, tax, amount: r2(taxable + tax) };
}

export function computeTotals(lines: Pick<Line, "qty" | "rate" | "discount_pct" | "tax_rate">[], interstate: boolean) {
  let subtotal = 0;
  let discount = 0;
  let tax = 0;
  for (const l of lines) {
    const c = computeLine(l);
    subtotal += c.taxable;
    discount += c.discount;
    tax += c.tax;
  }
  subtotal = r2(subtotal);
  tax = r2(tax);
  const cgst = interstate ? 0 : r2(tax / 2);
  const sgst = interstate ? 0 : r2(tax - cgst);
  const raw = r2(subtotal + tax);
  const total = Math.round(raw);
  return { subtotal, discount: r2(discount), tax, cgst, sgst, igst: interstate ? tax : 0, roundOff: r2(total - raw), total };
}
