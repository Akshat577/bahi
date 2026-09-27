import { Link } from "react-router-dom";
import { Card, StatCard, Table } from "../ui";
import { api } from "../../lib/api";
import { downloadCsv, fmtDate, inr } from "../../lib/format";
import { useFetch } from "../../lib/hooks";
import { Loading, ReportCard } from "./common";

interface Flow { label: string; amount: number }
interface CashBank {
  accounts: { account_id: number; name: string; subtype: string; opening: number; inflow: number; outflow: number; closing: number }[];
  opening: number; closing: number; inflows: Flow[]; total_inflow: number; outflows: Flow[]; total_outflow: number; net_change: number;
}

function FlowTable({ title, rows, total }: { title: string; rows: Flow[]; total: number }) {
  return (
    <Card>
      <h3 className="px-5 pt-4 pb-2 font-semibold text-slate-900">{title}</h3>
      <div className="px-5 pb-4 text-sm">
        {rows.length === 0 && <p className="py-2 text-slate-400">Nothing in this period</p>}
        {rows.map((r) => <div key={r.label} className="flex justify-between border-b border-slate-100 py-2"><span className="text-slate-600">{r.label}</span><span className="tabular-nums">{inr(r.amount)}</span></div>)}
        <div className="flex justify-between pt-2 font-semibold"><span>Total</span><span className="tabular-nums">{inr(total)}</span></div>
      </div>
    </Card>
  );
}

export default function CashBankView({ from, to }: { from: string; to: string }) {
  const { data, error } = useFetch(() => api<CashBank>("/reports/cash-bank", { query: { date_from: from, date_to: to } }), [from, to]);
  return (
    <Loading data={data} error={error}>
      {(d) => (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label={`Opening (${fmtDate(from)})`} value={inr(d.opening)} />
            <StatCard label="Net change" value={`${d.net_change >= 0 ? "+" : "−"}${inr(Math.abs(d.net_change))}`} tone={d.net_change >= 0 ? "green" : "red"} sub={`${inr(d.total_inflow)} in · ${inr(d.total_outflow)} out`} />
            <StatCard label={`Closing (${fmtDate(to)})`} value={inr(d.closing)} tone="blue" />
          </div>

          <ReportCard title="Cash & bank accounts" subtitle="Click an account for its statement"
            onExport={() => downloadCsv(`cash-bank_${from}_to_${to}.csv`, [["Account", "Opening", "Money in", "Money out", "Closing"], ...d.accounts.map((a) => [a.name, a.opening, a.inflow, a.outflow, a.closing])])}>
            <Table>
              <thead><tr><th>Account</th><th className="text-right!">Opening</th><th className="text-right!">Money in</th><th className="text-right!">Money out</th><th className="text-right!">Closing</th></tr></thead>
              <tbody>
                {d.accounts.map((a) => (
                  <tr key={a.account_id} className="hover:bg-slate-50">
                    <td>
                      <Link to={`/app/reports?tab=ledger&account=${a.account_id}`} className="font-medium text-slate-900 hover:text-brand-700 hover:underline">{a.name}</Link>
                      <span className="ml-2 text-xs capitalize text-slate-400">{a.subtype}</span>
                    </td>
                    <td className="text-right tabular-nums">{inr(a.opening)}</td>
                    <td className="text-right tabular-nums text-emerald-700">{inr(a.inflow)}</td>
                    <td className="text-right tabular-nums text-red-600">{inr(a.outflow)}</td>
                    <td className="text-right font-medium tabular-nums">{inr(a.closing)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </ReportCard>

          <div>
            <h2 className="mb-3 font-semibold text-slate-900">Cash flow summary</h2>
            <div className="grid gap-5 md:grid-cols-2">
              <FlowTable title="Money in" rows={d.inflows} total={d.total_inflow} />
              <FlowTable title="Money out" rows={d.outflows} total={d.total_outflow} />
            </div>
            <p className="mt-2 text-xs text-slate-500">Transfers between your own cash and bank accounts are left out, since they don't change the total.</p>
          </div>
        </div>
      )}
    </Loading>
  );
}
