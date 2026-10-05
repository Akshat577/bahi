import { ArrowLeft, ArrowRightLeft, IndianRupee, MessageCircle, Pencil, Printer, Trash2, Undo2, X } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { HistoryCard } from "../components/audit";
import PaymentModal from "../components/PaymentModal";
import InvoiceDocument, { COPY_LABELS, DEFAULT_FORMAT, PAPER_WIDTH, pageCss } from "../components/invoice/InvoiceDocument";
import { Badge, Button, Card, cx, ErrorNote, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, inr } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Invoice, Party } from "../lib/types";
import { DOC } from "./InvoiceList";
import { usePageAction } from "../lib/shortcuts";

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

  usePageAction("print", () => window.print());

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
      `${inv.type === "sale" ? (business?.invoice_format.title ?? "Invoice") : DOC[inv.type].title.replace(/s$/, "")} ${inv.number} dated ${fmtDate(inv.date)} from ${business?.name}.`,
      `Total: ${inr(inv.total)}`,
      doc.settles && inv.balance_due > 0 ? `Balance due: ${inr(inv.balance_due)}${inv.due_date ? ` by ${fmtDate(inv.due_date)}` : ""}` : "",
      "Thank you!",
    ].filter(Boolean).join("\n");
    const phone = party?.phone?.replace(/\D/g, "");
    const to = phone ? (phone.length === 10 ? `91${phone}` : phone) : "";
    window.open(`https://wa.me/${to}?text=${encodeURIComponent(text)}`, "_blank", "noopener");
  };

  const format = business?.invoice_format ?? DEFAULT_FORMAT;
  // Several labelled copies (Original / Duplicate / Triplicate) when the format asks for them.
  const copies: (string | undefined)[] = format.copies > 1 && inv.type !== "estimate" ? COPY_LABELS.slice(0, format.copies) : [undefined];

  return (
    <>
      <div className="no-print mb-4 flex flex-wrap items-center justify-between gap-3">
        <Link to={doc.path} className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> {doc.title}</Link>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={inv.status}>{inv.status}</Badge>
          {inv.type === "estimate" && !inv.converted_to_id && <Button onClick={convert} loading={busy}><ArrowRightLeft className="size-4" /> Convert to sale</Button>}
          {inv.type === "estimate" && inv.converted_to_id && <Link to={`/app/invoices/${inv.converted_to_id}`}><Button variant="secondary">View sale invoice</Button></Link>}
          {doc.settles && inv.balance_due > 0 && (
            <Button onClick={() => setPaying(true)}><IndianRupee className="size-4" /> {inv.type === "sale" ? "Receive payment" : "Make payment"}</Button>
          )}
          {(inv.type === "sale" || inv.type === "purchase") && inv.party_id && (
            <Link to={`${RETURN[inv.type].path}?party=${inv.party_id}&against=${inv.id}`}><Button variant="secondary"><Undo2 className="size-4" /> {RETURN[inv.type].label}</Button></Link>
          )}
          <Button variant="secondary" onClick={() => window.print()} title="Alt+P"><Printer className="size-4" /> Print / PDF</Button>
          {can("settings", "write") && <Link to="/app/settings/invoice-format" className="text-sm text-slate-500 hover:text-brand-700">Format…</Link>}
          {(inv.type === "sale" || inv.type === "estimate" || inv.type === "credit_note") && <Button variant="secondary" onClick={whatsapp}><MessageCircle className="size-4" /> WhatsApp</Button>}
          {can(area, "write") && <Link to={`/app/invoices/${inv.id}/edit`}><Button variant="secondary"><Pencil className="size-4" /> Edit</Button></Link>}
          {can(area, "full") && <Button variant="danger" onClick={remove} disabled={busy} aria-label="Delete"><Trash2 className="size-4" /></Button>}
        </div>
      </div>
      <div className="no-print mb-4"><ErrorNote message={error} /></div>

      <div className="grid gap-5 xl:grid-cols-[1fr_300px]">
        <div className={cx("mx-auto w-full", PAPER_WIDTH[format.paper])}>
          <style>{pageCss(format.paper)}</style>
          {copies.map((label, i) => (
            // Extra copies only appear on paper, each on its own page.
            <div key={i} className={cx("overflow-hidden rounded-xl shadow-sm ring-1 ring-slate-200 print:rounded-none print:shadow-none print:ring-0", i > 0 && "hidden break-before-page print:block")}>
              <InvoiceDocument inv={inv} party={party} business={business!} format={format} copyLabel={label} />
            </div>
          ))}
          {inv.against_invoice_id && (
            <p className="no-print mt-2 text-sm text-slate-500">Against <Link to={`/app/invoices/${inv.against_invoice_id}`} className="text-brand-700 hover:underline">{inv.against_number}</Link></p>
          )}
        </div>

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
