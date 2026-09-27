import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { GST_RATES, UNITS } from "../lib/gst";
import type { Item } from "../lib/types";
import { Button, ErrorNote, Field, Input, Modal, Select } from "./ui";

type Form = Record<"name" | "code" | "hsn" | "unit" | "sale_price" | "purchase_price" | "tax_rate" | "stock_qty" | "low_stock_alert", string> & { track_stock: boolean };

const blank: Form = { name: "", code: "", hsn: "", unit: "PCS", sale_price: "", purchase_price: "", tax_rate: "18", stock_qty: "", low_stock_alert: "", track_stock: true };

export default function ItemModal({ open, onClose, onSaved, item }: { open: boolean; onClose: () => void; onSaved: (i: Item) => void; item?: Item | null }) {
  const [form, setForm] = useState<Form>(blank);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setForm(item ? Object.fromEntries(Object.entries({ ...blank, ...item }).map(([k, v]) => [k, typeof v === "boolean" ? v : String(v ?? "")])) as Form : blank);
  }, [open, item]);

  const set = (k: keyof Form, v: string | boolean) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    setSaving(true);
    setError(null);
    const body = {
      name: form.name, code: form.code || null, hsn: form.hsn || null, unit: form.unit,
      sale_price: Number(form.sale_price) || 0, purchase_price: Number(form.purchase_price) || 0,
      tax_rate: Number(form.tax_rate) || 0, stock_qty: Number(form.stock_qty) || 0,
      low_stock_alert: Number(form.low_stock_alert) || 0, track_stock: form.track_stock,
    };
    try {
      const saved = item ? await api<Item>(`/items/${item.id}`, { method: "PUT", body }) : await api<Item>("/items", { body });
      onSaved(saved);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={item ? "Edit item" : "Add item"}
      wide
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={save} loading={saving} disabled={!form.name.trim()}>Save</Button>
        </>
      }
    >
      <form className="grid gap-4 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Item name *" className="sm:col-span-2">
          <Input autoFocus value={form.name} onChange={(e) => set("name", e.target.value)} />
        </Field>
        <Field label="Item code">
          <Input value={form.code} onChange={(e) => set("code", e.target.value)} />
        </Field>
        <Field label="HSN / SAC">
          <Input value={form.hsn} onChange={(e) => set("hsn", e.target.value)} />
        </Field>
        <Field label="Unit">
          <Select value={form.unit} onChange={(e) => set("unit", e.target.value)}>
            {UNITS.map((u) => <option key={u}>{u}</option>)}
          </Select>
        </Field>
        <Field label="GST rate">
          <Select value={form.tax_rate} onChange={(e) => set("tax_rate", e.target.value)}>
            {GST_RATES.map((r) => <option key={r} value={r}>{r === 0 ? "Exempt / 0%" : `GST ${r}%`}</option>)}
          </Select>
        </Field>
        <Field label="Sale price (₹, excl. tax)">
          <Input type="number" min={0} step="0.01" value={form.sale_price} onChange={(e) => set("sale_price", e.target.value)} />
        </Field>
        <Field label="Purchase price (₹, excl. tax)">
          <Input type="number" min={0} step="0.01" value={form.purchase_price} onChange={(e) => set("purchase_price", e.target.value)} />
        </Field>
        <div />
        <label className="flex items-center gap-2 text-sm text-slate-700 sm:col-span-3">
          <input type="checkbox" className="size-4 accent-brand-700" checked={form.track_stock} onChange={(e) => set("track_stock", e.target.checked)} />
          Track stock for this item (turn off for services)
        </label>
        {form.track_stock && (
          <>
            <Field label={item ? "Current stock" : "Opening stock"}>
              <Input type="number" step="any" value={form.stock_qty} onChange={(e) => set("stock_qty", e.target.value)} />
            </Field>
            <Field label="Low stock alert at">
              <Input type="number" min={0} step="any" value={form.low_stock_alert} onChange={(e) => set("low_stock_alert", e.target.value)} />
            </Field>
          </>
        )}
        <button type="submit" hidden />
        <div className="sm:col-span-3"><ErrorNote message={error} /></div>
      </form>
    </Modal>
  );
}
