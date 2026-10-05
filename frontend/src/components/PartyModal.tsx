import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { addressOf, useGstinLookup } from "../lib/gstin";
import { stateFromGstin, STATES } from "../lib/states";
import type { Party } from "../lib/types";
import GstinDetails from "./GstinDetails";
import { Button, ErrorNote, Field, Input, Modal, Select, Textarea } from "./ui";

type Form = Omit<Party, "id" | "balance" | "created_at" | "opening_balance" | "last_reminded_at"> & { opening: string; direction: "receive" | "pay" };

const blank = (type: Party["party_type"]): Form => ({
  name: "", party_type: type, phone: "", email: "", gstin: "", address: "", state: "", opening: "", direction: type === "supplier" ? "pay" : "receive",
});

export default function PartyModal({
  open, onClose, onSaved, party, defaultType = "customer", initial,
}: {
  open: boolean;
  onClose: () => void;
  onSaved: (p: Party) => void;
  party?: Party | null;
  defaultType?: Party["party_type"];
  /** Starting values for a new party, e.g. a supplier read from a scanned bill. */
  initial?: Partial<Record<"name" | "gstin" | "state" | "address" | "phone" | "email", string | null>>;
}) {
  const [form, setForm] = useState<Form>(blank(defaultType));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // Fields the user typed in themselves; the GSTIN lookup never overwrites those.
  const typed = useRef(new Set<keyof Form>());
  const lookup = useGstinLookup(form.gstin ?? "", open);

  // Depend on the result object, not `lookup` (a fresh object each render), so each lookup fills once.
  const info = lookup.status === "done" ? lookup.info : null;
  useEffect(() => {
    if (!info) return;
    const i = info;
    const fill: Partial<Form> = {};
    const name = i.trade_name || i.legal_name;
    if (name && !typed.current.has("name")) fill.name = name;
    if (i.address && !typed.current.has("address")) fill.address = addressOf(i);
    if (i.state && !typed.current.has("state")) fill.state = i.state;
    if (Object.keys(fill).length) setForm((f) => ({ ...f, ...fill }));
  }, [info]);

  useEffect(() => {
    if (!open) return;
    setError(null);
    // Editing: treat what's already saved as the user's own, so a lookup only fills blanks.
    typed.current = new Set(party ? (["name", "address", "state"] as const).filter((k) => party[k]) : []);
    setForm(
      party
        ? { ...party, opening: party.opening_balance ? String(Math.abs(party.opening_balance)) : "", direction: party.opening_balance < 0 ? "pay" : "receive" }
        : { ...blank(defaultType), ...Object.fromEntries(Object.entries(initial ?? {}).filter(([, v]) => v)) },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, party, defaultType]);

  const set = <K extends keyof Form>(k: K, v: Form[K]) => {
    typed.current.add(k);
    setForm((f) => ({ ...f, [k]: v }));
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    const opening = Number(form.opening) || 0;
    const body = {
      name: form.name, party_type: form.party_type, phone: form.phone || null, email: form.email || null,
      gstin: form.gstin?.toUpperCase() || null, address: form.address || null, state: form.state || null,
      opening_balance: form.direction === "pay" ? -opening : opening,
    };
    try {
      const saved = party
        ? await api<Party>(`/parties/${party.id}`, { method: "PUT", body })
        : await api<Party>("/parties", { body });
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
      title={party ? "Edit party" : "Add party"}
      wide
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={save} loading={saving} disabled={!form.name.trim()}>Save</Button>
        </>
      }
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="GSTIN" hint={lookup.status === "idle" ? "Type the GSTIN first to fill in the name, address and state from GST records" : undefined} className="sm:col-span-2">
          <Input
            autoFocus={!party}
            value={form.gstin ?? ""}
            maxLength={15}
            onChange={(e) => {
              const gstin = e.target.value.toUpperCase().replace(/\s/g, "");
              setForm((f) => ({ ...f, gstin, state: typed.current.has("state") ? f.state : stateFromGstin(gstin) ?? f.state }));
            }}
            placeholder="e.g. 27AAPFU0939F1ZV (leave empty if unregistered)"
            className="font-mono uppercase"
          />
          <GstinDetails lookup={lookup} currentPartyId={party?.id} />
        </Field>
        <Field label="Party name *" className="sm:col-span-2">
          <Input value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Sharma Traders" />
        </Field>
        <Field label="Type">
          <Select value={form.party_type} onChange={(e) => set("party_type", e.target.value as Party["party_type"])}>
            <option value="customer">Customer</option>
            <option value="supplier">Supplier</option>
          </Select>
        </Field>
        <Field label="Phone">
          <Input value={form.phone ?? ""} onChange={(e) => set("phone", e.target.value)} inputMode="tel" />
        </Field>

        <Field label="State (place of supply)">
          <Select value={form.state ?? ""} onChange={(e) => set("state", e.target.value)}>
            <option value="">Select state</option>
            {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </Field>
        <Field label="Email">
          <Input type="email" value={form.email ?? ""} onChange={(e) => set("email", e.target.value)} />
        </Field>
        <Field label="Opening balance">
          <div className="flex gap-2">
            <Input type="number" min={0} step="0.01" value={form.opening} onChange={(e) => set("opening", e.target.value)} placeholder="0" />
            <Select className="w-36 shrink-0" value={form.direction} onChange={(e) => set("direction", e.target.value as Form["direction"])}>
              <option value="receive">To receive</option>
              <option value="pay">To pay</option>
            </Select>
          </div>
        </Field>
        <Field label="Billing address" className="sm:col-span-2">
          <Textarea rows={2} value={form.address ?? ""} onChange={(e) => set("address", e.target.value)} />
        </Field>
        <button type="submit" hidden />
        <div className="sm:col-span-2"><ErrorNote message={error} /></div>
      </form>
    </Modal>
  );
}
