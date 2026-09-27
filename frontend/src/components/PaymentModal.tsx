import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { isoDate } from "../lib/format";
import type { Party, Payment, PaymentMode } from "../lib/types";
import MoneyAccountSelect from "./MoneyAccountSelect";
import { Button, ErrorNote, Field, Input, Modal, Select } from "./ui";

export const MODES: { value: PaymentMode; label: string }[] = [
  { value: "cash", label: "Cash" },
  { value: "upi", label: "UPI" },
  { value: "bank", label: "Bank transfer" },
  { value: "cheque", label: "Cheque" },
  { value: "card", label: "Card" },
];

export default function PaymentModal({
  open, onClose, onSaved, direction, partyId, invoice, parties,
}: {
  open: boolean;
  onClose: () => void;
  onSaved: (p: Payment) => void;
  direction: "in" | "out";
  partyId?: number | null;
  invoice?: { id: number; number: string; balance_due: number } | null;
  /** Needed only when the user picks the party here. */
  parties?: Party[];
}) {
  const [party, setParty] = useState<string>("");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(isoDate());
  const [mode, setMode] = useState<PaymentMode>("cash");
  const [accountId, setAccountId] = useState("");
  const [reference, setReference] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setParty(partyId ? String(partyId) : "");
    setAmount(invoice ? String(invoice.balance_due) : "");
    setDate(isoDate());
    setMode("cash");
    setReference("");
    setError(null);
  }, [open, partyId, invoice]);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const p = await api<Payment>("/payments", {
        body: {
          direction, party_id: party ? Number(party) : null, invoice_id: invoice?.id ?? null,
          amount: Number(amount), date, mode, account_id: accountId ? Number(accountId) : null, reference: reference || null,
        },
      });
      onSaved(p);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const verb = direction === "in" ? "Receive payment" : "Make payment";
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={invoice ? `${verb} · ${invoice.number}` : verb}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={save} loading={saving} disabled={!(Number(amount) > 0) || (!invoice && !party)}>Save</Button>
        </>
      }
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
        {parties && !invoice && (
          <Field label="Party *" className="sm:col-span-2">
            <Select value={party} onChange={(e) => setParty(e.target.value)}>
              <option value="">Select party</option>
              {parties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Amount (₹) *" hint={invoice ? `Balance due ₹${invoice.balance_due}` : undefined}>
          <Input autoFocus type="number" min={0} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <Field label="Date">
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label="Mode">
          <Select value={mode} onChange={(e) => setMode(e.target.value as PaymentMode)}>
            {MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </Select>
        </Field>
        <Field label={direction === "in" ? "Received in" : "Paid from"}>
          <MoneyAccountSelect key={String(open)} value={accountId} onChange={setAccountId} mode={mode} />
        </Field>
        <Field label="Reference no.">
          <Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="UTR / cheque no." />
        </Field>
        <button type="submit" hidden />
        <div className="sm:col-span-2"><ErrorNote message={error} /></div>
      </form>
    </Modal>
  );
}
