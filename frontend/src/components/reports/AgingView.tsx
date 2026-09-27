import { ChevronDown, ChevronRight, MessageCircle } from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { Button, cx, Empty, StatCard, Table } from "../ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { downloadCsv, fmtDate, inr } from "../../lib/format";
import { useFetch } from "../../lib/hooks";
import { reminderText, whatsappUrl, type DueInvoice } from "../../lib/reminder";
import { Loading, ReportCard } from "./common";

type Bucket = "current" | "d1_30" | "d31_60" | "d61_90" | "d90";
interface AgingRow extends Record<Bucket, number> {
  party_id: number; name: string; phone: string | null; last_reminded_at: string | null;
  total: number; unallocated: number; overdue: number; oldest_days: number;
  invoices: (DueInvoice & { id: number; due_date: string | null })[];
}
interface Aging { kind: string; buckets: { key: Bucket; label: string }[]; rows: AgingRow[]; totals: Record<Bucket | "unallocated" | "total", number> }

const since = (iso: string) => {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
};

export default function AgingView() {
  const { business } = useAuth();
  const [kind, setKind] = useState<"receivable" | "payable">("receivable");
  const [open, setOpen] = useState<number | null>(null);
  const { data, error, reload } = useFetch(() => api<Aging>("/reports/aging", { query: { kind } }), [kind]);

  const remind = async (r: AgingRow) => {
    window.open(whatsappUrl(r.phone, reminderText(business, r.name, r.total, r.invoices)), "_blank", "noopener");
    await api(`/parties/${r.party_id}/reminded`, { method: "POST" }).catch(() => {});
    reload();
  };

  return (
    <div className="space-y-5">
      <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
        {(["receivable", "payable"] as const).map((k) => (
          <button key={k} onClick={() => setKind(k)} className={cx("rounded-md px-4 py-1.5 text-sm font-medium", kind === k ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-50")}>
            {k === "receivable" ? "Receivables (customers)" : "Payables (suppliers)"}
          </button>
        ))}
      </div>
      <Loading data={data?.kind === kind ? data : null} error={error}>
        {(d) => (
          <>
            <div className="grid gap-4 sm:grid-cols-3">
              <StatCard label={kind === "receivable" ? "Total to receive" : "Total to pay"} value={inr(d.totals.total)} tone="blue" sub={`${d.rows.length} parties`} />
              <StatCard label="Overdue" value={inr(d.totals.total - d.totals.current - d.totals.unallocated)} tone="red" />
              <StatCard label="Over 90 days" value={inr(d.totals.d90)} tone={d.totals.d90 ? "red" : "slate"} />
            </div>
            <ReportCard title={kind === "receivable" ? "Receivables aging" : "Payables aging"}
              subtitle="By days past the due date. Click a party to see its invoices."
              onExport={() => downloadCsv(`${kind}-aging.csv`, [
                ["Party", ...d.buckets.map((b) => b.label), "Unallocated", "Total"],
                ...d.rows.map((r) => [r.name, ...d.buckets.map((b) => r[b.key]), r.unallocated, r.total]),
              ])}>
              {d.rows.length === 0 ? <Empty title={kind === "receivable" ? "Nobody owes you anything" : "You don't owe anyone"} /> : (
                <Table>
                  <thead>
                    <tr>
                      <th className="w-6" /><th>Party</th>
                      {d.buckets.map((b) => <th key={b.key} className="text-right!">{b.label}</th>)}
                      <th className="text-right!" title="Opening balances and payments not linked to an invoice">Unallocated</th>
                      <th className="text-right!">Total</th>
                      {kind === "receivable" && <th>Reminder</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {d.rows.map((r) => (
                      <Fragment key={r.party_id}>
                        <tr className="cursor-pointer hover:bg-slate-50" onClick={() => setOpen(open === r.party_id ? null : r.party_id)}>
                          <td className="pr-0! text-slate-400">{open === r.party_id ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}</td>
                          <td><Link to={`/app/parties/${r.party_id}`} onClick={(e) => e.stopPropagation()} className="font-medium text-slate-900 hover:text-brand-700 hover:underline">{r.name}</Link></td>
                          {d.buckets.map((b) => (
                            <td key={b.key} className={cx("text-right tabular-nums", r[b.key] > 0 && b.key !== "current" && "text-red-600", b.key === "d90" && r[b.key] > 0 && "font-semibold")}>
                              {r[b.key] ? inr(r[b.key]) : <span className="text-slate-300">—</span>}
                            </td>
                          ))}
                          <td className="text-right tabular-nums text-slate-500">{r.unallocated ? inr(r.unallocated) : <span className="text-slate-300">—</span>}</td>
                          <td className="text-right font-semibold tabular-nums">{inr(r.total)}</td>
                          {kind === "receivable" && (
                            <td className="whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                              <Button size="sm" variant="secondary" onClick={() => remind(r)} title={r.phone ? `WhatsApp ${r.phone}` : "No phone saved: WhatsApp will ask who to send to"}>
                                <MessageCircle className="size-3.5 text-emerald-600" /> Remind
                              </Button>
                              {r.last_reminded_at && <p className="mt-1 text-[11px] text-slate-400">Sent {since(r.last_reminded_at)}</p>}
                            </td>
                          )}
                        </tr>
                        {open === r.party_id && (
                          <tr className="border-t-0! bg-slate-50/60">
                            <td /><td colSpan={d.buckets.length + 3 + (kind === "receivable" ? 1 : 0)}>
                              {r.invoices.length === 0 ? <p className="text-sm text-slate-500">No open invoices. The balance is from opening balances or unlinked payments.</p> : (
                                <table className="w-full text-sm">
                                  <thead><tr className="text-left text-xs text-slate-500"><th className="py-1">Invoice</th><th>Date</th><th>Due</th><th className="text-right">Days overdue</th><th className="text-right">Balance</th></tr></thead>
                                  <tbody>
                                    {r.invoices.map((i) => (
                                      <tr key={i.id} className="border-t border-slate-100">
                                        <td className="py-1.5"><Link to={`/app/invoices/${i.id}`} className="text-brand-700 hover:underline">{i.number}</Link></td>
                                        <td>{fmtDate(i.date)}</td><td>{fmtDate(i.due_date)}</td>
                                        <td className={cx("text-right tabular-nums", i.days_overdue > 0 && "text-red-600")}>{i.days_overdue || "—"}</td>
                                        <td className="text-right tabular-nums">{inr(i.balance_due)}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              )}
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    ))}
                    <tr className="bg-slate-50 font-semibold">
                      <td /><td>Total</td>
                      {d.buckets.map((b) => <td key={b.key} className="text-right tabular-nums">{inr(d.totals[b.key])}</td>)}
                      <td className="text-right tabular-nums">{inr(d.totals.unallocated)}</td>
                      <td className="text-right tabular-nums">{inr(d.totals.total)}</td>
                      {kind === "receivable" && <td />}
                    </tr>
                  </tbody>
                </Table>
              )}
            </ReportCard>
          </>
        )}
      </Loading>
    </div>
  );
}
