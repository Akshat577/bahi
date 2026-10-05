import { AlertTriangle, ArrowLeft, CheckCircle2, FileText, Plus, Trash2, UserPlus } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import MoneyAccountSelect from "../components/MoneyAccountSelect";
import PartyModal from "../components/PartyModal";
import ScanBill, { type Scanned } from "../components/ScanBill";
import { MODES } from "../components/PaymentModal";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Spinner, Textarea } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { addDays, fmtDate, inr, isoDate, num } from "../lib/format";
import { computeLine, computeTotals, GST_RATES } from "../lib/gst";
import { STATES } from "../lib/states";
import type { Invoice, InvoiceSummary, InvoiceType, Item, Party, PaymentMode } from "../lib/types";
import { DOC } from "./InvoiceList";
import { usePageAction } from "../lib/shortcuts";

interface FormLine {
  key: number;
  item_id: number | null;
  name: string;
  hsn: string;
  unit: string;
  qty: string;
  rate: string;
  discount_pct: string;
  tax_rate: string;
}

let nextKey = 1;
const blankLine = (): FormLine => ({ key: nextKey++, item_id: null, name: "", hsn: "", unit: "PCS", qty: "1", rate: "", discount_pct: "", tax_rate: "0" });
const toNums = (l: FormLine) => ({ qty: Number(l.qty) || 0, rate: Number(l.rate) || 0, discount_pct: Number(l.discount_pct) || 0, tax_rate: Number(l.tax_rate) || 0 });

export default function InvoiceForm({ type: typeProp }: { type?: InvoiceType }) {
  const { id } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { business, refresh } = useAuth();

  const [existing, setExisting] = useState<Invoice | null>(null);
  const [parties, setParties] = useState<Party[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [ready, setReady] = useState(false);

  const [partyId, setPartyId] = useState<string>(params.get("party") ?? "");
  const [number, setNumber] = useState("");
  const [date, setDate] = useState(isoDate());
  const [dueDate, setDueDate] = useState(addDays(isoDate(), 15));
  const [pos, setPos] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<FormLine[]>([blankLine()]);
  const [received, setReceived] = useState("");
  const [mode, setMode] = useState<PaymentMode>("cash");
  const [moneyAccount, setMoneyAccount] = useState("");
  const [against, setAgainst] = useState<string>(params.get("against") ?? "");
  const [partyDocs, setPartyDocs] = useState<InvoiceSummary[]>([]);
  const [addingParty, setAddingParty] = useState(false);
  // A supplier's bill read by AI: what it said, and the photo to check the form against.
  const [scanned, setScanned] = useState<Scanned | null>(null);
  const [partyInitial, setPartyInitial] = useState<Scanned["draft"]["supplier"] | undefined>(undefined);
  const location = useLocation();
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const type: InvoiceType = existing?.type ?? typeProp ?? "sale";
  const doc = DOC[type];
  const isNote = type === "credit_note" || type === "debit_note";
  // What a note returns against, and which price list applies.
  const againstType = type === "debit_note" ? "purchase" : "sale";
  const priceKey = type === "purchase" || type === "debit_note" ? "purchase_price" : "sale_price";

  useEffect(() => {
    Promise.all([
      api<Party[]>("/parties"),
      api<Item[]>("/items"),
      id ? api<Invoice>(`/invoices/${id}`) : Promise.resolve(null),
    ])
      .then(([p, i, inv]) => {
        setParties(p);
        setItems(i);
        if (inv) {
          setExisting(inv);
          setPartyId(inv.party_id ? String(inv.party_id) : "");
          setNumber(inv.number);
          setDate(inv.date);
          setDueDate(inv.due_date ?? "");
          setAgainst(inv.against_invoice_id ? String(inv.against_invoice_id) : "");
          setPos(inv.place_of_supply ?? "");
          setNotes(inv.notes ?? "");
          setLines(inv.lines.map((l) => ({
            key: nextKey++, item_id: l.item_id, name: l.name, hsn: l.hsn ?? "", unit: l.unit ?? "",
            qty: String(l.qty), rate: String(l.rate), discount_pct: l.discount_pct ? String(l.discount_pct) : "", tax_rate: String(l.tax_rate),
          })));
        } else {
          const pre = p.find((x) => String(x.id) === params.get("party"));
          setPos(pre?.state ?? business?.state ?? "");
          // Arrived from "Scan bill" on the purchases list.
          const fromScan = (location.state as { scanned?: Scanned } | null)?.scanned;
          if (fromScan && typeProp === "purchase") {
            applyScan(fromScan);
            navigate(location.pathname, { replace: true, state: null }); // a refresh shouldn't re-apply it
          }
        }
      })
      .then(() => {
        const from = params.get("against");
        if (!id && from) return copyFrom(from);
      })
      .catch((e) => setError(e.message))
      .finally(() => setReady(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const party = parties.find((p) => String(p.id) === partyId) ?? null;

  // A note picks the invoice it returns against from that party's invoices.
  useEffect(() => {
    if (!isNote || !partyId) return setPartyDocs([]);
    api<InvoiceSummary[]>("/invoices", { query: { type: againstType, party_id: partyId } }).then(setPartyDocs).catch(() => setPartyDocs([]));
  }, [isNote, partyId, againstType]);

  function applyScan(s: Scanned) {
    const d = s.draft;
    setScanned(s);
    setPartyId(d.party_id ? String(d.party_id) : "");
    setNumber(d.number ?? "");
    setDate(d.date);
    setDueDate(d.due_date ?? addDays(d.date, 15));
    setPos(d.place_of_supply ?? business?.state ?? "");
    setLines(d.lines.map((l) => ({
      key: nextKey++, item_id: l.item_id, name: l.name, hsn: l.hsn ?? "", unit: l.unit ?? "",
      qty: String(l.qty), rate: String(l.rate), discount_pct: l.discount_pct ? String(l.discount_pct) : "", tax_rate: String(l.tax_rate),
    })));
  }

  async function copyFrom(invoiceId: string) {
    const src = await api<Invoice>(`/invoices/${invoiceId}`);
    setPartyId(src.party_id ? String(src.party_id) : "");
    setPos(src.place_of_supply ?? "");
    setAgainst(String(src.id));
    setLines(src.lines.map((l) => ({
      key: nextKey++, item_id: l.item_id, name: l.name, hsn: l.hsn ?? "", unit: l.unit ?? "",
      qty: String(l.qty), rate: String(l.rate), discount_pct: l.discount_pct ? String(l.discount_pct) : "", tax_rate: String(l.tax_rate),
    })));
  }
  const interstate = Boolean(business?.state && pos && business.state !== pos);
  const totals = useMemo(() => computeTotals(lines.filter((l) => l.name).map(toNums), interstate), [lines, interstate]);
  const itemsByName = useMemo(() => new Map(items.map((i) => [i.name.toLowerCase(), i])), [items]);

  const pickParty = (value: string) => {
    setPartyId(value);
    const p = parties.find((x) => String(x.id) === value);
    setPos(p?.state || business?.state || "");
  };

  const updateLine = (key: number, patch: Partial<FormLine>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const setLineName = (key: number, name: string) => {
    const item = itemsByName.get(name.trim().toLowerCase());
    if (item) {
      updateLine(key, {
        name: item.name, item_id: item.id, hsn: item.hsn ?? "", unit: item.unit,
        rate: String(item[priceKey] || ""), tax_rate: String(item.tax_rate),
      });
    } else {
      setLines((ls) => ls.map((l) => (l.key === key ? { ...l, name, item_id: l.item_id && items.find((i) => i.id === l.item_id)?.name === name ? l.item_id : null } : l)));
    }
  };

  // Ctrl+Enter saves (Ctrl+A too, as in Tally). Ctrl+S is the shortcut for a new sales invoice.
  usePageAction("save", () => { if (!saving) save(); });

  const save = async () => {
    setError(null);
    const filled = lines.filter((l) => l.name.trim());
    if (!filled.length) return setError("Add at least one item.");
    if (filled.some((l) => !(Number(l.qty) > 0))) return setError("Every line needs a quantity above zero.");
    setSaving(true);
    const body = {
      number: number.trim() || null,
      date,
      due_date: doc.settles ? dueDate || null : null,
      against_invoice_id: isNote && against ? Number(against) : null,
      party_id: partyId ? Number(partyId) : null,
      place_of_supply: pos || null,
      notes: notes || null,
      lines: filled.map((l) => ({ item_id: l.item_id, name: l.name.trim(), hsn: l.hsn || null, unit: l.unit || null, ...toNums(l) })),
      ...(existing ? {} : { type, amount_received: Number(received) || 0, payment_mode: mode, payment_account_id: moneyAccount ? Number(moneyAccount) : null }),
    };
    try {
      const saved = existing
        ? await api<Invoice>(`/invoices/${existing.id}`, { method: "PUT", body })
        : await api<Invoice>("/invoices", { body });
      refresh().catch(() => {}); // pick up the next invoice number
      navigate(`/app/invoices/${saved.id}`, { replace: true });
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  };

  if (!ready) return <Spinner />;

  const nextNo = business?.[`next_${type}_no` as const];
  const prefix = business?.[`${type}_prefix` as const];

  return (
    <>
      <Link to={existing ? `/app/invoices/${existing.id}` : doc.path} className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800">
        <ArrowLeft className="size-4" /> Back
      </Link>
      <PageHeader
        title={existing ? `Edit ${doc.one.toLowerCase()} ${existing.number}` : `New ${doc.one.toLowerCase()}`}
        actions={type === "purchase" && !existing ? <ScanBill onScanned={applyScan} onError={setError} /> : undefined}
      />
      {scanned && (
        <ScanReview
          scanned={scanned}
          formTotal={totals.total}
          hasParty={!!partyId}
          onAddSupplier={() => { setPartyInitial(scanned.draft.supplier); setAddingParty(true); }}
          onClose={() => setScanned(null)}
        />
      )}

      <Card className="p-5">
        <div className="grid gap-4 md:grid-cols-4">
          <Field label={type === "purchase" || type === "debit_note" ? "Supplier" : "Customer"} className="md:col-span-2">
            <div className="flex gap-2">
              <Select value={partyId} onChange={(e) => { pickParty(e.target.value); setAgainst(""); }}>
                <option value="">{type === "sale" ? "Cash sale (no party)" : "Select party"}</option>
                {parties.map((p) => <option key={p.id} value={p.id}>{p.name}{p.phone ? ` · ${p.phone}` : ""}</option>)}
              </Select>
              <Button variant="secondary" onClick={() => setAddingParty(true)} aria-label="Add party" title="Add party"><UserPlus className="size-4" /></Button>
            </div>
            {party && (
              <p className="mt-1 text-xs text-slate-500">
                {party.gstin ? `GSTIN ${party.gstin}` : "No GSTIN (B2C)"} · Balance {inr(Math.abs(party.balance))} {party.balance >= 0 ? "to receive" : "to pay"}
              </p>
            )}
          </Field>
          <Field label={type === "purchase" ? "Bill number" : `${doc.one} number`}>
            <Input value={number} onChange={(e) => setNumber(e.target.value)} placeholder={existing ? "" : `${prefix ?? ""}${nextNo ?? ""} (auto)`} />
          </Field>
          <Field label="Date">
            <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </Field>
          <Field label="Place of supply" hint={interstate ? "Inter-state: IGST applies" : "Intra-state: CGST + SGST apply"} className="md:col-span-2">
            <Select value={pos} onChange={(e) => setPos(e.target.value)}>
              <option value="">Select state</option>
              {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </Field>
          {doc.settles && (
            <Field label="Due date">
              <Input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            </Field>
          )}
          {isNote && (
            <Field label={`Against ${againstType === "sale" ? "sale invoice" : "purchase bill"}`} hint="Optional. Links the return to the original and reduces its balance" className="md:col-span-2">
              <div className="flex gap-2">
                <Select value={against} onChange={(e) => setAgainst(e.target.value)} disabled={!partyId}>
                  <option value="">{partyId ? "Not linked" : "Pick the party first"}</option>
                  {partyDocs.map((d) => <option key={d.id} value={d.id}>{d.number} · {fmtDate(d.date)} · {inr(d.total)}</option>)}
                </Select>
                <Button variant="secondary" disabled={!against} onClick={() => copyFrom(against)} title="Replace the lines below with this invoice's items">Copy items</Button>
              </div>
            </Field>
          )}
        </div>
      </Card>

      <Card className="mt-5">
        <datalist id="item-names">
          {items.map((i) => <option key={i.id} value={i.name}>{i.track_stock ? `Stock: ${num(i.stock_qty)} ${i.unit}` : "Service"}</option>)}
        </datalist>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="w-8 px-3 py-2.5">#</th>
                <th className="px-2 py-2.5">Item</th>
                <th className="w-24 px-2 py-2.5">HSN</th>
                <th className="w-20 px-2 py-2.5">Qty</th>
                <th className="w-20 px-2 py-2.5">Unit</th>
                <th className="w-28 px-2 py-2.5">Rate (₹)</th>
                <th className="w-20 px-2 py-2.5">Disc %</th>
                <th className="w-24 px-2 py-2.5">GST</th>
                <th className="w-28 px-2 py-2.5 text-right">Amount</th>
                <th className="w-10" />
              </tr>
            </thead>
            <tbody>
              {lines.map((l, idx) => {
                const c = computeLine(toNums(l));
                const item = l.item_id ? items.find((i) => i.id === l.item_id) : null;
                const short = type === "sale" && item?.track_stock && Number(l.qty) > item.stock_qty;
                return (
                  <tr key={l.key} className="border-t border-slate-100 align-top">
                    <td className="px-3 py-2.5 text-slate-400">{idx + 1}</td>
                    <td className="px-2 py-1.5">
                      <Input list="item-names" value={l.name} onChange={(e) => setLineName(l.key, e.target.value)} placeholder="Type or pick an item" />
                      {short && <p className="mt-1 text-xs text-amber-600">Only {num(item!.stock_qty)} {item!.unit} in stock</p>}
                    </td>
                    <td className="px-2 py-1.5"><Input value={l.hsn} onChange={(e) => updateLine(l.key, { hsn: e.target.value })} /></td>
                    <td className="px-2 py-1.5"><Input type="number" min={0} step="any" value={l.qty} onChange={(e) => updateLine(l.key, { qty: e.target.value })} /></td>
                    <td className="px-2 py-1.5"><Input value={l.unit} onChange={(e) => updateLine(l.key, { unit: e.target.value })} /></td>
                    <td className="px-2 py-1.5"><Input type="number" min={0} step="0.01" value={l.rate} onChange={(e) => updateLine(l.key, { rate: e.target.value })} /></td>
                    <td className="px-2 py-1.5"><Input type="number" min={0} max={100} step="0.01" value={l.discount_pct} onChange={(e) => updateLine(l.key, { discount_pct: e.target.value })} /></td>
                    <td className="px-2 py-1.5">
                      <select className="w-full rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm" value={l.tax_rate} onChange={(e) => updateLine(l.key, { tax_rate: e.target.value })}>
                        {GST_RATES.map((r) => <option key={r} value={r}>{r}%</option>)}
                      </select>
                    </td>
                    <td className="px-2 py-2.5 text-right tabular-nums">
                      {inr(c.amount)}
                      {c.tax > 0 && <p className="text-xs text-slate-400">incl. {inr(c.tax)} tax</p>}
                    </td>
                    <td className="py-1.5 pr-2">
                      <button className="rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-30" disabled={lines.length === 1} onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))} aria-label="Remove line">
                        <Trash2 className="size-4" />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="border-t border-slate-100 p-3">
          <Button variant="ghost" size="sm" onClick={() => setLines((ls) => [...ls, blankLine()])}><Plus className="size-4" /> Add row</Button>
        </div>
      </Card>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card className="space-y-4 p-5">
          <Field label="Notes (printed on the invoice)">
            <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Thank you for your business!" />
          </Field>
          {!existing && doc.settles && (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={type === "sale" ? "Amount received now (₹)" : "Amount paid now (₹)"} hint={type === "sale" && !partyId ? "Cash sales are marked fully paid" : undefined}>
                <div className="flex gap-2">
                  <Input type="number" min={0} step="0.01" value={received} onChange={(e) => setReceived(e.target.value)} placeholder="0" disabled={type === "sale" && !partyId} />
                  <Button variant="secondary" size="sm" onClick={() => setReceived(String(totals.total))} disabled={type === "sale" && !partyId}>Full</Button>
                </div>
              </Field>
              <Field label="Payment mode">
                <Select value={mode} onChange={(e) => setMode(e.target.value as PaymentMode)}>
                  {MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                </Select>
              </Field>
              <Field label={type === "sale" ? "Received in" : "Paid from"} className="sm:col-span-2">
                <MoneyAccountSelect value={moneyAccount} onChange={setMoneyAccount} mode={mode} />
              </Field>
            </div>
          )}
        </Card>

        <Card className="p-5">
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between"><dt className="text-slate-500">Taxable amount</dt><dd className="tabular-nums">{inr(totals.subtotal)}</dd></div>
            {totals.discount > 0 && <div className="flex justify-between"><dt className="text-slate-500">Discount given</dt><dd className="tabular-nums">−{inr(totals.discount)}</dd></div>}
            {interstate ? (
              <div className="flex justify-between"><dt className="text-slate-500">IGST</dt><dd className="tabular-nums">{inr(totals.igst)}</dd></div>
            ) : (
              <>
                <div className="flex justify-between"><dt className="text-slate-500">CGST</dt><dd className="tabular-nums">{inr(totals.cgst)}</dd></div>
                <div className="flex justify-between"><dt className="text-slate-500">SGST</dt><dd className="tabular-nums">{inr(totals.sgst)}</dd></div>
              </>
            )}
            <div className="flex justify-between"><dt className="text-slate-500">Round off</dt><dd className="tabular-nums">{inr(totals.roundOff)}</dd></div>
            <div className="flex justify-between border-t border-slate-200 pt-3 text-lg font-semibold text-slate-900"><dt>Total</dt><dd className="tabular-nums">{inr(totals.total)}</dd></div>
            {!existing && Number(received) > 0 && (
              <div className="flex justify-between text-slate-500"><dt>Balance</dt><dd className="tabular-nums">{inr(totals.total - Number(received))}</dd></div>
            )}
          </dl>
          <div className="mt-5 space-y-3">
            <ErrorNote message={error} />
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => navigate(-1)}>Cancel</Button>
              <Button onClick={save} loading={saving}>{existing ? "Save changes" : `Save ${doc.one.toLowerCase()}`}</Button>
            </div>
          </div>
        </Card>
      </div>

      <PartyModal
        open={addingParty}
        initial={partyInitial}
        onClose={() => { setAddingParty(false); setPartyInitial(undefined); }}
        defaultType={type === "purchase" ? "supplier" : "customer"}
        onSaved={(p) => {
          setParties((ps) => [...ps, p].sort((a, b) => a.name.localeCompare(b.name)));
          setPartyId(String(p.id));
          setPos(p.state || business?.state || "");
        }}
      />
    </>
  );
}

/** Shown after a bill is scanned: what to check, and the bill itself beside the form. */
function ScanReview({ scanned, formTotal, hasParty, onAddSupplier, onClose }: {
  scanned: Scanned; formTotal: number; hasParty: boolean; onAddSupplier: () => void; onClose: () => void;
}) {
  const d = scanned.draft;
  const matches = d.bill_total == null || Math.abs(d.bill_total - formTotal) <= 1;
  return (
    <Card className="mb-5 grid gap-5 p-5 lg:grid-cols-[1fr_280px]">
      <div className="space-y-3 text-sm">
        <div className="flex items-start justify-between gap-3">
          <p className="font-medium text-slate-900">Filled in from the scanned bill. Check each line against the bill, then save (Ctrl+Enter).</p>
          <button type="button" onClick={onClose} className="text-xs text-slate-400 hover:text-slate-700">Hide</button>
        </div>
        {!hasParty && d.supplier.name && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg bg-brand-50 px-3 py-2 text-brand-900">
            <span>New supplier on the bill: <b>{d.supplier.name}</b>{d.supplier.gstin ? ` (${d.supplier.gstin})` : ""}</span>
            <Button size="sm" onClick={onAddSupplier}><UserPlus className="size-3.5" /> Add supplier</Button>
          </div>
        )}
        {d.bill_total != null && (
          <p className={matches ? "flex items-center gap-1.5 text-emerald-700" : "flex items-center gap-1.5 font-medium text-red-600"}>
            {matches ? <CheckCircle2 className="size-4" /> : <AlertTriangle className="size-4" />}
            Bill total {inr(d.bill_total)} · this form {inr(formTotal)}
          </p>
        )}
        {d.warnings.length > 0 && (
          <ul className="space-y-1 rounded-lg bg-amber-50 px-3 py-2 text-amber-900">
            {d.warnings.map((w) => <li key={w} className="flex gap-1.5"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{w}</li>)}
          </ul>
        )}
        {d.duplicate && <Link to={`/app/invoices/${d.duplicate.id}`} className="inline-block text-brand-700 hover:underline">Open the bill already saved ({d.duplicate.number})</Link>}
      </div>
      <a href={scanned.preview} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-lg border border-slate-200 bg-slate-50" title="Open full size">
        {scanned.isPdf
          ? <span className="flex h-40 flex-col items-center justify-center gap-1 text-slate-500"><FileText className="size-8" /> Open the PDF</span>
          : <img src={scanned.preview} alt="Scanned bill" className="max-h-72 w-full object-contain" />}
      </a>
    </Card>
  );
}
