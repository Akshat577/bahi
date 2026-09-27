import { useEffect, useRef } from "react";
import { api } from "../lib/api";
import { useFetch } from "../lib/hooks";
import type { Account, PaymentMode } from "../lib/types";
import { Select } from "./ui";

/**
 * Picks the cash or bank account money moves through. Follows the payment mode (cash → Cash in hand,
 * anything else → the main bank) until the user picks an account themselves.
 */
export default function MoneyAccountSelect({
  value, onChange, mode, disabled,
}: {
  value: string;
  onChange: (id: string) => void;
  mode: PaymentMode;
  disabled?: boolean;
}) {
  const { data } = useFetch(() => api<Account[]>("/accounts", { query: { kind: "cash_bank" } }));
  const picked = useRef(false);
  const lastMode = useRef<PaymentMode | null>(null);

  useEffect(() => {
    if (!data) return;
    const modeChanged = lastMode.current !== null && lastMode.current !== mode;
    lastMode.current = mode;
    // Keep an existing choice (e.g. when editing); re-pick only when empty or the mode changes.
    if (value && (picked.current || !modeChanged)) return;
    const fallback = data.find((a) => a.system_key === (mode === "cash" ? "cash" : "bank")) ?? data[0];
    if (fallback && String(fallback.id) !== value) onChange(String(fallback.id));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, mode]);

  return (
    <Select value={value} disabled={disabled || !data} onChange={(e) => { picked.current = true; onChange(e.target.value); }}>
      {!data && <option value="">Loading…</option>}
      {data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
    </Select>
  );
}
