const inrFormatter = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const numFormatter = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 3 });

export const inr = (n: number | null | undefined) => inrFormatter.format(n ?? 0);
export const num = (n: number | null | undefined) => numFormatter.format(n ?? 0);

export function fmtDate(iso: string | null | undefined) {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export function isoDate(d = new Date()) {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function addDays(iso: string, days: number) {
  const [y, m, d] = iso.split("-").map(Number);
  return isoDate(new Date(y, m - 1, d + days));
}

export function monthStart(d = new Date()) {
  return isoDate(new Date(d.getFullYear(), d.getMonth(), 1));
}

const ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
  "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"];
const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];

function belowHundred(n: number) {
  return n < 20 ? ONES[n] : `${TENS[Math.floor(n / 10)]}${n % 10 ? " " + ONES[n % 10] : ""}`;
}

function belowThousand(n: number) {
  const h = Math.floor(n / 100);
  const rest = n % 100;
  return [h ? `${ONES[h]} Hundred` : "", rest ? belowHundred(rest) : ""].filter(Boolean).join(" ");
}

/** Indian numbering: 1,23,45,678 → "One Crore Twenty Three Lakh ..." */
export function amountInWords(amount: number) {
  const rupees = Math.floor(Math.abs(amount));
  const paise = Math.round((Math.abs(amount) - rupees) * 100);
  const parts: string[] = [];
  let n = rupees;
  const crore = Math.floor(n / 1e7);
  n %= 1e7;
  const lakh = Math.floor(n / 1e5);
  n %= 1e5;
  const thousand = Math.floor(n / 1000);
  n %= 1000;
  if (crore) parts.push(`${crore >= 100 ? belowThousand(crore) : belowHundred(crore)} Crore`);
  if (lakh) parts.push(`${belowHundred(lakh)} Lakh`);
  if (thousand) parts.push(`${belowHundred(thousand)} Thousand`);
  if (n) parts.push(belowThousand(n));
  const words = parts.join(" ") || "Zero";
  return `${words} Rupees${paise ? ` and ${belowHundred(paise)} Paise` : ""} Only`;
}

/**
 * Text starting with = + - @ (or a tab/CR) is run as a formula by Excel and Sheets. Bank narrations come from
 * outsiders (anyone can put text in a UPI remark), so such cells get a leading apostrophe. Numbers are untouched.
 */
function csvCell(c: string | number | null | undefined) {
  let text = String(c ?? "");
  if (typeof c === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

export function toCsv(rows: (string | number | null | undefined)[][]) {
  return rows.map((r) => r.map(csvCell).join(",")).join("\n");
}

export function downloadCsv(filename: string, rows: (string | number | null | undefined)[][]) {
  const blob = new Blob([toCsv(rows)], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** A debit-positive balance as "₹1,200.00 Dr" / "₹1,200.00 Cr". */
export function drcr(n: number) {
  if (Math.abs(n) < 0.005) return inr(0);
  return `${inr(Math.abs(n))} ${n > 0 ? "Dr" : "Cr"}`;
}

/** Indian financial year (April–March) containing `d`, as ISO dates. */
export function financialYear(d = new Date(), offset = 0) {
  const start = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
  const y = start + offset;
  return { from: `${y}-04-01`, to: `${y + 1}-03-31` };
}
