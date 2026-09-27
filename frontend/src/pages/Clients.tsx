import { Briefcase, Check, Copy, Lock, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Badge, Button, Card, Empty, ErrorNote, Field, Input, Modal, PageHeader, Select, Spinner, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, inr } from "../lib/format";
import { useGstinLookup } from "../lib/gstin";
import { useFetch } from "../lib/hooks";
import { matchesSearch } from "../lib/search";
import { STATES, stateFromGstin } from "../lib/states";

interface Figures { receivable: number; payable: number; overdue: number; cash_bank: number; bank_to_review: number; gstr1_docs: number; gstr2b_uploaded: boolean }
interface Client {
  id: number; name: string; gstin: string | null; state: string | null; role: string; role_label: string;
  lock_date: string | null; last_activity: string | null; members: number; figures: Figures | null;
}

const EMPTY = { business_name: "", owner_name: "", owner_email: "", gstin: "", state: "", phone: "", my_role: "ca" };

function AddClient({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const [form, setForm] = useState(EMPTY);
  const [made, setMade] = useState<{ email: string; password: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const close = () => { setForm(EMPTY); setMade(null); setCopied(false); setError(null); onClose(); };
  const lookup = useGstinLookup(form.gstin, open && !made);
  const info = lookup.status === "done" ? lookup.info : null;
  useEffect(() => {
    // Fill from the GST record without overwriting anything already typed.
    if (info) setForm((f) => ({ ...f, business_name: f.business_name || info.trade_name || info.legal_name || "", state: f.state || info.state || "" }));
  }, [info]);
  const setGstin = (value: string) => {
    const gstin = value.toUpperCase();
    setForm((f) => ({ ...f, gstin, state: stateFromGstin(gstin) ?? f.state }));
  };
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const res = await api<{ owner_email: string; temporary_password: string }>("/clients", {
        body: { ...form, gstin: form.gstin || null, state: form.state || null, phone: form.phone || null },
      });
      setMade({ email: res.owner_email, password: res.temporary_password });
      onAdded();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  if (made) {
    return (
      <Modal open={open} onClose={close} title="Client added" footer={<Button onClick={close}>Done</Button>}>
        <p className="text-sm text-slate-600">
          The client owns this business; you're on their team. Send them these login details privately. The password is shown only once and they should change it in Settings.
        </p>
        <div className="mt-4 space-y-1 rounded-lg bg-slate-50 p-4 font-mono text-sm">
          <p>Email: {made.email}</p>
          <p>Password: {made.password}</p>
        </div>
        <Button variant="secondary" size="sm" className="mt-3" onClick={() => { navigator.clipboard?.writeText(`Email: ${made.email}\nPassword: ${made.password}`); setCopied(true); }}>
          {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />} {copied ? "Copied" : "Copy"}
        </Button>
      </Modal>
    );
  }

  return (
    <Modal open={open} onClose={close} title="Add a client"
      footer={<><Button variant="secondary" onClick={close}>Cancel</Button>
        <Button onClick={save} loading={saving} disabled={!form.business_name.trim() || !form.owner_name.trim() || !form.owner_email.trim()}>Add client</Button></>}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <p className="text-sm text-slate-500">For a client who isn't on Bahi yet. If they already use Bahi, ask them to add you from <b>Team</b> instead.</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="GSTIN" hint={lookup.status === "invalid" ? "Check the GSTIN" : lookup.status === "loading" ? "Looking up…" : "Fills the name and state"}><Input value={form.gstin} maxLength={15} onChange={(e) => setGstin(e.target.value)} /></Field>
          <Field label="Business name *"><Input value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} /></Field>
          <Field label="Owner's name *"><Input value={form.owner_name} onChange={(e) => setForm({ ...form, owner_name: e.target.value })} /></Field>
          <Field label="Owner's email *" hint="Their login"><Input type="email" value={form.owner_email} onChange={(e) => setForm({ ...form, owner_email: e.target.value })} /></Field>
          <Field label="State">
            <Select value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })}>
              <option value="">—</option>
              {STATES.map((s) => <option key={s}>{s}</option>)}
            </Select>
          </Field>
          <Field label="Phone"><Input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
          <Field label="Your role there">
            <Select value={form.my_role} onChange={(e) => setForm({ ...form, my_role: e.target.value })}>
              <option value="ca">Chartered Accountant</option>
              <option value="accountant">Accountant (keeps their books)</option>
            </Select>
          </Field>
        </div>
        <button type="submit" hidden />
        <ErrorNote message={error} />
      </form>
    </Modal>
  );
}

export default function Clients() {
  const { business, switchBusiness } = useAuth();
  const navigate = useNavigate();
  const [adding, setAdding] = useState(false);
  const [search, setSearch] = useState("");
  const { data, error, loading, reload } = useFetch(() => api<{ clients: Client[]; last_month: string }>("/clients"));
  const rows = (data?.clients ?? []).filter((c) => matchesSearch(search, c.name, c.gstin, c.state, c.role_label));
  const withFigures = rows.filter((c) => c.figures);
  const total = (k: keyof Figures) => withFigures.reduce((s, c) => s + Number(c.figures![k]), 0);

  const open = async (c: Client, to = "/app") => {
    if (c.id !== business?.id) await switchBusiness(c.id);
    navigate(to);
  };

  return (
    <>
      <PageHeader title="Clients" subtitle="Every business you work on, with what needs attention"
        actions={<Button onClick={() => setAdding(true)}><Plus className="size-4" /> Add client</Button>} />
      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 p-4">
          <Input className="w-64" placeholder="Search name, GSTIN, state" value={search} onChange={(e) => setSearch(e.target.value)} />
          {!!withFigures.length && (
            <span className="text-sm text-slate-500">
              {rows.length} clients · receivable {inr(total("receivable"))} · overdue <span className="text-red-600">{inr(total("overdue"))}</span> · {total("bank_to_review")} bank lines to review
            </span>
          )}
        </div>
        {loading && !data ? <Spinner /> : error ? <div className="p-4"><ErrorNote message={error} /></div> : !rows.length ? (
          <Empty icon={<Briefcase className="size-6" />} title="No clients yet">Add a client, or ask one to add you from their Team page.</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <th>Client</th><th>Your role</th><th className="text-right">Receivable</th><th className="text-right">Overdue</th>
                <th className="text-right">Payable</th><th className="text-right">Cash &amp; bank</th><th>Bank</th><th>GST {data?.last_month}</th><th>Books locked to</th><th>Last entry</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => {
                const f = c.figures;
                return (
                  <tr key={c.id} className="cursor-pointer hover:bg-slate-50" onClick={() => open(c)}>
                    <td>
                      <span className="font-medium text-slate-900">{c.name}</span>
                      {c.id === business?.id && <span className="ml-2 text-xs text-brand-700">(open)</span>}
                      <span className="block text-xs text-slate-400">{c.gstin ?? "No GSTIN"}{c.state ? ` · ${c.state.replace(/^\d+-/, "")}` : ""}</span>
                    </td>
                    <td className="text-slate-600">{c.role_label}</td>
                    {f ? (
                      <>
                        <td className="text-right">{inr(f.receivable)}</td>
                        <td className={`text-right ${f.overdue > 0 ? "font-medium text-red-600" : "text-slate-400"}`}>{inr(f.overdue)}</td>
                        <td className="text-right">{inr(f.payable)}</td>
                        <td className="text-right">{inr(f.cash_bank)}</td>
                        <td onClick={(e) => { e.stopPropagation(); open(c, "/app/banking"); }}>
                          {f.bank_to_review ? <Badge tone="partial">{f.bank_to_review} to review</Badge> : <Badge tone="paid">Clear</Badge>}
                        </td>
                        <td onClick={(e) => { e.stopPropagation(); open(c, "/app/gst"); }}>
                          <span className="text-xs text-slate-600">{f.gstr1_docs} docs · </span>
                          {f.gstr2b_uploaded ? <Badge tone="paid">2B in</Badge> : <Badge tone="unpaid">No 2B</Badge>}
                        </td>
                      </>
                    ) : <td colSpan={6} className="text-xs text-slate-400">Figures hidden for your role</td>}
                    <td className="text-slate-600">{c.lock_date ? <span className="inline-flex items-center gap-1"><Lock className="size-3" /> {fmtDate(c.lock_date)}</span> : "—"}</td>
                    <td className="text-slate-500">{c.last_activity ? fmtDate(c.last_activity) : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        )}
      </Card>
      <AddClient open={adding} onClose={() => setAdding(false)} onAdded={reload} />
    </>
  );
}
