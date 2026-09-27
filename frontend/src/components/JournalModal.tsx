import { Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { inr, isoDate } from "../lib/format";
import type { Account, AccountType, JournalEntry, Party } from "../lib/types";
import { TYPE_LABEL } from "./AccountModal";
import { Button, cx, ErrorNote, Field, Input, Modal, Select } from "./ui";

interface Row { key: number; account_id: string; party_id: string; debit: string; credit: string }
let nextKey = 1;
const blank = (): Row => ({ key: nextKey++, account_id: "", party_id: "", debit: "", credit: "" });
const r2 = (n: number) => Math.round(n * 100) / 100;

export default function JournalModal({ open, onClose, onSaved, entry, accounts, parties }: {
  open: boolean; onClose: () => void; onSaved: () => void; entry?: JournalEntry | null; accounts: Account[]; parties: Party[];
}) {
  const [date, setDate] = useState(isoDate());
  const [narration, setNarration] = useState("");
  const [rows, setRows] = useState<Row[]>([blank(), blank()]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (entry) {
      setDate(entry.date);
      setNarration(entry.narration ?? "");
      setRows(entry.lines.map((l) => ({
        key: nextKey++, account_id: String(l.account_id), party_id: l.party_id ? String(l.party_id) : "",
        debit: l.debit ? String(l.debit) : "", credit: l.credit ? String(l.credit) : "",
      })));
    } else {
      setDate(isoDate());
      setNarration("");
      setRows([blank(), blank()]);
    }
  }, [open, entry]);

  const byId = useMemo(() => new Map(accounts.map((a) => [String(a.id), a])), [accounts]);
  const grouped = useMemo(() => {
    const g = new Map<AccountType, Account[]>();
    for (const a of accounts) g.set(a.type, [...(g.get(a.type) ?? []), a]);
    return g;
  }, [accounts]);

  const debit = r2(rows.reduce((s, r) => s + (Number(r.debit) || 0), 0));
  const credit = r2(rows.reduce((s, r) => s + (Number(r.credit) || 0), 0));
  const diff = r2(debit - credit);
  const filled = rows.filter((r) => r.account_id && (Number(r.debit) > 0 || Number(r.credit) > 0));
  const needsParty = (r: Row) => ["receivable", "payable"].includes(byId.get(r.account_id)?.subtype ?? "");
  const ready = filled.length >= 2 && debit > 0 && diff === 0 && filled.every((r) => !needsParty(r) || r.party_id);

  const update = (key: number, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  const save = async () => {
    setSaving(true);
    setError(null);
    const body = {
      date, narration: narration || null,
      lines: filled.map((r) => ({
        account_id: Number(r.account_id), party_id: needsParty(r) && r.party_id ? Number(r.party_id) : null,
        debit: Number(r.debit) || 0, credit: Number(r.credit) || 0,
      })),
    };
    try {
      await (entry ? api(`/journals/${entry.id}`, { method: "PUT", body }) : api("/journals", { body }));
      onSaved();
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} wide title={entry ? `Edit ${entry.number}` : "New journal entry"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save} loading={saving} disabled={!ready}>Save entry</Button></>}>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Date"><Input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <Field label="Narration" className="sm:col-span-2">
          <Input value={narration} onChange={(e) => setNarration(e.target.value)} placeholder="e.g. Cash deposited into bank" />
        </Field>
      </div>

      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead className="text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
            <tr><th className="py-2 pr-2">Account</th><th className="w-32 py-2 pr-2">Debit (₹)</th><th className="w-32 py-2 pr-2">Credit (₹)</th><th className="w-8" /></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="align-top">
                <td className="py-1 pr-2">
                  <Select value={r.account_id} onChange={(e) => update(r.key, { account_id: e.target.value, party_id: "" })}>
                    <option value="">Select account</option>
                    {[...grouped.entries()].map(([type, list]) => (
                      <optgroup key={type} label={TYPE_LABEL[type]}>
                        {list.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                      </optgroup>
                    ))}
                  </Select>
                  {needsParty(r) && (
                    <Select className="mt-1.5" value={r.party_id} onChange={(e) => update(r.key, { party_id: e.target.value })}>
                      <option value="">Select party *</option>
                      {parties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </Select>
                  )}
                </td>
                <td className="py-1 pr-2"><Input type="number" min={0} step="0.01" value={r.debit} onChange={(e) => update(r.key, { debit: e.target.value, credit: e.target.value ? "" : r.credit })} /></td>
                <td className="py-1 pr-2"><Input type="number" min={0} step="0.01" value={r.credit} onChange={(e) => update(r.key, { credit: e.target.value, debit: e.target.value ? "" : r.debit })} /></td>
                <td className="py-1">
                  <button className="rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-30" disabled={rows.length <= 2}
                    onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))} aria-label="Remove line"><Trash2 className="size-4" /></button>
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-slate-200 font-semibold">
              <td className="py-2 pr-2">
                <Button variant="ghost" size="sm" onClick={() => setRows((rs) => [...rs, blank()])}><Plus className="size-4" /> Add line</Button>
              </td>
              <td className="py-2 pr-2 tabular-nums">{inr(debit)}</td>
              <td className="py-2 pr-2 tabular-nums">{inr(credit)}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      <p className={cx("mt-2 text-sm", diff === 0 ? "text-emerald-600" : "text-amber-600")}>
        {debit === 0 ? "Enter amounts on at least two lines." : diff === 0 ? "Debits equal credits." : `Out of balance by ${inr(Math.abs(diff))} (${diff > 0 ? "more debit" : "more credit"}).`}
      </p>
      <div className="mt-3"><ErrorNote message={error} /></div>
    </Modal>
  );
}
