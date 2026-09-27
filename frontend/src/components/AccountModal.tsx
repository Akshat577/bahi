import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Account, AccountType } from "../lib/types";
import { Button, ErrorNote, Field, Input, Modal, Select, Textarea } from "./ui";

export const TYPE_LABEL: Record<AccountType, string> = {
  asset: "Assets", liability: "Liabilities", equity: "Capital & equity", income: "Income", expense: "Expenses",
};
const DEBIT_NATURE: AccountType[] = ["asset", "expense"];

type Form = { name: string; type: AccountType; kind: "" | "cash" | "bank"; opening: string; side: "dr" | "cr"; details: string };

export default function AccountModal({ open, onClose, onSaved, account, defaultKind = "" }: {
  open: boolean; onClose: () => void; onSaved: () => void; account?: Account | null; defaultKind?: Form["kind"];
}) {
  const [form, setForm] = useState<Form>({ name: "", type: "asset", kind: "", opening: "", side: "dr", details: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setForm(account
      ? {
          name: account.name, type: account.type, kind: account.subtype === "cash" || account.subtype === "bank" ? account.subtype : "",
          opening: account.opening_balance ? String(Math.abs(account.opening_balance)) : "",
          side: account.opening_balance < 0 || (!account.opening_balance && !DEBIT_NATURE.includes(account.type)) ? "cr" : "dr",
          details: account.details ?? "",
        }
      : { name: "", type: "asset", kind: defaultKind, opening: "", side: "dr", details: "" });
  }, [open, account, defaultKind]);

  const set = (patch: Partial<Form>) => setForm((f) => ({ ...f, ...patch }));
  const system = account?.is_system ?? false;

  const save = async () => {
    setSaving(true);
    setError(null);
    const amount = Number(form.opening) || 0;
    const body = {
      name: form.name, type: form.type, subtype: form.type === "asset" && form.kind ? form.kind : null,
      opening_balance: form.side === "dr" ? amount : -amount, details: form.details || null,
    };
    try {
      await (account ? api(`/accounts/${account.id}`, { method: "PUT", body }) : api("/accounts", { body }));
      onSaved();
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title={account ? `Edit ${account.name}` : "Add account"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save} loading={saving} disabled={!form.name.trim()}>Save</Button></>}>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Account name *" className="sm:col-span-2">
          <Input autoFocus value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder={form.kind === "bank" ? "e.g. HDFC Current A/c" : "e.g. Office Furniture"} />
        </Field>
        <Field label="Group" hint={system ? "System accounts keep their group" : undefined}>
          <Select value={form.type} disabled={system} onChange={(e) => {
            const type = e.target.value as AccountType;
            set({ type, kind: type === "asset" ? form.kind : "", side: DEBIT_NATURE.includes(type) ? "dr" : "cr" });
          }}>
            {(Object.keys(TYPE_LABEL) as AccountType[]).map((t) => <option key={t} value={t}>{TYPE_LABEL[t]}</option>)}
          </Select>
        </Field>
        {form.type === "asset" && (
          <Field label="Kind">
            <Select value={form.kind} disabled={system} onChange={(e) => set({ kind: e.target.value as Form["kind"] })}>
              <option value="">Other asset</option>
              <option value="cash">Cash</option>
              <option value="bank">Bank account</option>
            </Select>
          </Field>
        )}
        {form.type !== "income" && form.type !== "expense" && (
          <Field label="Opening balance" hint="The other side goes to Opening Balance Equity" className="sm:col-span-2">
            <div className="flex gap-2">
              <Input type="number" min={0} step="0.01" value={form.opening} onChange={(e) => set({ opening: e.target.value })} placeholder="0" />
              <Select className="w-24 shrink-0" value={form.side} onChange={(e) => set({ side: e.target.value as Form["side"] })}>
                <option value="dr">Dr</option>
                <option value="cr">Cr</option>
              </Select>
            </div>
          </Field>
        )}
        <Field label={form.kind === "bank" ? "Bank details (A/c no., IFSC, branch)" : "Notes"} className="sm:col-span-2">
          <Textarea rows={2} value={form.details} onChange={(e) => set({ details: e.target.value })} />
        </Field>
        <button type="submit" hidden />
        <div className="sm:col-span-2"><ErrorNote message={error} /></div>
      </form>
    </Modal>
  );
}
