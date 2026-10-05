import { CheckCircle2, KeyRound, Lock, Palette } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Textarea } from "../components/ui";
import { api, setToken } from "../lib/api";
import { useAuth } from "../lib/auth";
import GstinDetails from "../components/GstinDetails";
import { fmtDate } from "../lib/format";
import { addressOf, useGstinLookup } from "../lib/gstin";
import { stateFromGstin, STATES } from "../lib/states";
import type { Business } from "../lib/types";

type Form = Pick<Business, "name" | "sale_prefix" | "estimate_prefix" | "purchase_prefix" | "credit_note_prefix" | "debit_note_prefix"> & Record<"gstin" | "phone" | "email" | "address" | "state" | "bank_details" | "terms", string>;

export default function SettingsPage() {
  const { business, refresh, can, me } = useAuth();
  const editable = can("settings", "write");
  const [params] = useSearchParams();
  const [form, setForm] = useState<Form | null>(null);
  // Only look up a GSTIN that differs from the saved one, so opening Settings doesn't spend a lookup.
  const lookup = useGstinLookup(form?.gstin ?? "", editable && !!form?.gstin && form.gstin !== business?.gstin);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!business) return;
    setForm({
      name: business.name, gstin: business.gstin ?? "", phone: business.phone ?? "", email: business.email ?? "",
      address: business.address ?? "", state: business.state ?? "", bank_details: business.bank_details ?? "", terms: business.terms ?? "",
      sale_prefix: business.sale_prefix, estimate_prefix: business.estimate_prefix, purchase_prefix: business.purchase_prefix,
      credit_note_prefix: business.credit_note_prefix, debit_note_prefix: business.debit_note_prefix,
    });
  }, [business]);

  if (!form) return null;
  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
    setSaved(false);
    setForm({ ...form, [k]: e.target.value });
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    const nullable = (v: string) => v.trim() || null;
    try {
      await api("/business", {
        method: "PUT",
        body: {
          ...form, gstin: nullable(form.gstin.toUpperCase()), phone: nullable(form.phone), email: nullable(form.email),
          address: nullable(form.address), state: nullable(form.state), bank_details: nullable(form.bank_details), terms: nullable(form.terms),
        },
      });
      await refresh();
      setSaved(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader title="Business settings" subtitle="These details are printed on your invoices." />
      {params.get("welcome") && (
        <div className="mb-5 rounded-xl border border-brand-200 bg-brand-50 px-4 py-3 text-sm text-brand-900">
          Welcome to Bahi! Add your GSTIN and state first. The state decides whether invoices use CGST + SGST or IGST.
        </div>
      )}
      {!editable && <p className="mb-4 rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">Only the owner can change business settings.</p>}
      <form onSubmit={(e) => { e.preventDefault(); save(); }} className="space-y-5">
        <fieldset disabled={!editable} className="space-y-5">
        <Card className="grid gap-4 p-5 sm:grid-cols-2">
          <h2 className="font-semibold text-slate-900 sm:col-span-2">Business profile</h2>
          <Field label="Business name *" className="sm:col-span-2"><Input required value={form.name} onChange={set("name")} /></Field>
          <Field label="GSTIN" hint="Leave empty if you're not GST-registered">
            <Input value={form.gstin} maxLength={15} className="font-mono uppercase" onChange={(e) => { setSaved(false); const gstin = e.target.value.toUpperCase().replace(/\s/g, ""); setForm({ ...form, gstin, state: stateFromGstin(gstin) ?? form.state }); }} />
            <GstinDetails lookup={lookup} />
            {lookup.status === "done" && lookup.info.source === "gst" && (
              <Button type="button" size="sm" variant="secondary" className="mt-2" onClick={() => {
                const i = lookup.info;
                setSaved(false);
                setForm({ ...form, name: i.trade_name || i.legal_name || form.name, address: addressOf(i) || form.address, state: i.state ?? form.state });
              }}>Use these details</Button>
            )}
          </Field>
          <Field label="State *">
            <Select value={form.state} onChange={set("state")}>
              <option value="">Select state</option>
              {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </Field>
          <Field label="Phone"><Input value={form.phone} onChange={set("phone")} /></Field>
          <Field label="Email"><Input type="email" value={form.email} onChange={set("email")} /></Field>
          <Field label="Address" className="sm:col-span-2"><Textarea rows={2} value={form.address} onChange={set("address")} /></Field>
        </Card>

        <Card className="grid gap-4 p-5 sm:grid-cols-3">
          <h2 className="font-semibold text-slate-900 sm:col-span-3">Numbering</h2>
          <Field label="Sale invoice prefix" hint={`Next: ${form.sale_prefix}${business?.next_sale_no}`}><Input value={form.sale_prefix} onChange={set("sale_prefix")} /></Field>
          <Field label="Estimate prefix" hint={`Next: ${form.estimate_prefix}${business?.next_estimate_no}`}><Input value={form.estimate_prefix} onChange={set("estimate_prefix")} /></Field>
          <Field label="Purchase prefix" hint={`Next: ${form.purchase_prefix}${business?.next_purchase_no}`}><Input value={form.purchase_prefix} onChange={set("purchase_prefix")} /></Field>
          <Field label="Credit note prefix" hint={`Next: ${form.credit_note_prefix}${business?.next_credit_note_no}`}><Input value={form.credit_note_prefix} onChange={set("credit_note_prefix")} /></Field>
          <Field label="Debit note prefix" hint={`Next: ${form.debit_note_prefix}${business?.next_debit_note_no}`}><Input value={form.debit_note_prefix} onChange={set("debit_note_prefix")} /></Field>
        </Card>

        <Card className="grid gap-4 p-5 sm:grid-cols-2">
          <div className="flex flex-wrap items-center justify-between gap-2 sm:col-span-2">
            <h2 className="font-semibold text-slate-900">Printed on invoices</h2>
            <Link to="/app/settings/invoice-format" className="inline-flex items-center gap-1 text-sm font-medium text-brand-700 hover:underline"><Palette className="size-4" /> Invoice format: layout, logo, colours, UPI QR</Link>
          </div>
          <Field label="Bank details"><Textarea value={form.bank_details} onChange={set("bank_details")} placeholder={"Bank name\nA/c no.\nIFSC\nUPI ID"} /></Field>
          <Field label="Terms & conditions"><Textarea value={form.terms} onChange={set("terms")} /></Field>
        </Card>

        </fieldset>
        <ErrorNote message={error} />
        <div className="flex items-center justify-end gap-3">
          {saved && <span className="flex items-center gap-1 text-sm text-emerald-600"><CheckCircle2 className="size-4" /> Saved</span>}
          {editable && <Button type="submit" loading={saving}>Save settings</Button>}
        </div>
      </form>

      <div className="mt-8 grid gap-5 lg:grid-cols-2">
        <PeriodLock canLock={!!me?.can_lock} />
        <ChangePassword />
      </div>
    </>
  );
}

function PeriodLock({ canLock }: { canLock: boolean }) {
  const { business, refresh } = useAuth();
  const [date, setDate] = useState(business?.lock_date ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const save = async (lock_date: string | null) => {
    if (!lock_date && !confirm("Unlock the books? Entries in the locked period can then be changed again. The unlock is recorded in the audit log.")) return;
    setSaving(true);
    setError(null);
    try {
      await api("/business/lock", { method: "PUT", body: { lock_date } });
      await refresh();
      setDate(lock_date ?? "");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card className="space-y-3 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-slate-900"><Lock className="size-4 text-slate-400" /> Lock books</h2>
      <p className="text-sm text-slate-500">
        After filing returns, lock the period so nothing on or before that date can be added, edited or deleted. Opening balances are locked too.
      </p>
      {business?.lock_date
        ? <p className="text-sm font-medium text-amber-700">Locked up to {fmtDate(business.lock_date)}</p>
        : <p className="text-sm text-slate-500">Not locked.</p>}
      {canLock ? (
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Lock up to"><Input type="date" className="w-auto" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
          <Button onClick={() => save(date)} loading={saving} disabled={!date || date === business?.lock_date}>Lock</Button>
          {business?.lock_date && <Button variant="secondary" onClick={() => save(null)} disabled={saving}>Unlock</Button>}
        </div>
      ) : <p className="text-xs text-slate-400">Only the owner or the CA can change this.</p>}
      <ErrorNote message={error} />
    </Card>
  );
}

function ChangePassword() {
  const [form, setForm] = useState({ current_password: "", new_password: "" });
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      // Other sessions are signed out; this one continues with the fresh token.
      const res = await api<{ access_token: string }>("/auth/password", { body: form });
      setToken(res.access_token);
      setForm({ current_password: "", new_password: "" });
      setDone(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card className="p-5">
      <h2 className="flex items-center gap-2 font-semibold text-slate-900"><KeyRound className="size-4 text-slate-400" /> Your password</h2>
      <form className="mt-3 space-y-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Current password"><Input type="password" autoComplete="current-password" value={form.current_password} onChange={(e) => { setDone(false); setForm({ ...form, current_password: e.target.value }); }} /></Field>
        <Field label="New password" hint="At least 8 characters. Signed up with Google? Use “Forgot password” on the login page to set one."><Input type="password" autoComplete="new-password" minLength={8} value={form.new_password} onChange={(e) => { setDone(false); setForm({ ...form, new_password: e.target.value }); }} /></Field>
        <div className="flex items-center gap-3">
          <Button type="submit" loading={saving} disabled={!form.current_password || form.new_password.length < 8}>Change password</Button>
          {done && <span className="flex items-center gap-1 text-sm text-emerald-600"><CheckCircle2 className="size-4" /> Changed</span>}
        </div>
        <ErrorNote message={error} />
      </form>
    </Card>
  );
}
