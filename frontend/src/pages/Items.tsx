import { Package, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { ApplyField, BulkPanel, divider, RowCheck, useBulk, useSelection } from "../components/bulk";
import ItemModal from "../components/ItemModal";
import { Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { GST_RATES, UNITS } from "../lib/gst";
import { inr, num } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Item } from "../lib/types";
import { usePageAction } from "../lib/shortcuts";

export default function Items() {
  const [q, setQ] = useState("");
  const [editing, setEditing] = useState<Item | null | undefined>(undefined);
  usePageAction("create", () => setEditing(null));
  const [error, setError] = useState<string | null>(null);
  const { data, error: loadError, loading, reload } = useFetch(() => api<Item[]>("/items"));
  const { can } = useAuth();
  const sel = useSelection();
  const bulk = useBulk(sel, reload);
  const [bulkRate, setBulkRate] = useState("");
  const [bulkUnit, setBulkUnit] = useState("");

  const rows = useMemo(() => {
    const needle = q.toLowerCase();
    return (data ?? []).filter((i) => !needle || [i.name, i.code, i.hsn].some((v) => v?.toLowerCase().includes(needle)));
  }, [data, q]);

  const stockValue = (data ?? []).reduce((s, i) => s + (i.track_stock ? Math.max(i.stock_qty, 0) * i.purchase_price : 0), 0);
  const lowCount = (data ?? []).filter((i) => i.track_stock && i.stock_qty <= i.low_stock_alert).length;

  const remove = async (item: Item) => {
    if (!confirm(`Delete ${item.name}? Past invoices keep their copy of it.`)) return;
    try {
      await api(`/items/${item.id}`, { method: "DELETE" });
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <>
      <PageHeader title="Items" subtitle="Products and services you sell or buy" actions={<Button onClick={() => setEditing(null)}><Plus className="size-4" /> Add item</Button>} />
      <div className="mb-5 grid gap-4 sm:grid-cols-3">
        <StatCard label="Items" value={String(data?.length ?? 0)} />
        <StatCard label="Stock value (at purchase price)" value={inr(stockValue)} tone="blue" />
        <StatCard label="Low on stock" value={String(lowCount)} tone={lowCount ? "amber" : "slate"} />
      </div>
      <ErrorNote message={error} />
      <Card>
        <div className="border-b border-slate-200 p-4">
          <div className="relative sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-slate-400" />
            <Input className="pl-9" placeholder="Search name, code, HSN" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        {can("masters", "write") && (
          <BulkPanel sel={sel} bulk={bulk} ids={rows.map((i) => i.id)} filtered={!!q} noun="item">
            <ApplyField label="GST" busy={bulk.busy} disabled={bulkRate === ""} onApply={() => bulk.run("/items/bulk", { action: "update", tax_rate: Number(bulkRate) }, "Updated")}>
              <Select className="w-auto" value={bulkRate} onChange={(e) => setBulkRate(e.target.value)} aria-label="New GST rate">
                <option value="">Choose…</option>{GST_RATES.map((r) => <option key={r} value={r}>{r}%</option>)}
              </Select>
            </ApplyField>
            {divider}
            <ApplyField label="Unit" busy={bulk.busy} disabled={!bulkUnit} onApply={() => bulk.run("/items/bulk", { action: "update", unit: bulkUnit }, "Updated")}>
              <Select className="w-auto" value={bulkUnit} onChange={(e) => setBulkUnit(e.target.value)} aria-label="New unit">
                <option value="">Choose…</option>{UNITS.map((u) => <option key={u}>{u}</option>)}
              </Select>
            </ApplyField>
            {divider}
            <Button size="sm" variant="secondary" disabled={bulk.busy} onClick={() => bulk.run("/items/bulk", { action: "update", track_stock: true }, "Updated")}>Track stock</Button>
            <Button size="sm" variant="secondary" disabled={bulk.busy} onClick={() => bulk.run("/items/bulk", { action: "update", track_stock: false }, "Updated")}>Stop tracking</Button>
            {can("masters", "full") && (
              <>
                {divider}
                <Button size="sm" variant="danger" disabled={bulk.busy}
                  onClick={() => confirm(`Delete ${sel.count} items? Past invoices keep their copy.`) && bulk.run("/items/bulk", { action: "delete" }, "Deleted")}>
                  <Trash2 className="size-3.5" /> Delete
                </Button>
              </>
            )}
          </BulkPanel>
        )}
        {loading && !data ? <Spinner /> : loadError ? <div className="p-4"><ErrorNote message={loadError} /></div> : rows.length === 0 ? (
          <Empty icon={<Package className="size-6" />} title={data?.length ? "No items match" : "No items yet"}>
            {!data?.length && "Add items once and pick them from a list when billing."}
          </Empty>
        ) : (
          <Table>
            <thead><tr>{can("masters", "write") && <th className="w-8" />}<th>Item</th><th>HSN</th><th className="text-right!">Sale price</th><th className="text-right!">Purchase price</th><th className="text-right!">GST</th><th className="text-right!">Stock</th><th /></tr></thead>
            <tbody>
              {rows.map((i) => {
                const low = i.track_stock && i.stock_qty <= i.low_stock_alert;
                return (
                  <tr key={i.id} className="hover:bg-slate-50">
                    {can("masters", "write") && <RowCheck sel={sel} id={i.id} />}
                    <td>
                      <p className="font-medium text-slate-900">{i.name}</p>
                      {i.code && <p className="text-xs text-slate-500">{i.code}</p>}
                    </td>
                    <td className="text-slate-500">{i.hsn || "—"}</td>
                    <td className="text-right tabular-nums">{inr(i.sale_price)}</td>
                    <td className="text-right tabular-nums">{inr(i.purchase_price)}</td>
                    <td className="text-right tabular-nums">{i.tax_rate}%</td>
                    <td className={`text-right tabular-nums ${low ? "font-medium text-red-600" : ""}`}>
                      {i.track_stock ? `${num(i.stock_qty)} ${i.unit}` : <span className="text-slate-400">Service</span>}
                    </td>
                    <td className="whitespace-nowrap text-right">
                      <button className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" onClick={() => setEditing(i)} aria-label="Edit"><Pencil className="size-4" /></button>
                      <button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => remove(i)} aria-label="Delete"><Trash2 className="size-4" /></button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        )}
      </Card>
      <ItemModal open={editing !== undefined} onClose={() => setEditing(undefined)} onSaved={reload} item={editing} />
    </>
  );
}
