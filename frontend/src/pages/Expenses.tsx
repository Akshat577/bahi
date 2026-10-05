import { Pencil, Plus, Receipt, Search, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApplyField, BulkPanel, divider, RowCheck, useBulk, useSelection } from "../components/bulk";
import MoneyAccountSelect from "../components/MoneyAccountSelect";
import { MODES } from "../components/PaymentModal";
import { Button, Card, Empty, ErrorNote, Field, Input, Modal, PageHeader, Select, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { matchesSearch } from "../lib/search";
import { fmtDate, inr, isoDate, monthStart } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Account, Expense, PaymentMode } from "../lib/types";
import { usePageAction } from "../lib/shortcuts";

function ExpenseModal({ open, onClose, onSaved, expense, categories }: { open: boolean; onClose: () => void; onSaved: () => void; expense: Expense | null; categories: string[] }) {
  const [form, setForm] = useState({ category: "", date: isoDate(), amount: "", mode: "cash" as PaymentMode, account_id: "", notes: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setForm(expense
      ? { category: expense.category, date: expense.date, mode: expense.mode, amount: String(expense.amount), account_id: String(expense.account_id ?? ""), notes: expense.notes ?? "" }
      : { category: "", date: isoDate(), amount: "", mode: "cash", account_id: "", notes: "" });
  }, [open, expense]);

  const save = async () => {
    setSaving(true);
    setError(null);
    const body = { ...form, amount: Number(form.amount), account_id: form.account_id ? Number(form.account_id) : null, notes: form.notes || null };
    try {
      await (expense ? api(`/expenses/${expense.id}`, { method: "PUT", body }) : api("/expenses", { body }));
      onSaved();
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title={expense ? "Edit expense" : "Add expense"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save} loading={saving} disabled={!form.category || !(Number(form.amount) > 0)}>Save</Button></>}>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <datalist id="expense-cats">{categories.map((c) => <option key={c} value={c} />)}</datalist>
        <Field label="Category *"><Input autoFocus list="expense-cats" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} /></Field>
        <Field label="Amount (₹) *"><Input type="number" min={0} step="0.01" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></Field>
        <Field label="Date"><Input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} /></Field>
        <Field label="Paid via">
          <Select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value as PaymentMode })}>
            {MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </Select>
        </Field>
        <Field label="Paid from" className="sm:col-span-2">
          <MoneyAccountSelect key={`${open}-${expense?.id}`} value={form.account_id} onChange={(id) => setForm((f) => ({ ...f, account_id: id }))} mode={form.mode} />
        </Field>
        <Field label="Notes" className="sm:col-span-2"><Input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
        <button type="submit" hidden />
        <div className="sm:col-span-2"><ErrorNote message={error} /></div>
      </form>
    </Modal>
  );
}

export default function Expenses() {
  const [from, setFrom] = useState(monthStart());
  const [to, setTo] = useState(isoDate());
  const [editing, setEditing] = useState<Expense | null | undefined>(undefined);
  usePageAction("create", () => setEditing(null));
  // Ctrl+E (new expense) arrives here with ?new=1.
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    if (params.get("new")) {
      setEditing(null);
      setParams({}, { replace: true });
    }
  }, [params, setParams]);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const { data, error: loadError, loading, reload } = useFetch(() => api<Expense[]>("/expenses", { query: { date_from: from, date_to: to } }), [from, to]);
  const cats = useFetch(() => api<string[]>("/expenses/categories"), [data]);

  const rows = (data ?? []).filter((e) => matchesSearch(q, e.category, e.notes, e.account_name, e.amount));
  const total = rows.reduce((s, e) => s + e.amount, 0);
  const sel = useSelection();
  const bulk = useBulk(sel, reload);
  const { can } = useAuth();
  const money = useFetch(() => api<Account[]>("/accounts", { query: { kind: "cash_bank" } }));
  const [bulkCat, setBulkCat] = useState("");
  const [bulkAccount, setBulkAccount] = useState("");
  const byCat = Object.entries(rows.reduce<Record<string, number>>((m, e) => ({ ...m, [e.category]: (m[e.category] ?? 0) + e.amount }), {})).sort((a, b) => b[1] - a[1]);

  const remove = async (e: Expense) => {
    if (!confirm(`Delete this ${e.category} expense?`)) return;
    try {
      await api(`/expenses/${e.id}`, { method: "DELETE" });
      reload();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <>
      <PageHeader title="Expenses" actions={<Button onClick={() => setEditing(null)}><Plus className="size-4" /> Add expense</Button>} />
      <div className="mb-5 grid gap-4 sm:grid-cols-3">
        <StatCard label="Total in period" value={inr(total)} tone="red" sub={`${rows.length} expenses`} />
        <Card className="p-4 sm:col-span-2">
          <p className="text-sm text-slate-500">By category</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {byCat.length === 0 && <span className="text-sm text-slate-400">Nothing yet</span>}
            {byCat.map(([c, v]) => <span key={c} className="rounded-full bg-slate-100 px-3 py-1 text-sm">{c}: <span className="font-medium tabular-nums">{inr(v)}</span></span>)}
          </div>
        </Card>
      </div>
      <ErrorNote message={error} />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-4 text-sm text-slate-500">
          <div className="relative mr-2 min-w-0 flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-slate-400" />
            <Input className="pl-9" placeholder="Search category, notes, account or amount" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
          </div>
          <Input type="date" className="w-auto" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From date" /> to
          <Input type="date" className="w-auto" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To date" />
        </div>
        {can("expenses", "write") && (
          <BulkPanel sel={sel} bulk={bulk} ids={rows.map((e) => e.id)} filtered={!!q} noun="expense">
            <ApplyField label="Category" busy={bulk.busy} disabled={!bulkCat.trim()} onApply={() => bulk.run("/expenses/bulk", { action: "update", category: bulkCat.trim() }, "Moved")}>
              <Input className="w-44" list="bulk-cats" value={bulkCat} onChange={(e) => setBulkCat(e.target.value)} placeholder="e.g. Courier Charges" aria-label="New category" />
              <datalist id="bulk-cats">{cats.data?.map((c) => <option key={c} value={c} />)}</datalist>
            </ApplyField>
            {divider}
            <ApplyField label="Paid from" busy={bulk.busy} disabled={!bulkAccount} onApply={() => bulk.run("/expenses/bulk", { action: "update", account_id: Number(bulkAccount) }, "Moved")}>
              <Select className="w-auto" value={bulkAccount} onChange={(e) => setBulkAccount(e.target.value)} aria-label="New paid-from account">
                <option value="">Choose…</option>{money.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </Select>
            </ApplyField>
            {can("expenses", "full") && (
              <>
                {divider}
                <Button size="sm" variant="danger" disabled={bulk.busy} onClick={() => confirm(`Delete ${sel.count} expenses?`) && bulk.run("/expenses/bulk", { action: "delete" }, "Deleted")}>
                  <Trash2 className="size-3.5" /> Delete
                </Button>
              </>
            )}
          </BulkPanel>
        )}
        {loading && !data ? <Spinner /> : loadError ? <div className="p-4"><ErrorNote message={loadError} /></div> : rows.length === 0 ? (
          <Empty icon={<Receipt className="size-6" />} title={q ? "No expenses match your search" : "No expenses in this period"} />
        ) : (
          <Table>
            <thead><tr>{can("expenses", "write") && <th className="w-8" />}<th>Date</th><th>Category</th><th>Paid from</th><th>Notes</th><th className="text-right!">Amount</th><th /></tr></thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id} className="hover:bg-slate-50">
                  {can("expenses", "write") && <RowCheck sel={sel} id={e.id} />}
                  <td className="whitespace-nowrap text-slate-500">{fmtDate(e.date)}</td>
                  <td className="font-medium text-slate-900">{e.category}</td>
                  <td>{e.account_name ?? "—"} <span className="text-xs capitalize text-slate-400">{e.mode}</span></td>
                  <td className="text-slate-500">{e.notes || "—"}</td>
                  <td className="text-right font-medium tabular-nums">{inr(e.amount)}</td>
                  <td className="whitespace-nowrap text-right">
                    <button className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" onClick={() => setEditing(e)} aria-label="Edit"><Pencil className="size-4" /></button>
                    <button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => remove(e)} aria-label="Delete"><Trash2 className="size-4" /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <ExpenseModal open={editing !== undefined} onClose={() => setEditing(undefined)} onSaved={reload} expense={editing ?? null} categories={cats.data ?? []} />
    </>
  );
}
