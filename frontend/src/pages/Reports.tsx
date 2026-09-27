import { Download } from "lucide-react";
import { useState } from "react";
import { Button, Card, cx, ErrorNote, Input, PageHeader, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { downloadCsv, inr, isoDate, monthStart, num } from "../lib/format";
import { useFetch } from "../lib/hooks";

interface TaxRow { rate: number; taxable: number; cgst: number; sgst: number; igst: number; total_tax: number }
interface GstReport {
  outward: TaxRow[]; outward_total: Omit<TaxRow, "rate">;
  inward: TaxRow[]; inward_total: Omit<TaxRow, "rate">;
  net_payable: number; b2b_invoices: number; b2c_invoices: number;
}
interface Pnl { sales: number; purchases: number; gross_profit: number; expenses: { category: string; amount: number }[]; expense_total: number; net_profit: number }
interface Stock { items: { id: number; name: string; unit: string; stock_qty: number; purchase_price: number; sale_price: number; value: number; low: boolean }[]; total_value: number }

const TABS = [
  { key: "gst", label: "GST summary" },
  { key: "pnl", label: "Profit & loss" },
  { key: "stock", label: "Stock summary" },
] as const;
type Tab = (typeof TABS)[number]["key"];

function TaxTable({ title, rows, total, onExport }: { title: string; rows: TaxRow[]; total: Omit<TaxRow, "rate">; onExport: () => void }) {
  return (
    <Card>
      <div className="flex items-center justify-between px-5 py-4">
        <h2 className="font-semibold text-slate-900">{title}</h2>
        <Button size="sm" variant="secondary" onClick={onExport} disabled={!rows.length}><Download className="size-3.5" /> CSV</Button>
      </div>
      <Table>
        <thead><tr><th>GST rate</th><th className="text-right!">Taxable value</th><th className="text-right!">CGST</th><th className="text-right!">SGST</th><th className="text-right!">IGST</th><th className="text-right!">Total tax</th></tr></thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={6} className="py-8! text-center text-slate-400">No invoices in this period</td></tr>}
          {rows.map((r) => (
            <tr key={r.rate}>
              <td>{r.rate}%</td>
              {(["taxable", "cgst", "sgst", "igst", "total_tax"] as const).map((k) => <td key={k} className="text-right tabular-nums">{inr(r[k])}</td>)}
            </tr>
          ))}
          {rows.length > 0 && (
            <tr className="bg-slate-50 font-semibold">
              <td>Total</td>
              {(["taxable", "cgst", "sgst", "igst", "total_tax"] as const).map((k) => <td key={k} className="text-right tabular-nums">{inr(total[k])}</td>)}
            </tr>
          )}
        </tbody>
      </Table>
    </Card>
  );
}

const taxCsv = (rows: TaxRow[]) => [["GST rate", "Taxable", "CGST", "SGST", "IGST", "Total tax"], ...rows.map((r) => [r.rate, r.taxable, r.cgst, r.sgst, r.igst, r.total_tax])];

export default function Reports() {
  const [tab, setTab] = useState<Tab>("gst");
  const [from, setFrom] = useState(monthStart());
  const [to, setTo] = useState(isoDate());
  const query = { date_from: from, date_to: to };
  // Tag the result with its tab: right after a switch, the previous tab's data is still held for one render.
  const fetched = useFetch(async () => ({ tab, report: await api<GstReport | Pnl | Stock>(`/reports/${tab}`, { query }) }), [tab, from, to]);
  const { error } = fetched;
  const data = fetched.data?.tab === tab ? fetched.data.report : null;
  const loading = fetched.loading || (!data && !error);
  const suffix = `${from}_to_${to}`;

  return (
    <>
      <PageHeader title="Reports" />
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          {TABS.map((t) => (
            <button key={t.key} onClick={() => setTab(t.key)} className={cx("rounded-md px-4 py-1.5 text-sm font-medium", tab === t.key ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-50")}>
              {t.label}
            </button>
          ))}
        </div>
        {tab !== "stock" && (
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Input type="date" className="w-auto" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From date" /> to
            <Input type="date" className="w-auto" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To date" />
          </div>
        )}
      </div>

      {loading ? <Spinner /> : error || !data ? <ErrorNote message={error} /> : tab === "gst" ? (() => {
        const d = data as GstReport;
        return (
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
        );
      })() : tab === "pnl" ? (() => {
        const d = data as Pnl;
        const row = (label: string, value: number, strong = false, indent = false) => (
          <div className={cx("flex justify-between py-2.5", strong && "font-semibold text-slate-900", indent && "pl-4 text-slate-600")}>
            <span>{label}</span><span className="tabular-nums">{inr(value)}</span>
          </div>
        );
        return (
          <Card className="max-w-2xl p-6">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold text-slate-900">Profit & loss</h2>
              <Button size="sm" variant="secondary" onClick={() => downloadCsv(`pnl_${suffix}.csv`, [["Line", "Amount"], ["Sales", d.sales], ["Purchases", d.purchases], ["Gross profit", d.gross_profit], ...d.expenses.map((e) => [`Expense: ${e.category}`, e.amount]), ["Net profit", d.net_profit]])}>
                <Download className="size-3.5" /> CSV
              </Button>
            </div>
            <div className="mt-4 divide-y divide-slate-100 text-sm">
              {row("Sales (excl. GST)", d.sales)}
              {row("Less: purchases (excl. GST)", -d.purchases)}
              {row("Gross profit", d.gross_profit, true)}
              {d.expenses.map((e) => <div key={e.category}>{row(e.category, -e.amount, false, true)}</div>)}
              {row("Total expenses", -d.expense_total)}
              <div className={cx("flex justify-between py-3 text-lg font-bold", d.net_profit >= 0 ? "text-emerald-700" : "text-red-600")}>
                <span>{d.net_profit >= 0 ? "Net profit" : "Net loss"}</span><span className="tabular-nums">{inr(Math.abs(d.net_profit))}</span>
              </div>
            </div>
            <p className="mt-2 text-xs text-slate-500">Simple view: purchases are counted when billed, not when the stock is sold.</p>
          </Card>
        );
      })() : (() => {
        const d = data as Stock;
        return (
          <Card>
            <div className="flex items-center justify-between px-5 py-4">
              <div>
                <h2 className="font-semibold text-slate-900">Stock summary</h2>
                <p className="text-sm text-slate-500">Closing value {inr(d.total_value)} at purchase price</p>
              </div>
              <Button size="sm" variant="secondary" onClick={() => downloadCsv(`stock_${isoDate()}.csv`, [["Item", "Qty", "Unit", "Purchase price", "Sale price", "Value"], ...d.items.map((i) => [i.name, i.stock_qty, i.unit, i.purchase_price, i.sale_price, i.value])])}>
                <Download className="size-3.5" /> CSV
              </Button>
            </div>
            <Table>
              <thead><tr><th>Item</th><th className="text-right!">Qty</th><th className="text-right!">Purchase price</th><th className="text-right!">Sale price</th><th className="text-right!">Stock value</th></tr></thead>
              <tbody>
                {d.items.map((i) => (
                  <tr key={i.id}>
                    <td className="font-medium text-slate-900">{i.name}</td>
                    <td className={cx("text-right tabular-nums", i.low && "font-medium text-red-600")}>{num(i.stock_qty)} {i.unit}</td>
                    <td className="text-right tabular-nums">{inr(i.purchase_price)}</td>
                    <td className="text-right tabular-nums">{inr(i.sale_price)}</td>
                    <td className="text-right tabular-nums">{inr(i.value)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Card>
        );
      })()}
    </>
  );
}
