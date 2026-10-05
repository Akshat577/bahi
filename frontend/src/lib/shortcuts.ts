import { useEffect, useRef } from "react";
import type { Area, Level } from "./types";

/**
 * Keyboard shortcuts. Easy to remember: Ctrl + the first letter opens a voucher (Ctrl+S Sales, Ctrl+P
 * Purchase), Ctrl+G goes anywhere, Alt+N creates, Ctrl+Enter saves, Esc goes back. Tally's keys work too. Browsers keep a few keys for themselves (Ctrl+N, Ctrl+T,
 * Ctrl+W), so everything is also reachable from Go To. On a Mac, F-keys need Fn, and Alt is Option.
 */

export interface Combo {
  key: string; // KeyboardEvent.code, e.g. "F8", "KeyG", "Slash"
  ctrl?: boolean; // Ctrl, or Cmd on a Mac
  alt?: boolean;
  shift?: boolean;
}

export interface GlobalShortcut {
  id: string;
  label: string;
  combos: Combo[];
  to: string;
  area?: Area;
  level?: Level;
}

/**
 * Vouchers: Ctrl + the first letter (S for Sales, P for Purchase, E for Expense, I/O for money in/out,
 * J for Journal, B for Bank). Tally's function keys work too, for people used to them.
 */
const C = (key: string): Combo => ({ key, ctrl: true });
export const VOUCHER_KEYS: GlobalShortcut[] = [
  { id: "sale", label: "Sales invoice", combos: [C("KeyS"), { key: "F8" }], to: "/app/sales/new", area: "sales", level: "write" },
  { id: "purchase", label: "Purchase bill", combos: [C("KeyP"), { key: "F9" }], to: "/app/purchases/new", area: "purchases", level: "write" },
  { id: "expense", label: "Expense", combos: [C("KeyE")], to: "/app/expenses?new=1", area: "expenses", level: "write" },
  { id: "receipt", label: "Payment in (receipt)", combos: [C("KeyI"), { key: "F6" }], to: "/app/payments?new=in", area: "payments", level: "write" },
  { id: "payment", label: "Payment out", combos: [C("KeyO"), { key: "F5" }], to: "/app/payments?new=out", area: "payments", level: "write" },
  { id: "journal", label: "Journal voucher", combos: [C("KeyJ"), { key: "F7" }], to: "/app/accounts?tab=journal&new=1", area: "accounting", level: "write" },
  { id: "bank", label: "Banking", combos: [C("KeyB")], to: "/app/banking", area: "banking" },
  { id: "credit", label: "Credit note (sales return)", combos: [{ key: "F8", ctrl: true }], to: "/app/credit-notes/new", area: "sales", level: "write" },
  { id: "debit", label: "Debit note (purchase return)", combos: [{ key: "F9", ctrl: true }], to: "/app/debit-notes/new", area: "purchases", level: "write" },
  { id: "contra", label: "Contra (cash ↔ bank) as a journal", combos: [{ key: "F4" }], to: "/app/accounts?tab=journal&new=1", area: "accounting", level: "write" },
];

/** Everywhere Go To can take you, beyond the vouchers above. */
export const GOTO_PAGES: GlobalShortcut[] = [
  { id: "dashboard", label: "Dashboard", combos: [], to: "/app" },
  { id: "sales", label: "Sale invoices", combos: [], to: "/app/sales", area: "sales" },
  { id: "estimate", label: "New estimate / quotation", combos: [], to: "/app/estimates/new", area: "sales", level: "write" },
  { id: "estimates", label: "Estimates", combos: [], to: "/app/estimates", area: "sales" },
  { id: "credit-notes", label: "Credit notes", combos: [], to: "/app/credit-notes", area: "sales" },
  { id: "purchases", label: "Purchase bills", combos: [], to: "/app/purchases", area: "purchases" },
  { id: "debit-notes", label: "Debit notes", combos: [], to: "/app/debit-notes", area: "purchases" },
  { id: "expenses", label: "Expenses", combos: [], to: "/app/expenses", area: "expenses" },
  { id: "payments", label: "Payments", combos: [], to: "/app/payments", area: "payments" },
  { id: "parties", label: "Parties (ledgers of customers and suppliers)", combos: [], to: "/app/parties", area: "masters" },
  { id: "items", label: "Items (stock items)", combos: [], to: "/app/items", area: "masters" },
  { id: "banking", label: "Banking and reconciliation", combos: [], to: "/app/banking", area: "banking" },
  { id: "accounts", label: "Chart of accounts", combos: [], to: "/app/accounts", area: "accounting" },
  { id: "journals", label: "Journal entries", combos: [], to: "/app/accounts?tab=journal", area: "accounting" },
  { id: "pnl", label: "Profit & loss", combos: [], to: "/app/reports?tab=pnl", area: "reports" },
  { id: "bs", label: "Balance sheet", combos: [], to: "/app/reports?tab=bs", area: "reports" },
  { id: "tb", label: "Trial balance", combos: [], to: "/app/reports?tab=tb", area: "reports" },
  { id: "daybook", label: "Day book", combos: [], to: "/app/reports?tab=daybook", area: "reports" },
  { id: "cashbank", label: "Cash & bank book", combos: [], to: "/app/reports?tab=cash", area: "reports" },
  { id: "aging", label: "Outstanding (receivable / payable aging)", combos: [], to: "/app/reports?tab=aging", area: "reports" },
  { id: "ledger", label: "Ledger of an account", combos: [], to: "/app/reports?tab=ledger", area: "reports" },
  { id: "gstsummary", label: "GST summary report", combos: [], to: "/app/reports?tab=gst", area: "reports" },
  { id: "stock", label: "Stock summary", combos: [], to: "/app/reports?tab=stock", area: "reports" },
  { id: "gst", label: "GST returns (GSTR-1, GSTR-2B)", combos: [], to: "/app/gst", area: "gst" },
  { id: "tally", label: "Tally export", combos: [], to: "/app/tally", area: "reports" },
  { id: "audit", label: "Audit log", combos: [], to: "/app/audit", area: "audit" },
  { id: "team", label: "Team", combos: [], to: "/app/team", area: "team" },
  { id: "settings", label: "Business settings", combos: [], to: "/app/settings" },
  { id: "format", label: "Invoice format", combos: [], to: "/app/settings/invoice-format" },
];

export const GOTO_COMBOS: Combo[] = [{ key: "KeyG", ctrl: true }, { key: "KeyG", alt: true }, { key: "KeyK", ctrl: true }];
export const HELP_COMBOS: Combo[] = [{ key: "Slash", ctrl: true }];

/** What a page can offer to the keyboard. */
export type PageAction = "create" | "save" | "print";
export const PAGE_ACTION_COMBOS: Record<PageAction, Combo[]> = {
  create: [{ key: "KeyN", alt: true }, { key: "KeyC", alt: true }],
  // Ctrl+S opens a sales invoice, so saving is Ctrl+Enter (or Tally's Ctrl+A).
  save: [{ key: "Enter", ctrl: true }, { key: "KeyA", ctrl: true }],
  print: [{ key: "KeyP", alt: true }],
};

export function matches(e: KeyboardEvent, combos: Combo[]) {
  const ctrl = e.ctrlKey || e.metaKey;
  return combos.some((c) => e.code === c.key && !!c.ctrl === ctrl && !!c.alt === e.altKey && !!c.shift === e.shiftKey);
}

/** Labels are always written the Windows way (Ctrl, Alt). On a Mac, ⌘ and Option work too (see `matches`). */
export function comboLabel(c: Combo) {
  const key = c.key.replace(/^Key/, "").replace("Slash", "/");
  return [c.ctrl && "Ctrl", c.alt && "Alt", c.shift && "Shift", key].filter(Boolean).join("+");
}

/** A voucher's easy-to-remember key (Ctrl + a letter), as opposed to its Tally function key. */
export const isLetterCombo = (c: Combo) => c.key.startsWith("Key") && !!c.ctrl;

// --- page actions: the newest page to register an action handles it ---

const handlers: Record<PageAction, (() => void)[]> = { create: [], save: [], print: [] };

export function runPageAction(action: PageAction): boolean {
  const list = handlers[action];
  if (!list.length) return false;
  list[list.length - 1]();
  return true;
}

/** Let the keyboard trigger this page's "create", "save" or "print". Pass `enabled=false` to step aside. */
export function usePageAction(action: PageAction, handler: () => void, enabled = true) {
  const ref = useRef(handler);
  useEffect(() => { ref.current = handler; });
  useEffect(() => {
    if (!enabled) return;
    const fn = () => ref.current();
    handlers[action].push(fn);
    return () => { handlers[action] = handlers[action].filter((h) => h !== fn); };
  }, [action, enabled]);
}
