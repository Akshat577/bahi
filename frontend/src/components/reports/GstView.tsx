import { StatCard, Table } from "../ui";
import { api } from "../../lib/api";
import { downloadCsv, inr } from "../../lib/format";
import { useFetch } from "../../lib/hooks";
import { Loading, ReportCard } from "./common";

interface TaxRow { rate: number; taxable: number; cgst: number; sgst: number; igst: number; total_tax: number }
interface GstReport {
  outward: TaxRow[]; outward_total: Omit<TaxRow, "rate">;
  inward: TaxRow[]; inward_total: Omit<TaxRow, "rate">;
  net_payable: number; b2b_invoices: number; b2c_invoices: number;
}
const KEYS = ["taxable", "cgst", "sgst", "igst", "total_tax"] as const;
const taxCsv = (rows: TaxRow[]) => [["GST rate", "Taxable", "CGST", "SGST", "IGST", "Total tax"], ...rows.map((r) => [r.rate, ...KEYS.map((k) => r[k])])];

function TaxTable({ title, rows, total, onExport }: { title: string; rows: TaxRow[]; total: Omit<TaxRow, "rate">; onExport: () => void }) {
  return (
    <ReportCard title={title} onExport={rows.length ? onExport : undefined}>
      <Table>
        <thead><tr><th>GST rate</th><th className="text-right!">Taxable value</th><th className="text-right!">CGST</th><th className="text-right!">SGST</th><th className="text-right!">IGST</th><th className="text-right!">Total tax</th></tr></thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={6} className="py-8! text-center text-slate-400">No invoices in this period</td></tr>}
          {rows.map((r) => <tr key={r.rate}><td>{r.rate}%</td>{KEYS.map((k) => <td key={k} className="text-right tabular-nums">{inr(r[k])}</td>)}</tr>)}
          {rows.length > 0 && <tr className="bg-slate-50 font-semibold"><td>Total</td>{KEYS.map((k) => <td key={k} className="text-right tabular-nums">{inr(total[k])}</td>)}</tr>}
        </tbody>
      </Table>
    </ReportCard>
  );
}

export default function GstView({ from, to }: { from: string; to: string }) {
  const { data, error } = useFetch(() => api<GstReport>("/reports/gst", { query: { date_from: from, date_to: to } }), [from, to]);
  const suffix = `${from}_to_${to}`;
  return (
    <Loading data={data} error={error}>
      {(d) => (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label="Output tax (sales)" value={inr(d.outward_total.total_tax)} tone="blue" sub={`${d.b2b_invoices} B2B · ${d.b2c_invoices} B2C invoices`} />
            <StatCard label="Input tax credit (purchases)" value={inr(d.inward_total.total_tax)} tone="green" />
            <StatCard label={d.net_payable >= 0 ? "Net GST payable" : "Excess credit"} value={inr(Math.abs(d.net_payable))} tone={d.net_payable >= 0 ? "red" : "green"} />
          </div>
          <TaxTable title="Outward supplies (sales)" rows={d.outward} total={d.outward_total} onExport={() => downloadCsv(`gst-sales_${suffix}.csv`, taxCsv(d.outward))} />
          <TaxTable title="Inward supplies (purchases)" rows={d.inward} total={d.inward_total} onExport={() => downloadCsv(`gst-purchases_${suffix}.csv`, taxCsv(d.inward))} />
          <p className="text-xs text-slate-500">A working summary to help you prepare GSTR-1 and GSTR-3B. Check with your CA before filing.</p>
        </div>
      )}
    </Loading>
  );
}
