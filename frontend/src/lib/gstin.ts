import { useEffect, useState } from "react";
import { api } from "./api";

export interface GstinInfo {
  gstin: string;
  state: string | null;
  pan: string;
  entity_type: string | null;
  source: "gst" | "offline" | "gstr2b";
  legal_name?: string | null;
  trade_name?: string | null;
  status?: string | null;
  taxpayer_type?: string | null;
  constitution?: string | null;
  registration_date?: string | null;
  cancellation_date?: string | null;
  address?: string | null;
  pincode?: string | null;
  cached?: boolean;
  fetched_at?: string;
  existing_party: { id: number; name: string } | null;
}

const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const FORMAT = /^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

/** Same check as the server (format + mod-36 check digit), so typos never reach the paid lookup. */
export function validGstin(g: string) {
  if (!FORMAT.test(g)) return false;
  let total = 0;
  for (let i = 0; i < 14; i++) {
    const p = CHARS.indexOf(g[i]) * (i % 2 ? 2 : 1);
    total += Math.floor(p / 36) + (p % 36);
  }
  return CHARS[(36 - (total % 36)) % 36] === g[14];
}

/** Full address line from a lookup, with the PIN code appended if it isn't already in it. */
export function addressOf(info: GstinInfo) {
  const a = info.address ?? "";
  return info.pincode && !a.includes(info.pincode) ? [a, info.pincode].filter(Boolean).join(" - ") : a;
}

type State =
  | { status: "idle" | "incomplete" | "invalid" | "loading" }
  | { status: "done"; info: GstinInfo }
  | { status: "error"; message: string };

/** Looks a GSTIN up once it's complete and valid, after the user pauses typing. */
export function useGstinLookup(gstin: string, enabled = true) {
  const [state, setState] = useState<State>({ status: "idle" });
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    const g = gstin.trim().toUpperCase();
    if (!enabled || !g) return setState({ status: "idle" });
    if (g.length < 15) return setState({ status: "incomplete" });
    if (!validGstin(g)) return setState({ status: "invalid" });
    let cancelled = false;
    setState({ status: "loading" });
    const timer = setTimeout(() => {
      api<GstinInfo>(`/gstin/${g}`, { query: { refresh: refreshTick ? "true" : undefined } })
        .then((info) => !cancelled && setState({ status: "done", info }))
        .catch((e: Error) => !cancelled && setState({ status: "error", message: e.message }));
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [gstin, enabled, refreshTick]);

  return { ...state, refresh: () => setRefreshTick((t) => t + 1) } as State & { refresh: () => void };
}
