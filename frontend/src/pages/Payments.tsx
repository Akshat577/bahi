import { Plus, Search, Trash2, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BulkPanel, RowCheck, useBulk, useSelection } from "../components/bulk";
import PaymentModal from "../components/PaymentModal";
import { Button, Card, cx, Empty, ErrorNote, Input, PageHeader, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { matchesSearch } from "../lib/search";
import { fmtDate, inr } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Party, Payment } from "../lib/types";
import { usePageAction } from "../lib/shortcuts";

export default function Payments() {
  const [direction, setDirection] = useState<"in" | "out">("in");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [adding, setAdding] = useState(false);
  const [params, setParams] = useSearchParams();
  usePageAction("create", () => setAdding(true));
  // F6 (receipt) and F5 (payment) arrive here with ?new=in or ?new=out.
  useEffect(() => {
    const dir = params.get("new");
    if (dir === "in" || dir === "out") {
      setDirection(dir);
      setAdding(true);
      setParams({}, { replace: true });
    }
  }, [params, setParams]);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const { data, error: loadError, loading, reload } = useFetch(
    () => api<Payment[]>("/payments", { query: { direction, date_from: from, date_to: to } }),
    [direction, from, to],
  );
  const parties = useFetch(() => api<Party[]>("/parties"));

  const remove = async (p: Payment) => {
    if (!confirm(`Remove this ${inr(p.amount)} payment?`)) return;
    try {
      await api(`/payments/${p.id}`, { method: "DELETE" });
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const rows = (data ?? []).filter((p) => matchesSearch(q, p.party_name, p.invoice_number, p.reference, p.account_name, p.mode, p.amount));
  const total = rows.reduce((s, p) => s + p.amount, 0);
  const sel = useSelection();
  const bulk = useBulk(sel, reload);
  const { can } = useAuth();

  return (
    <>
      <PageHeader title="Payments" subtitle="Money received from customers and paid to suppliers" actions={<Button onClick={() => setAdding(true)}><Plus className="size-4" /> {direction === "in" ? "Payment in" : "Payment out"}</Button>} />
      <div className="mb-5 inline-flex rounded-lg border border-slate-200 bg-white p-1">
        {(["in", "out"] as const).map((d) => (
          <button key={d} onClick={() => setDirection(d)} className={cx("rounded-md px-4 py-1.5 text-sm font-medium", direction === d ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-50")}>
            {d === "in" ? "Payment in" : "Payment out"}
          </button>
        ))}
      </div>
      <div className="mb-5 grid gap-4 sm:grid-cols-3">
        <StatCard label={direction === "in" ? "Total received" : "Total paid"} value={inr(total)} tone={direction === "in" ? "green" : "red"} sub={`${rows.length} payments`} />
      </div>
      <ErrorNote message={error} />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-4 text-sm text-slate-500">
          <div className="relative mr-2 min-w-0 flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-slate-400" />
            <Input className="pl-9" placeholder="Search party, invoice, reference or amount" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
          </div>
          <Input type="date" className="w-auto" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From date" /> to
          <Input type="date" className="w-auto" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To date" />
        </div>
        {can("payments", "full") && (
          <BulkPanel sel={sel} bulk={bulk} ids={rows.map((p) => p.id)} filtered={!!q} noun="payment">
            <Button size="sm" variant="danger" disabled={bulk.busy}
              onClick={() => confirm(`Delete ${sel.count} payments? Invoices they paid become unpaid again.`) && bulk.run("/payments/bulk-delete", {}, "Deleted")}>
              <Trash2 className="size-3.5" /> Delete
            </Button>
          </BulkPanel>
        )}
        {loading && !data ? <Spinner /> : loadError ? <div className="p-4"><ErrorNote message={loadError} /></div> : rows.length === 0 ? (
          <Empty icon={<Wallet className="size-6" />} title="No payments yet" />
        ) : (
          <Table>
            <thead><tr>{can("payments", "full") && <th className="w-8" />}<th>Date</th><th>Party</th><th>Against</th><th>Account</th><th>Reference</th><th className="text-right!">Amount</th><th /></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50">
                  {can("payments", "full") && <RowCheck sel={sel} id={p.id} />}
                  <td className="whitespace-nowrap text-slate-500">{fmtDate(p.date)}</td>
                  <td className="font-medium text-slate-900">{p.party_id ? <Link to={`/app/parties/${p.party_id}`} className="hover:underline">{p.party_name}</Link> : p.party_name}</td>
                  <td>{p.invoice_id ? <Link to={`/app/invoices/${p.invoice_id}`} className="text-brand-700 hover:underline">{p.invoice_number}</Link> : <span className="text-slate-400">On account</span>}</td>
                  <td>{p.account_name ?? "—"} <span className="text-xs capitalize text-slate-400">{p.mode}</span></td>
                  <td className="text-slate-500">{p.reference || "—"}</td>
                  <td className="text-right font-medium tabular-nums">{inr(p.amount)}</td>
                  <td className="text-right"><button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => remove(p)} aria-label="Delete"><Trash2 className="size-4" /></button></td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <PaymentModal open={adding} onClose={() => setAdding(false)} onSaved={reload} direction={direction} parties={parties.data ?? []} />
    </>
  );
}
