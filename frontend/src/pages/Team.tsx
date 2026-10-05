import { Check, Copy, Trash2, UserPlus, Users } from "lucide-react";
import { useState } from "react";
import { Button, Card, Empty, ErrorNote, Field, Input, Modal, PageHeader, Select, Spinner, Table } from "../components/ui";
import { api } from "../lib/api";
import { useFetch } from "../lib/hooks";
import { usePageAction } from "../lib/shortcuts";

interface Member { id: number; user_id: number; name: string; email: string; role: string; role_label: string; is_you: boolean }

export const ROLES = [
  { value: "accountant", label: "Accountant", text: "Everything except team and business settings. Can delete entries." },
  { value: "staff", label: "Billing staff", text: "Sales, purchases, parties, items, payments and expenses. Can't delete or see financial reports." },
  { value: "ca", label: "Chartered Accountant", text: "Reads everything, posts journal entries, reconciles the bank, handles GST and locks filed periods." },
];

function AddMember({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const [form, setForm] = useState({ name: "", email: "", role: "staff", password: "" });
  const [temp, setTemp] = useState<{ email: string; password: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const close = () => {
    setForm({ name: "", email: "", role: "staff", password: "" });
    setTemp(null);
    setError(null);
    onClose();
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const res = await api<{ member: Member; temporary_password: string | null }>("/team", { body: { ...form, password: form.password || null } });
      onAdded();
      if (res.temporary_password) setTemp({ email: res.member.email, password: res.temporary_password });
      else close();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  if (temp) {
    return (
      <Modal open={open} onClose={close} title="Member added" footer={<Button onClick={close}>Done</Button>}>
        <p className="text-sm text-slate-600">Share these login details privately. The password is shown only once; they can change it in Settings.</p>
        <div className="mt-4 space-y-1 rounded-lg bg-slate-50 p-4 font-mono text-sm">
          <p>Email: {temp.email}</p>
          <p>Password: {temp.password}</p>
        </div>
        <Button variant="secondary" size="sm" className="mt-3" onClick={() => { navigator.clipboard?.writeText(`Email: ${temp.email}\nPassword: ${temp.password}`); setCopied(true); }}>
          {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />} {copied ? "Copied" : "Copy"}
        </Button>
      </Modal>
    );
  }

  return (
    <Modal open={open} onClose={close} title="Add team member"
      footer={<><Button variant="secondary" onClick={close}>Cancel</Button><Button onClick={save} loading={saving} disabled={!form.name.trim() || !form.email.trim()}>Add member</Button></>}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name *"><Input autoFocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Email *"><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        </div>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-xs font-medium text-slate-600">Role</legend>
          {ROLES.map((r) => (
            <label key={r.value} className={`flex cursor-pointer gap-3 rounded-lg border p-3 ${form.role === r.value ? "border-brand-500 bg-brand-50" : "border-slate-200"}`}>
              <input type="radio" name="role" className="mt-0.5 accent-brand-700" checked={form.role === r.value} onChange={() => setForm({ ...form, role: r.value })} />
              <span><span className="block text-sm font-medium text-slate-900">{r.label}</span><span className="text-xs text-slate-500">{r.text}</span></span>
            </label>
          ))}
        </fieldset>
        <Field label="Password (optional)" hint="Leave empty to generate one. If they already use Bahi, e.g. a CA with other clients, their existing login keeps working.">
          <Input type="text" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" />
        </Field>
        <button type="submit" hidden />
        <ErrorNote message={error} />
      </form>
    </Modal>
  );
}

export default function Team() {
  const [adding, setAdding] = useState(false);
  usePageAction("create", () => setAdding(true));
  const [error, setError] = useState<string | null>(null);
  const { data, error: loadError, loading, reload } = useFetch(() => api<Member[]>("/team"));

  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <>
      <PageHeader title="Team" subtitle="Who can use this business, and what they can do" actions={<Button onClick={() => setAdding(true)}><UserPlus className="size-4" /> Add member</Button>} />
      <ErrorNote message={error} />
      <Card>
        {loading && !data ? <Spinner /> : loadError ? <div className="p-4"><ErrorNote message={loadError} /></div> : !data?.length ? <Empty icon={<Users className="size-6" />} title="No members" /> : (
          <Table>
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th /></tr></thead>
            <tbody>
              {data.map((m) => (
                <tr key={m.id}>
                  <td className="font-medium text-slate-900">{m.name}{m.is_you && <span className="ml-2 text-xs font-normal text-slate-400">(you)</span>}</td>
                  <td className="text-slate-500">{m.email}</td>
                  <td>
                    {m.role === "owner" ? <span className="text-slate-700">Owner</span> : (
                      <Select className="w-auto" value={m.role} onChange={(e) => run(() => api(`/team/${m.id}`, { method: "PUT", body: { role: e.target.value } }))}>
                        {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                      </Select>
                    )}
                  </td>
                  <td className="text-right">
                    {m.role !== "owner" && (
                      <button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label="Remove"
                        onClick={() => confirm(`Remove ${m.name}? They lose access immediately.`) && run(() => api(`/team/${m.id}`, { method: "DELETE" }))}>
                        <Trash2 className="size-4" />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <div className="mt-5 grid gap-4 md:grid-cols-3">
        {ROLES.map((r) => (
          <Card key={r.value} className="p-4">
            <p className="font-medium text-slate-900">{r.label}</p>
            <p className="mt-1 text-sm text-slate-500">{r.text}</p>
          </Card>
        ))}
      </div>
      <AddMember open={adding} onClose={() => setAdding(false)} onAdded={reload} />
    </>
  );
}
