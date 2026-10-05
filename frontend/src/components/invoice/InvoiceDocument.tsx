import qrcode from "qrcode-generator";
import type { CSSProperties, ReactNode } from "react";
import { amountInWords, fmtDate, inr, num } from "../../lib/format";
import type { Business, Invoice, InvoiceFormat, Party } from "../../lib/types";
import { cx } from "../ui";

/** The printed invoice. One component, four layouts, driven by the business's invoice format. */

export const DEFAULT_FORMAT: InvoiceFormat = {
  template: "classic", paper: "a4", accent: "#1d4ed8", title: "Tax Invoice", estimate_title: "Estimate / Quotation",
  logo: null, signature: null, upi_id: null, footer: null, copies: 1,
  show_hsn: true, show_tax_summary: true, show_amount_in_words: true, show_bank_details: true, show_terms: true,
  show_signature: true, show_payment_status: true, show_upi_qr: true,
};

// GST rules ask for these labels when goods move with more than one copy of the invoice.
export const COPY_LABELS = ["Original for recipient", "Duplicate for transporter", "Triplicate for supplier"];

const OTHER_TITLES = { purchase: "Purchase Bill", credit_note: "Credit Note", debit_note: "Debit Note" } as const;

/** Paper size for the browser's print dialog. */
export function pageCss(paper: InvoiceFormat["paper"]) {
  const page = { a4: "size: A4; margin: 12mm;", a5: "size: A5; margin: 8mm;", thermal80: "size: 80mm auto; margin: 3mm;" }[paper];
  return `@media print { @page { ${page} } }`;
}

export const PAPER_WIDTH = { a4: "max-w-4xl", a5: "max-w-[148mm]", thermal80: "max-w-[80mm]" } as const;

interface Props {
  inv: Invoice;
  party: Party | null;
  business: Business;
  format: InvoiceFormat;
  copyLabel?: string;
}

/** Everything the layouts share, worked out once. */
function useFacts({ inv, party, business, format }: Props) {
  const title = inv.type === "sale" ? format.title : inv.type === "estimate" ? format.estimate_title : OTHER_TITLES[inv.type];
  const isPurchase = inv.type === "purchase";
  const outgoing = !isPurchase; // documents we issue: our details, bank, terms, signature
  const byRate = new Map<number, { taxable: number; tax: number }>();
  for (const l of inv.lines) {
    const b = byRate.get(l.tax_rate) ?? { taxable: 0, tax: 0 };
    b.taxable += l.taxable ?? 0;
    b.tax += l.tax_amount ?? 0;
    byRate.set(l.tax_rate, b);
  }
  const rates = [...byRate.entries()].filter(([r]) => r > 0);
  const settles = inv.type === "sale" || inv.type === "purchase";
  // Some UPI apps only read a literal @ in the payee address, so it isn't percent-encoded.
  const upi =
    format.show_upi_qr && format.upi_id && inv.type === "sale" && inv.balance_due > 0.005
      ? `upi://pay?pa=${encodeURIComponent(format.upi_id).replace(/%40/g, "@")}&pn=${encodeURIComponent(business.name)}&am=${inv.balance_due.toFixed(2)}&cu=INR&tn=${encodeURIComponent(inv.number)}`
      : null;
  return {
    title, isPurchase, outgoing, rates, settles, upi,
    hasDiscount: inv.lines.some((l) => l.discount_pct > 0),
    // On a purchase bill the supplier is the issuer; on everything else, we are.
    issuer: isPurchase
      ? { name: inv.party_name, address: party?.address, phone: party?.phone, email: party?.email, gstin: party?.gstin, state: party?.state }
      : { name: business.name, address: business.address, phone: business.phone, email: business.email, gstin: business.gstin, state: business.state },
    recipient: isPurchase
      ? { name: business.name, address: business.address, phone: business.phone, gstin: business.gstin, state: business.state }
      : { name: inv.party_name, address: party?.address, phone: party?.phone, gstin: party?.gstin, state: party?.state },
    bank: outgoing && format.show_bank_details ? business.bank_details : null,
    terms: outgoing && format.show_terms ? business.terms : null,
    signature: outgoing && format.show_signature,
  };
}

export default function InvoiceDocument(props: Props) {
  const { format } = props;
  const style = { "--accent": format.accent } as CSSProperties;
  const Layout = { classic: Standard, modern: Standard, compact: Compact, thermal: Thermal }[format.template];
  return (
    <div className="print-area invoice-doc mx-auto w-full bg-white" style={style}>
      <Layout {...props} />
    </div>
  );
}

// --- pieces ---

function UpiQr({ uri, size = 96 }: { uri: string; size?: number }) {
  const qr = qrcode(0, "M");
  qr.addData(uri);
  qr.make();
  const n = qr.getModuleCount();
  const cells: ReactNode[] = [];
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) cells.push(<rect key={`${r}-${c}`} x={c} y={r} width={1} height={1} />);
  return (
    <svg viewBox={`-2 -2 ${n + 4} ${n + 4}`} width={size} height={size} shapeRendering="crispEdges" role="img" aria-label="UPI payment QR code">
      <rect x={-2} y={-2} width={n + 4} height={n + 4} fill="white" />
      <g fill="black">{cells}</g>
    </svg>
  );
}

function Label({ children }: { children: ReactNode }) {
  return <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{children}</p>;
}

function PartyBlock({ who }: { who: ReturnType<typeof useFacts>["recipient"] }) {
  return (
    <>
      <p className="font-semibold text-slate-900">{who.name}</p>
      {who.address && <p className="whitespace-pre-line text-slate-600">{who.address}</p>}
      {who.phone && <p className="text-slate-600">Phone: {who.phone}</p>}
      {who.gstin && <p className="text-slate-600">GSTIN: <span className="font-mono">{who.gstin}</span></p>}
      {who.state && <p className="text-slate-600">State: {who.state}</p>}
    </>
  );
}

function Totals({ inv, format, facts, className }: { inv: Invoice; format: InvoiceFormat; facts: ReturnType<typeof useFacts>; className?: string }) {
  const row = (label: string, value: number, strong = false) => (
    <div className={cx("flex justify-between gap-4", strong && "font-semibold text-slate-900")}><dt className={strong ? "" : "text-slate-500"}>{label}</dt><dd className="tabular-nums">{inr(value)}</dd></div>
  );
  return (
    <dl className={cx("space-y-1", className)}>
      {row("Taxable amount", inv.subtotal)}
      {inv.is_interstate ? row("IGST", inv.igst) : <>{row("CGST", inv.cgst)}{row("SGST", inv.sgst)}</>}
      {inv.round_off !== 0 && row("Round off", inv.round_off)}
      <div className="flex justify-between border-t-2 border-[var(--accent)] pt-1.5 text-base font-bold text-slate-900"><dt>Total</dt><dd className="tabular-nums">{inr(inv.total)}</dd></div>
      {facts.settles && format.show_payment_status && (
        <>
          {row(inv.type === "sale" ? "Received" : "Paid", inv.amount_paid)}
          {inv.credited > 0 && row(inv.type === "sale" ? "Credit notes" : "Debit notes", inv.credited)}
          {row("Balance due", inv.balance_due, true)}
        </>
      )}
    </dl>
  );
}

function TaxSummary({ inv, facts }: { inv: Invoice; facts: ReturnType<typeof useFacts> }) {
  if (!facts.rates.length) return null;
  return (
    <table className="w-full text-xs">
      <thead><tr className="border-b border-slate-200 text-left text-slate-500"><th className="py-1">GST rate</th><th className="py-1 text-right">Taxable</th><th className="py-1 text-right">{inv.is_interstate ? "IGST" : "CGST + SGST"}</th></tr></thead>
      <tbody>
        {facts.rates.map(([rate, b]) => (
          <tr key={rate}><td className="py-0.5">{rate}%</td><td className="py-0.5 text-right tabular-nums">{inr(b.taxable)}</td><td className="py-0.5 text-right tabular-nums">{inr(b.tax)}</td></tr>
        ))}
      </tbody>
    </table>
  );
}

function Footer({ business, inv, format, facts }: { business: Business; inv: Invoice; format: InvoiceFormat; facts: ReturnType<typeof useFacts> }) {
  if (!(inv.notes || facts.bank || facts.terms || facts.signature || facts.upi || format.footer)) return null;
  return (
    <>
      <div className="mt-6 grid gap-5 border-t border-slate-200 pt-4 text-sm sm:grid-cols-[1fr_auto] print:grid-cols-[1fr_auto]">
        <div className="space-y-3">
          {inv.notes && <div><Label>Notes</Label><p className="mt-0.5 whitespace-pre-line text-slate-700">{inv.notes}</p></div>}
          {facts.bank && <div><Label>Bank details</Label><p className="mt-0.5 whitespace-pre-line text-slate-700">{facts.bank}</p></div>}
          {facts.terms && <div><Label>Terms & conditions</Label><p className="mt-0.5 whitespace-pre-line text-xs text-slate-600">{facts.terms}</p></div>}
        </div>
        <div className="flex items-end gap-6">
          {facts.upi && (
            <div className="text-center">
              <UpiQr uri={facts.upi} />
              <p className="mt-1 text-[10px] text-slate-500">Scan to pay {inr(inv.balance_due)}<br />{format.upi_id}</p>
            </div>
          )}
          {facts.signature && (
            <div className="min-w-44 text-center">
              {format.signature ? <img src={format.signature} alt="" className="mx-auto mb-1 h-14 object-contain" /> : <div className="h-14" />}
              <p className="border-t border-slate-400 pt-1 text-xs text-slate-600">For {business.name}<br />Authorised signatory</p>
            </div>
          )}
        </div>
      </div>
      {format.footer && <p className="mt-4 text-center text-xs text-slate-500">{format.footer}</p>}
    </>
  );
}

// --- layouts ---

/** Classic (white header, accent rules) and Modern (accent header band). */
function Standard(props: Props) {
  const { inv, business, format, copyLabel } = props;
  const facts = useFacts(props);
  const modern = format.template === "modern";
  const compactPaper = format.paper === "a5";
  return (
    <div className={cx("text-sm text-slate-800", compactPaper ? "p-4 text-[12px]" : "p-6 sm:p-10")}>
      <header className={cx("flex flex-wrap items-start justify-between gap-6", modern ? "-mx-6 -mt-6 mb-5 rounded-t-lg bg-[var(--accent)] px-6 py-5 text-white sm:-mx-10 sm:-mt-10 sm:px-10" : "border-b-2 border-[var(--accent)] pb-5")}>
        <div className="flex items-start gap-4">
          {format.logo && facts.outgoing && <img src={format.logo} alt="" className={cx("h-16 w-auto max-w-40 object-contain", modern && "rounded bg-white p-1")} />}
          <div className={cx("space-y-0.5", modern ? "text-white/90" : "text-slate-600")}>
            <h1 className={cx("text-xl font-bold", modern ? "text-white" : "text-slate-900")}>{facts.issuer.name}</h1>
            {facts.issuer.address && <p className="whitespace-pre-line">{facts.issuer.address}</p>}
            {facts.issuer.phone && <p>Phone: {facts.issuer.phone}</p>}
            {facts.issuer.email && <p>Email: {facts.issuer.email}</p>}
            {facts.issuer.gstin && <p>GSTIN: <span className="font-mono">{facts.issuer.gstin}</span></p>}
          </div>
        </div>
        <div className="text-right">
          {copyLabel && <p className={cx("mb-1 text-[10px] font-semibold uppercase tracking-wider", modern ? "text-white/75" : "text-slate-500")}>{copyLabel}</p>}
          <p className={cx("text-sm font-bold uppercase tracking-wider", modern ? "text-white" : "text-[var(--accent)]")}>{facts.title}</p>
          <p className={cx("mt-1 text-lg font-semibold", modern ? "text-white" : "text-slate-900")}>{inv.number}</p>
          <p className={modern ? "text-white/90" : "text-slate-600"}>Date: {fmtDate(inv.date)}</p>
          {inv.due_date && <p className={modern ? "text-white/90" : "text-slate-600"}>Due: {fmtDate(inv.due_date)}</p>}
          {inv.against_number && <p className={modern ? "text-white/90" : "text-slate-600"}>Against: {inv.against_number}</p>}
        </div>
      </header>

      <div className="grid gap-6 border-b border-slate-200 py-4 sm:grid-cols-2 print:grid-cols-2">
        <div><Label>{facts.isPurchase ? "Billed to" : "Bill to"}</Label><div className="mt-1"><PartyBlock who={facts.recipient} /></div></div>
        <div className="sm:text-right print:text-right"><Label>Place of supply</Label><p className="mt-1">{inv.place_of_supply || "—"}</p></div>
      </div>

      <table className="mt-4 w-full text-sm">
        <thead>
          <tr className={cx("text-left text-[11px] font-semibold uppercase", modern ? "bg-[color-mix(in_srgb,var(--accent)_12%,white)] text-slate-700" : "border-b-2 border-slate-800 text-slate-600")}>
            <th className="px-1 py-2">#</th>
            <th className="px-1 py-2">Item</th>
            {format.show_hsn && <th className="px-1 py-2">HSN/SAC</th>}
            <th className="px-1 py-2 text-right">Qty</th>
            <th className="px-1 py-2 text-right">Rate</th>
            {facts.hasDiscount && <th className="px-1 py-2 text-right">Disc</th>}
            <th className="px-1 py-2 text-right">GST</th>
            <th className="px-1 py-2 text-right">Amount</th>
          </tr>
        </thead>
        <tbody>
          {inv.lines.map((l, i) => (
            <tr key={l.id ?? i} className="border-b border-slate-100 align-top">
              <td className="px-1 py-2 text-slate-500">{i + 1}</td>
              <td className="px-1 py-2 font-medium">{l.name}</td>
              {format.show_hsn && <td className="px-1 py-2 text-slate-500">{l.hsn || "—"}</td>}
              <td className="px-1 py-2 text-right tabular-nums">{num(l.qty)} {l.unit}</td>
              <td className="px-1 py-2 text-right tabular-nums">{inr(l.rate)}</td>
              {facts.hasDiscount && <td className="px-1 py-2 text-right tabular-nums">{l.discount_pct ? `${l.discount_pct}%` : "—"}</td>}
              <td className="px-1 py-2 text-right tabular-nums">{l.tax_rate}%</td>
              <td className="px-1 py-2 text-right tabular-nums">{inr(l.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="mt-5 grid gap-6 sm:grid-cols-2 print:grid-cols-2">
        <div className="space-y-4">
          {format.show_tax_summary && <TaxSummary inv={inv} facts={facts} />}
          {format.show_amount_in_words && <div><Label>Amount in words</Label><p className="mt-0.5">{amountInWords(inv.total)}</p></div>}
        </div>
        <Totals inv={inv} format={format} facts={facts} />
      </div>
      <Footer business={business} inv={inv} format={format} facts={facts} />
    </div>
  );
}

/** The traditional boxed GST bill: every section in a ruled box, small type, fits a lot on one page. */
function Compact(props: Props) {
  const { inv, business, format, copyLabel } = props;
  const facts = useFacts(props);
  const cell = "border border-slate-400 px-1.5 py-1";
  return (
    <div className="p-4 text-[11px] leading-snug text-slate-900">
      <div className="flex items-center justify-between border border-b-0 border-slate-400 px-2 py-1">
        <span className="font-bold uppercase tracking-wider text-[var(--accent)]">{facts.title}</span>
        {copyLabel && <span className="text-[10px] uppercase">{copyLabel}</span>}
      </div>
      <div className="grid grid-cols-2 border border-slate-400">
        <div className="flex gap-3 border-r border-slate-400 p-2">
          {format.logo && facts.outgoing && <img src={format.logo} alt="" className="h-12 w-auto max-w-28 object-contain" />}
          <div><p className="text-sm font-bold">{facts.issuer.name}</p>
            {facts.issuer.address && <p className="whitespace-pre-line">{facts.issuer.address}</p>}
            {(facts.issuer.phone || facts.issuer.email) && (
              <p>{[facts.issuer.phone && `Ph: ${facts.issuer.phone}`, facts.issuer.email && `Email: ${facts.issuer.email}`].filter(Boolean).join(" · ")}</p>
            )}
            {facts.issuer.gstin && <p>GSTIN: <span className="font-mono">{facts.issuer.gstin}</span></p>}
            {facts.issuer.state && <p>State: {facts.issuer.state}</p>}
          </div>
        </div>
        <div className="grid grid-cols-2">
          {[["Invoice no.", inv.number], ["Date", fmtDate(inv.date)], ["Due date", inv.due_date ? fmtDate(inv.due_date) : "—"], ["Place of supply", inv.place_of_supply || "—"]].map(([k, v]) => (
            <div key={k} className="border-b border-r border-slate-400 p-1.5 last:border-r-0 [&:nth-child(2n)]:border-r-0"><p className="text-[9px] uppercase text-slate-500">{k}</p><p className="font-semibold">{v}</p></div>
          ))}
          {inv.against_number && <div className="col-span-2 p-1.5"><span className="text-slate-500">Against: </span>{inv.against_number}</div>}
        </div>
      </div>
      <div className="border border-t-0 border-slate-400 p-2">
        <p className="text-[9px] uppercase text-slate-500">{facts.isPurchase ? "Billed to" : "Bill to"}</p>
        <PartyBlock who={facts.recipient} />
      </div>
      <table className="w-full border-collapse">
        <thead>
          <tr className="bg-[color-mix(in_srgb,var(--accent)_10%,white)] text-left">
            <th className={cell}>#</th><th className={cell}>Description</th>
            {format.show_hsn && <th className={cell}>HSN/SAC</th>}
            <th className={cx(cell, "text-right")}>Qty</th><th className={cx(cell, "text-right")}>Rate</th>
            {facts.hasDiscount && <th className={cx(cell, "text-right")}>Disc</th>}
            <th className={cx(cell, "text-right")}>Taxable</th><th className={cx(cell, "text-right")}>GST</th><th className={cx(cell, "text-right")}>Amount</th>
          </tr>
        </thead>
        <tbody>
          {inv.lines.map((l, i) => (
            <tr key={l.id ?? i}>
              <td className={cell}>{i + 1}</td><td className={cell}>{l.name}</td>
              {format.show_hsn && <td className={cell}>{l.hsn || ""}</td>}
              <td className={cx(cell, "text-right tabular-nums")}>{num(l.qty)} {l.unit}</td>
              <td className={cx(cell, "text-right tabular-nums")}>{inr(l.rate)}</td>
              {facts.hasDiscount && <td className={cx(cell, "text-right tabular-nums")}>{l.discount_pct ? `${l.discount_pct}%` : ""}</td>}
              <td className={cx(cell, "text-right tabular-nums")}>{inr(l.taxable ?? 0)}</td>
              <td className={cx(cell, "text-right tabular-nums")}>{l.tax_rate}%</td>
              <td className={cx(cell, "text-right tabular-nums")}>{inr(l.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="grid grid-cols-[1fr_16rem] border border-t-0 border-slate-400">
        <div className="space-y-2 border-r border-slate-400 p-2">
          {format.show_tax_summary && <TaxSummary inv={inv} facts={facts} />}
          {format.show_amount_in_words && <p><span className="text-slate-500">In words: </span>{amountInWords(inv.total)}</p>}
        </div>
        <Totals inv={inv} format={format} facts={facts} className="p-2" />
      </div>
      <div className="border border-t-0 border-slate-400 px-2 pb-2">
        <Footer business={business} inv={inv} format={format} facts={facts} />
      </div>
    </div>
  );
}

/** An 80 mm till receipt: one column, items as lines, totals, QR to pay. */
function Thermal(props: Props) {
  const { inv, business, format, copyLabel } = props;
  const facts = useFacts(props);
  const rule = <div className="my-1.5 border-t border-dashed border-slate-500" />;
  return (
    <div className="mx-auto max-w-[76mm] p-2 font-mono text-[11px] leading-tight text-black">
      <div className="text-center">
        {format.logo && facts.outgoing && <img src={format.logo} alt="" className="mx-auto mb-1 h-10 object-contain grayscale" />}
        <p className="text-[13px] font-bold">{facts.issuer.name}</p>
        {facts.issuer.address && <p className="whitespace-pre-line">{facts.issuer.address}</p>}
        {facts.issuer.phone && <p>Ph: {facts.issuer.phone}</p>}
        {facts.issuer.email && <p className="break-all">{facts.issuer.email}</p>}
        {facts.issuer.gstin && <p>GSTIN: {facts.issuer.gstin}</p>}
        <p className="mt-1 font-bold uppercase">{facts.title}</p>
        {copyLabel && <p className="uppercase">{copyLabel}</p>}
      </div>
      {rule}
      <div className="flex justify-between"><span>{inv.number}</span><span>{fmtDate(inv.date)}</span></div>
      {inv.party_name && <p>To: {inv.party_name}{facts.recipient.gstin ? ` (${facts.recipient.gstin})` : ""}</p>}
      {rule}
      {inv.lines.map((l, i) => (
        <div key={l.id ?? i} className="mb-1">
          <p>{l.name}{format.show_hsn && l.hsn ? ` [${l.hsn}]` : ""}</p>
          <div className="flex justify-between"><span>{num(l.qty)} x {inr(l.rate)}{l.discount_pct ? ` -${l.discount_pct}%` : ""} @{l.tax_rate}%</span><span>{inr(l.amount)}</span></div>
        </div>
      ))}
      {rule}
      <div className="flex justify-between"><span>Taxable</span><span>{inr(inv.subtotal)}</span></div>
      {inv.is_interstate ? <div className="flex justify-between"><span>IGST</span><span>{inr(inv.igst)}</span></div> : (
        <><div className="flex justify-between"><span>CGST</span><span>{inr(inv.cgst)}</span></div><div className="flex justify-between"><span>SGST</span><span>{inr(inv.sgst)}</span></div></>
      )}
      {inv.round_off !== 0 && <div className="flex justify-between"><span>Round off</span><span>{inr(inv.round_off)}</span></div>}
      <div className="mt-1 flex justify-between text-[13px] font-bold"><span>TOTAL</span><span>{inr(inv.total)}</span></div>
      {facts.settles && format.show_payment_status && inv.balance_due > 0.005 && <div className="flex justify-between"><span>Balance due</span><span>{inr(inv.balance_due)}</span></div>}
      {format.show_amount_in_words && <p className="mt-1">{amountInWords(inv.total)}</p>}
      {facts.upi && <div className="mt-2 flex flex-col items-center"><UpiQr uri={facts.upi} size={110} /><p>Scan to pay via UPI</p></div>}
      {rule}
      {inv.notes && <p className="whitespace-pre-line">{inv.notes}</p>}
      {facts.terms && <p className="whitespace-pre-line">{facts.terms}</p>}
      <p className="mt-1 text-center">{format.footer || `Thank you! — ${business.name}`}</p>
    </div>
  );
}
