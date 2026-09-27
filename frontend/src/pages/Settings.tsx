import { CheckCircle2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Button, Card, ErrorNote, Field, Input, PageHeader, Select, Textarea } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { stateFromGstin, STATES } from "../lib/states";
import type { Business } from "../lib/types";

type Form = Pick<Business, "name" | "sale_prefix" | "estimate_prefix" | "purchase_prefix"> & Record<"gstin" | "phone" | "email" | "address" | "state" | "bank_details" | "terms", string>;

export default function SettingsPage() {
  const { business, refresh } = useAuth();
  const [params] = useSearchParams();
  const [form, setForm] = useState<Form | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!business) return;
    setForm({
      name: business.name, gstin: business.gstin ?? "", phone: business.phone ?? "", email: business.email ?? "",
      address: business.address ?? "", state: business.state ?? "", bank_details: business.bank_details ?? "", terms: business.terms ?? "",
      sale_prefix: business.sale_prefix, estimate_prefix: business.estimate_prefix, purchase_prefix: business.purchase_prefix,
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
      <form onSubmit={(e) => { e.preventDefault(); save(); }} className="space-y-5">
        <Card className="grid gap-4 p-5 sm:grid-cols-2">
          <h2 className="font-semibold text-slate-900 sm:col-span-2">Business profile</h2>
          <Field label="Business name *" className="sm:col-span-2"><Input required value={form.name} onChange={set("name")} /></Field>
          <Field label="GSTIN" hint="Leave empty if you're not GST-registered">
            <Input value={form.gstin} maxLength={15} onChange={(e) => { setSaved(false); const gstin = e.target.value.toUpperCase(); setForm({ ...form, gstin, state: stateFromGstin(gstin) ?? form.state }); }} />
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
        </Card>

        <Card className="grid gap-4 p-5 sm:grid-cols-2">
          <h2 className="font-semibold text-slate-900 sm:col-span-2">Printed on invoices</h2>
          <Field label="Bank details"><Textarea value={form.bank_details} onChange={set("bank_details")} placeholder={"Bank name\nA/c no.\nIFSC\nUPI ID"} /></Field>
          <Field label="Terms & conditions"><Textarea value={form.terms} onChange={set("terms")} /></Field>
        </Card>

        <ErrorNote message={error} />
        <div className="flex items-center justify-end gap-3">
          {saved && <span className="flex items-center gap-1 text-sm text-emerald-600"><CheckCircle2 className="size-4" /> Saved</span>}
          <Button type="submit" loading={saving}>Save settings</Button>
        </div>
      </form>
    </>
  );
}
