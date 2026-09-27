import { ArrowLeft, ArrowRightLeft, IndianRupee, MessageCircle, Pencil, Printer, Trash2, Undo2, X } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { HistoryCard } from "../components/audit";
import PaymentModal from "../components/PaymentModal";
import { Badge, Button, Card, ErrorNote, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { amountInWords, fmtDate, inr, num } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Invoice, Party } from "../lib/types";
import { DOC } from "./InvoiceList";

const TITLE = { sale: "Tax Invoice", purchase: "Purchase Bill", estimate: "Estimate / Quotation", credit_note: "Credit Note", debit_note: "Debit Note" };
// The return document for each kind of invoice, and where its form lives.
const RETURN = { sale: { label: "Credit note", path: "/app/credit-notes/new" }, purchase: { label: "Debit note", path: "/app/debit-notes/new" } } as const;

export default function InvoiceView() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { business, can } = useAuth();
  const [paying, setPaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { data, error: loadError, loading, reload } = useFetch(async () => {
    const inv = await api<Invoice>(`/invoices/${id}`);
    const party = inv.party_id ? await api<Party>(`/parties/${inv.party_id}`) : null;
    return { inv, party };
  }, [id]);

  if (loading && !data) return <Spinner />;
  if (loadError || !data) return <ErrorNote message={loadError} />;
  const { inv, party } = data;
  const doc = DOC[inv.type];
  const area = inv.type === "purchase" || inv.type === "debit_note" ? "purchases" : "sales";

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = () => {
    if (!confirm(`Delete ${inv.number}? Stock and payments recorded with it will be reversed.`)) return;
    run(async () => {
      await api(`/invoices/${inv.id}`, { method: "DELETE" });
      navigate(doc.path);
    });
  };

  const convert = () =>
    run(async () => {
      const sale = await api<Invoice>(`/invoices/${inv.id}/convert`, { method: "POST" });
      navigate(`/app/invoices/${sale.id}`);
    });

  const deletePayment = (paymentId: number) => {
    if (!confirm("Remove this payment?")) return;
    run(async () => {
      await api(`/payments/${paymentId}`, { method: "DELETE" });
      reload();
    });
  };

  const whatsapp = () => {
    const text = [
      `Hello ${inv.party_name},`,
      `${TITLE[inv.type]} ${inv.number} dated ${fmtDate(inv.date)} from ${business?.name}.`,
      `Total: ${inr(inv.total)}`,
      doc.settles && inv.balance_due > 0 ? `Balance due: ${inr(inv.balance_due)}${inv.due_date ? ` by ${fmtDate(inv.due_date)}` : ""}` : "",
      "Thank you!",
    ].filter(Boolean).join("\n");
    const phone = party?.phone?.replace(/\D/g, "");
    const to = phone ? (phone.length === 10 ? `91${phone}` : phone) : "";
    window.open(`https://wa.me/${to}?text=${encodeURIComponent(text)}`, "_blank", "noopener");
  };

  const byRate = new Map<number, { taxable: number; tax: number }>();
  for (const l of inv.lines) {
    const b = byRate.get(l.tax_rate) ?? { taxable: 0, tax: 0 };
    b.taxable += l.taxable ?? 0;
    b.tax += l.tax_amount ?? 0;
    byRate.set(l.tax_rate, b);
  }
  const hasDiscount = inv.lines.some((l) => l.discount_pct > 0);
  const seller = inv.type === "purchase" ? null : business;

  return (
    <>
      <div className="no-print mb-4 flex flex-wrap items-center justify-between gap-3">
        <Link to={doc.path} className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> {doc.title}</Link>
        <div className="flex flex-wrap gap-2">
          {inv.type === "estimate" && !inv.converted_to_id && <Button onClick={convert} loading={busy}><ArrowRightLeft className="size-4" /> Convert to sale</Button>}
          {inv.type === "estimate" && inv.converted_to_id && <Link to={`/app/invoices/${inv.converted_to_id}`}><Button variant="secondary">View sale invoice</Button></Link>}
          {doc.settles && inv.balance_due > 0 && (
            <Button onClick={() => setPaying(true)}><IndianRupee className="size-4" /> {inv.type === "sale" ? "Receive payment" : "Make payment"}</Button>
          )}
          {(inv.type === "sale" || inv.type === "purchase") && inv.party_id && (
            <Link to={`${RETURN[inv.type].path}?party=${inv.party_id}&against=${inv.id}`}><Button variant="secondary"><Undo2 className="size-4" /> {RETURN[inv.type].label}</Button></Link>
          )}
          <Button variant="secondary" onClick={() => window.print()}><Printer className="size-4" /> Print / PDF</Button>
          {(inv.type === "sale" || inv.type === "estimate" || inv.type === "credit_note") && <Button variant="secondary" onClick={whatsapp}><MessageCircle className="size-4" /> WhatsApp</Button>}
          {can(area, "write") && <Link to={`/app/invoices/${inv.id}/edit`}><Button variant="secondary"><Pencil className="size-4" /> Edit</Button></Link>}
          {can(area, "full") && <Button variant="danger" onClick={remove} disabled={busy} aria-label="Delete"><Trash2 className="size-4" /></Button>}
        </div>
      </div>
      <div className="no-print mb-4"><ErrorNote message={error} /></div>

      <div className="grid gap-5 xl:grid-cols-[1fr_300px]">
        <Card className="print-area mx-auto w-full max-w-4xl p-6 sm:p-10">
          <div className="flex flex-wrap items-start justify-between gap-6 border-b border-slate-200 pb-6">
            <div>
              <h1 className="text-xl font-bold text-slate-900">{seller?.name ?? inv.party_name}</h1>
              <div className="mt-1 space-y-0.5 text-sm text-slate-600">
                {seller ? (
                  <>
                    {seller.address && <p className="whitespace-pre-line">{seller.address}</p>}
                    {seller.phone && <p>Phone: {seller.phone}</p>}
                    {seller.gstin && <p>GSTIN: <span className="font-mono">{seller.gstin}</span></p>}
                    {seller.state && <p>State: {seller.state}</p>}
                  </>
                ) : (
                  <>
                    {party?.address && <p>{party.address}</p>}
                    {party?.gstin && <p>GSTIN: <span className="font-mono">{party.gstin}</span></p>}
                  </>
                )}
              </div>
            </div>
            <div className="text-right">
              <p className="text-sm font-semibold uppercase tracking-wider text-brand-700">{TITLE[inv.type]}</p>
              <p className="mt-1 text-lg font-semibold text-slate-900">{inv.number}</p>
              <p className="text-sm text-slate-600">Date: {fmtDate(inv.date)}</p>
              {inv.due_date && <p className="text-sm text-slate-600">Due: {fmtDate(inv.due_date)}</p>}
              {inv.against_invoice_id && (
                <p className="text-sm text-slate-600">Against: <Link to={`/app/invoices/${inv.against_invoice_id}`} className="text-brand-700 hover:underline">{inv.against_number}</Link></p>
              )}
              <div className="no-print mt-2"><Badge tone={inv.status}>{inv.status}</Badge></div>
            </div>
          </div>

          <div className="grid gap-6 border-b border-slate-200 py-5 text-sm sm:grid-cols-2">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">{inv.type === "purchase" ? "Billed to" : "Bill to"}</p>
              {inv.type === "purchase" ? (
                <p className="mt-1 font-semibold text-slate-900">{business?.name}</p>
              ) : (
                <>
                  <p className="mt-1 font-semibold text-slate-900">{inv.party_name}</p>
                  {party?.address && <p className="text-slate-600">{party.address}</p>}
                  {party?.phone && <p className="text-slate-600">Phone: {party.phone}</p>}
                  {party?.gstin && <p className="text-slate-600">GSTIN: <span className="font-mono">{party.gstin}</span></p>}
                </>
              )}
            </div>
            <div className="sm:text-right">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Place of supply</p>
              <p className="mt-1 text-slate-800">{inv.place_of_supply || "—"}</p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="mt-4 w-full min-w-[560px] text-sm">
              <thead>
                <tr className="border-b-2 border-slate-800 text-left text-xs font-semibold uppercase text-slate-600">
                  <th className="py-2 pr-2">#</th>
                  <th className="py-2 pr-2">Item</th>
                  <th className="py-2 pr-2">HSN/SAC</th>
                  <th className="py-2 pr-2 text-right">Qty</th>
                  <th className="py-2 pr-2 text-right">Rate</th>
                  {hasDiscount && <th className="py-2 pr-2 text-right">Disc</th>}
                  <th className="py-2 pr-2 text-right">GST</th>
                  <th className="py-2 text-right">Amount</th>
                </tr>
              </thead>
              <tbody>
                {inv.lines.map((l, i) => (
                  <tr key={l.id} className="border-b border-slate-100">
                    <td className="py-2.5 pr-2 text-slate-500">{i + 1}</td>
                    <td className="py-2.5 pr-2 font-medium text-slate-800">{l.name}</td>
                    <td className="py-2.5 pr-2 text-slate-500">{l.hsn || "—"}</td>
                    <td className="py-2.5 pr-2 text-right tabular-nums">{num(l.qty)} {l.unit}</td>
                    <td className="py-2.5 pr-2 text-right tabular-nums">{inr(l.rate)}</td>
                    {hasDiscount && <td className="py-2.5 pr-2 text-right tabular-nums">{l.discount_pct ? `${l.discount_pct}%` : "—"}</td>}
                    <td className="py-2.5 pr-2 text-right tabular-nums">{l.tax_rate}%</td>
                    <td className="py-2.5 text-right tabular-nums">{inr(l.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-6 grid gap-6 sm:grid-cols-2">
            <div className="text-sm">
              {[...byRate.entries()].some(([r]) => r > 0) && (
                <table className="w-full text-xs">
                  <thead><tr className="border-b border-slate-200 text-left text-slate-500"><th className="py-1">GST rate</th><th className="py-1 text-right">Taxable</th><th className="py-1 text-right">{inv.is_interstate ? "IGST" : "CGST + SGST"}</th></tr></thead>
                  <tbody>
                    {[...byRate.entries()].filter(([r]) => r > 0).map(([rate, b]) => (
                      <tr key={rate}><td className="py-1">{rate}%</td><td className="py-1 text-right tabular-nums">{inr(b.taxable)}</td><td className="py-1 text-right tabular-nums">{inr(b.tax)}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-400">Amount in words</p>
              <p className="mt-1 text-slate-700">{amountInWords(inv.total)}</p>
            </div>
            <dl className="space-y-1.5 text-sm">
              <div className="flex justify-between"><dt className="text-slate-500">Taxable amount</dt><dd className="tabular-nums">{inr(inv.subtotal)}</dd></div>
              {inv.is_interstate ? (
                <div className="flex justify-between"><dt className="text-slate-500">IGST</dt><dd className="tabular-nums">{inr(inv.igst)}</dd></div>
              ) : (
                <>
                  <div className="flex justify-between"><dt className="text-slate-500">CGST</dt><dd className="tabular-nums">{inr(inv.cgst)}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">SGST</dt><dd className="tabular-nums">{inr(inv.sgst)}</dd></div>
                </>
              )}
              {inv.round_off !== 0 && <div className="flex justify-between"><dt className="text-slate-500">Round off</dt><dd className="tabular-nums">{inr(inv.round_off)}</dd></div>}
              <div className="flex justify-between border-t-2 border-slate-800 pt-2 text-base font-bold text-slate-900"><dt>Total</dt><dd className="tabular-nums">{inr(inv.total)}</dd></div>
              {doc.settles && (
                <>
                  <div className="flex justify-between"><dt className="text-slate-500">{inv.type === "sale" ? "Received" : "Paid"}</dt><dd className="tabular-nums">{inr(inv.amount_paid)}</dd></div>
                  {inv.credited > 0 && (
                    <div className="flex justify-between"><dt className="text-slate-500">{inv.type === "sale" ? "Credit notes" : "Debit notes"}</dt><dd className="tabular-nums">{inr(inv.credited)}</dd></div>
                  )}
                  <div className="flex justify-between font-semibold"><dt>Balance</dt><dd className="tabular-nums">{inr(inv.balance_due)}</dd></div>
                </>
              )}
            </dl>
          </div>

          {(inv.notes || (inv.type !== "purchase" && (business?.bank_details || business?.terms))) && (
            <div className="mt-8 grid gap-6 border-t border-slate-200 pt-5 text-sm sm:grid-cols-2">
              <div className="space-y-4">
                {inv.notes && <div><p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Notes</p><p className="mt-1 whitespace-pre-line text-slate-700">{inv.notes}</p></div>}
                {inv.type !== "purchase" && business?.bank_details && <div><p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Bank details</p><p className="mt-1 whitespace-pre-line text-slate-700">{business.bank_details}</p></div>}
                {inv.type !== "purchase" && business?.terms && <div><p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Terms & conditions</p><p className="mt-1 whitespace-pre-line text-slate-700">{business.terms}</p></div>}
              </div>
              {inv.type !== "purchase" && (
                <div className="flex flex-col items-end justify-end">
                  <div className="h-14" />
                  <p className="border-t border-slate-400 pt-1 text-xs text-slate-600">For {business?.name} · Authorised signatory</p>
                </div>
              )}
            </div>
          )}
        </Card>

        <div className="space-y-5">
        {inv.adjustments.length > 0 && (
          <Card className="no-print h-fit p-5">
            <h2 className="font-semibold text-slate-900">{inv.type === "sale" ? "Credit notes" : "Debit notes"}</h2>
            <ul className="mt-3 divide-y divide-slate-100 text-sm">
              {inv.adjustments.map((a) => (
                <li key={a.id} className="flex justify-between py-2">
                  <Link to={`/app/invoices/${a.id}`} className="text-brand-700 hover:underline">{a.number}</Link>
                  <span className="text-slate-500">{fmtDate(a.date)} · <span className="tabular-nums text-slate-800">{inr(a.total)}</span></span>
                </li>
              ))}
            </ul>
          </Card>
        )}
        {doc.settles && (
          <Card className="no-print h-fit p-5">
            <h2 className="font-semibold text-slate-900">Payments</h2>
            {inv.payments.length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">No payments recorded yet.</p>
            ) : (
              <ul className="mt-3 divide-y divide-slate-100 text-sm">
                {inv.payments.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-2 py-2.5">
                    <div>
                      <p className="font-medium tabular-nums text-slate-900">{inr(p.amount)}</p>
                      <p className="text-xs capitalize text-slate-500">{fmtDate(p.date)} · {p.mode}{p.reference ? ` · ${p.reference}` : ""}</p>
                    </div>
                    <button className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => deletePayment(p.id)} aria-label="Remove payment"><X className="size-4" /></button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        )}
        <HistoryCard key={`${inv.id}-${inv.total}-${inv.amount_paid}`} entityType={inv.type} entityId={inv.id} />
        </div>
      </div>

      <PaymentModal
        open={paying}
        onClose={() => setPaying(false)}
        onSaved={reload}
        direction={inv.type === "purchase" ? "out" : "in"}
        partyId={inv.party_id}
        invoice={inv}
      />
    </>
  );
}
