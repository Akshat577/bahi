import { Plus, Search, Trash2, Users } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApplyField, BulkPanel, divider, RowCheck, useBulk, useSelection } from "../components/bulk";
import PartyModal from "../components/PartyModal";
import { Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { STATES } from "../lib/states";
import { inr } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Party } from "../lib/types";
import { usePageAction } from "../lib/shortcuts";

export function BalanceText({ value }: { value: number }) {
  if (Math.abs(value) < 0.005) return <span className="text-slate-400">Settled</span>;
  return (
    <span className={`tabular-nums font-medium ${value > 0 ? "text-emerald-600" : "text-red-600"}`}>
      {inr(Math.abs(value))} <span className="text-xs font-normal">{value > 0 ? "to receive" : "to pay"}</span>
    </span>
  );
}

export default function Parties() {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [adding, setAdding] = useState(false);
  usePageAction("create", () => setAdding(true));
  const { data, error, loading, reload } = useFetch(() => api<Party[]>("/parties"));
  const { can } = useAuth();
  const sel = useSelection();
  const bulk = useBulk(sel, reload);
  const [bulkType, setBulkType] = useState("");
  const [bulkState, setBulkState] = useState("");

  const rows = useMemo(() => {
    const needle = q.toLowerCase();
    return (data ?? []).filter(
      (p) => (!type || p.party_type === type) && (!needle || [p.name, p.phone, p.gstin].some((v) => v?.toLowerCase().includes(needle))),
    );
  }, [data, q, type]);

  const receive = (data ?? []).reduce((s, p) => s + Math.max(p.balance, 0), 0);
  const pay = (data ?? []).reduce((s, p) => s + Math.max(-p.balance, 0), 0);

  return (
    <>
      <PageHeader title="Parties" subtitle="Customers and suppliers" actions={<Button onClick={() => setAdding(true)}><Plus className="size-4" /> Add party</Button>} />
      <div className="mb-5 grid gap-4 sm:grid-cols-2">
        <StatCard label="Total to receive" value={inr(receive)} tone="green" />
        <StatCard label="Total to pay" value={inr(pay)} tone="red" />
      </div>
      <Card>
        <div className="flex flex-wrap gap-3 border-b border-slate-200 p-4">
          <div className="relative min-w-0 flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-slate-400" />
            <Input className="pl-9" placeholder="Search name, phone, GSTIN" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select className="w-auto" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All parties</option>
            <option value="customer">Customers</option>
            <option value="supplier">Suppliers</option>
          </Select>
        </div>
        {can("masters", "write") && (
          <BulkPanel sel={sel} bulk={bulk} ids={rows.map((p) => p.id)} filtered={!!(q || type)} noun="party">
            <ApplyField label="Type" busy={bulk.busy} disabled={!bulkType} onApply={() => bulk.run("/parties/bulk", { action: "update", party_type: bulkType }, "Updated")}>
              <Select className="w-auto" value={bulkType} onChange={(e) => setBulkType(e.target.value)} aria-label="New type">
                <option value="">Choose…</option><option value="customer">Customer</option><option value="supplier">Supplier</option>
              </Select>
            </ApplyField>
            {divider}
            <ApplyField label="State" busy={bulk.busy} disabled={!bulkState} onApply={() => bulk.run("/parties/bulk", { action: "update", state: bulkState }, "Updated")}>
              <Select className="w-auto max-w-48" value={bulkState} onChange={(e) => setBulkState(e.target.value)} aria-label="New state">
                <option value="">Choose…</option>{STATES.map((s) => <option key={s} value={s}>{s}</option>)}
              </Select>
            </ApplyField>
            {can("masters", "full") && (
              <>
                {divider}
                <Button size="sm" variant="danger" disabled={bulk.busy}
                  onClick={() => confirm(`Delete ${sel.count} parties? Parties with transactions are skipped.`) && bulk.run("/parties/bulk", { action: "delete" }, "Deleted")}>
                  <Trash2 className="size-3.5" /> Delete
                </Button>
              </>
            )}
          </BulkPanel>
        )}
        {loading && !data ? <Spinner /> : error ? <div className="p-4"><ErrorNote message={error} /></div> : rows.length === 0 ? (
          <Empty icon={<Users className="size-6" />} title={data?.length ? "No parties match" : "No parties yet"}>
            {!data?.length && "Add your customers and suppliers to start billing them."}
          </Empty>
        ) : (
          <Table>
            <thead><tr>{can("masters", "write") && <th className="w-8" />}<th>Name</th><th>Type</th><th>Phone</th><th>GSTIN</th><th className="text-right!">Balance</th></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/app/parties/${p.id}`)}>
                  {can("masters", "write") && <RowCheck sel={sel} id={p.id} />}
                  <td className="font-medium text-slate-900">{p.name}</td>
                  <td className="capitalize text-slate-500">{p.party_type}</td>
                  <td className="text-slate-500">{p.phone || "—"}</td>
                  <td className="font-mono text-xs text-slate-500">{p.gstin || "—"}</td>
                  <td className="text-right"><BalanceText value={p.balance} /></td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <PartyModal open={adding} onClose={() => setAdding(false)} onSaved={reload} />
    </>
  );
}
