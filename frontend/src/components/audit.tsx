import { ChevronDown, ChevronRight, History } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { fmtDate, inr } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { AuditEntry } from "../lib/types";
import { Badge, Card, cx } from "./ui";

export const ENTITY_LABEL: Record<AuditEntry["entity_type"], string> = {
  party: "Party", item: "Item", sale: "Sale invoice", purchase: "Purchase bill", estimate: "Estimate", credit_note: "Credit note", debit_note: "Debit note",
  payment: "Payment", expense: "Expense", business: "Business settings", account: "Account", journal: "Journal voucher",
  member: "Team member",
};

/** Never throws: a record type added on the server later still shows, just by its raw name. */
export const entityLabel = (t: string) => ENTITY_LABEL[t as AuditEntry["entity_type"]] ?? t.replace(/_/g, " ");

export const ACTION_LABEL = { create: "Created", update: "Edited", delete: "Deleted" } as const;

const FIELD_LABEL: Record<string, string> = {
  name: "Name", party_type: "Type", phone: "Phone", email: "Email", gstin: "GSTIN", address: "Address",
  state: "State", opening_balance: "Opening balance", code: "Item code", hsn: "HSN/SAC", unit: "Unit",
  sale_price: "Sale price", purchase_price: "Purchase price", tax_rate: "GST rate", stock_qty: "Stock",
  low_stock_alert: "Low stock alert", track_stock: "Track stock", number: "Number", date: "Date",
  due_date: "Due date", party: "Party", place_of_supply: "Place of supply", notes: "Notes", lines: "Items",
  total: "Total", amount_paid: "Amount paid", converted_to: "Converted to", direction: "Direction",
  invoice: "Invoice", amount: "Amount", mode: "Mode", reference: "Reference", category: "Category",
  sale_prefix: "Sale prefix", estimate_prefix: "Estimate prefix", purchase_prefix: "Purchase prefix",
  credit_note_prefix: "Credit note prefix", debit_note_prefix: "Debit note prefix", against: "Against",
  bank_details: "Bank details", terms: "Terms", account: "Cash/bank account", narration: "Narration",
  type: "Account type", subtype: "Kind", details: "Details", role: "Role",
};
const ROLE_LABEL: Record<string, string> = { owner: "Owner", accountant: "Accountant", staff: "Billing staff", ca: "Chartered Accountant" };
const MONEY = new Set(["opening_balance", "sale_price", "purchase_price", "total", "amount_paid", "amount"]);
const DATES = new Set(["date", "due_date"]);

export const fieldLabel = (k: string) => FIELD_LABEL[k] ?? k.replace(/_/g, " ");

export function formatValue(field: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (MONEY.has(field) && typeof v === "number") return inr(v);
  if (field === "tax_rate") return `${v}%`;
  if (DATES.has(field) && typeof v === "string") return fmtDate(v);
  if (field === "role") return ROLE_LABEL[String(v)] ?? String(v);
  if (field === "direction") return v === "in" ? "Received" : "Paid";
  if (field === "party_type" || field === "mode" || field === "type" || field === "subtype") return String(v).charAt(0).toUpperCase() + String(v).slice(1);
  return String(v);
}

export function entityLink(e: AuditEntry): string | null {
  if (!e.exists) return null;
  switch (e.entity_type) {
    case "sale": case "purchase": case "estimate": case "credit_note": case "debit_note": return `/app/invoices/${e.entity_id}`;
    case "party": return `/app/parties/${e.entity_id}`;
    case "item": return "/app/items";
    case "payment": return "/app/payments";
    case "expense": return "/app/expenses";
    case "business": return "/app/settings";
    case "account": return `/app/reports?tab=ledger&account=${e.entity_id}`;
    case "journal": return "/app/accounts?tab=journal";
    case "member": return "/app/team";
    default: return null;
  }
}

export function summarize(e: AuditEntry): string {
  if (e.action !== "update") return `${ACTION_LABEL[e.action] ?? e.action} ${entityLabel(e.entity_type).toLowerCase()}`;
  const keys = Object.keys(e.changes).map(fieldLabel);
  return keys.length > 3 ? `Changed ${keys.slice(0, 3).join(", ")} +${keys.length - 3} more` : `Changed ${keys.join(", ")}`;
}

export function fmtWhen(iso: string) {
  return new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function Value({ field, value, tone }: { field: string; value: unknown; tone?: "old" | "new" }) {
  const cls = tone === "old" ? "text-red-700" : tone === "new" ? "text-emerald-700" : "text-slate-800";
  if (Array.isArray(value)) {
    return value.length ? (
      <ul className={cx("list-disc space-y-0.5 pl-4", cls)}>{value.map((v, i) => <li key={i}>{String(v)}</li>)}</ul>
    ) : <span className="text-slate-400">—</span>;
  }
  return <span className={cx("whitespace-pre-line break-words", cls)}>{formatValue(field, value)}</span>;
}

/** Field-by-field view of one audit entry. Edits show before → after; creates and deletes show the values. */
export function ChangeTable({ entry }: { entry: AuditEntry }) {
  const rows = Object.entries(entry.changes);
  const isUpdate = entry.action === "update";
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
            <th className="w-40 py-1.5 pr-4">Field</th>
            {isUpdate ? <><th className="py-1.5 pr-4">Before</th><th className="py-1.5">After</th></> : <th className="py-1.5">{entry.action === "create" ? "Value" : "Value when deleted"}</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map(([field, [before, after]]) => (
            <tr key={field} className="border-t border-slate-100 align-top">
              <td className="py-2 pr-4 font-medium text-slate-600">{fieldLabel(field)}</td>
              {isUpdate ? (
                <>
                  <td className="py-2 pr-4 min-w-40"><Value field={field} value={before} tone="old" /></td>
                  <td className="py-2 min-w-40"><Value field={field} value={after} tone="new" /></td>
                </>
              ) : (
                <td className="py-2"><Value field={field} value={entry.action === "create" ? after : before} /></td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Compact change history for one record, shown beside it. */
export function HistoryCard({ entityType, entityId }: { entityType: AuditEntry["entity_type"]; entityId: number }) {
  const [open, setOpen] = useState<number | null>(null);
  const { data } = useFetch(
    () => api<{ items: AuditEntry[]; total: number }>("/audit", { query: { entity_type: entityType, entity_id: entityId, limit: 20 } }),
    [entityType, entityId],
  );
  const items = data?.items ?? [];
  return (
    <Card className="no-print h-fit p-5">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 font-semibold text-slate-900"><History className="size-4 text-slate-400" /> History</h2>
        {data && data.total > items.length && (
          <Link to={`/app/audit?type=${entityType}&id=${entityId}`} className="text-xs font-medium text-brand-700 hover:underline">All {data.total}</Link>
        )}
      </div>
      {items.length === 0 ? <p className="mt-3 text-sm text-slate-500">No changes recorded.</p> : (
        <ol className="mt-3 space-y-1">
          {items.map((e) => (
            <li key={e.id}>
              <button className="flex w-full items-start gap-2 rounded-lg p-2 text-left hover:bg-slate-50" onClick={() => setOpen(open === e.id ? null : e.id)}>
                {open === e.id ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-slate-400" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-slate-400" />}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2"><Badge tone={e.action}>{ACTION_LABEL[e.action]}</Badge><span className="truncate text-xs text-slate-500">{e.user_name}</span></div>
                  <p className="mt-1 text-xs text-slate-500">{fmtWhen(e.created_at)}</p>
                  {e.action === "update" && <p className="mt-0.5 text-xs text-slate-600">{summarize(e)}</p>}
                </div>
              </button>
              {open === e.id && <div className="mb-2 ml-8 mr-2"><ChangeTable entry={e} /></div>}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
