import { AlertTriangle, ArrowDownLeft, ArrowUpRight, Receipt, ShoppingCart, TrendingUp } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Card, Empty, ErrorNote, PageHeader, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, inr, num } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { InvoiceSummary } from "../lib/types";

interface DashboardData {
  receivable: number;
  payable: number;
  sales_month: number;
  purchases_month: number;
  expenses_month: number;
  received_month: number;
  trend: { month: string; sales: number; purchases: number }[];
  low_stock: { id: number; name: string; stock_qty: number; unit: string; low_stock_alert: number }[];
  recent: InvoiceSummary[];
}

const TYPE_LABEL = { sale: "Sale", purchase: "Purchase", estimate: "Estimate", credit_note: "Credit note", debit_note: "Debit note" };
const compact = (v: number) => (v >= 1e5 ? `${(v / 1e5).toFixed(1)}L` : v >= 1e3 ? `${(v / 1e3).toFixed(0)}k` : String(v));

export default function Dashboard() {
  const { business } = useAuth();
  const navigate = useNavigate();
  const { data, error, loading } = useFetch(() => api<DashboardData>("/reports/dashboard"));

  if (loading && !data) return <Spinner />;
  if (error || !data) return <ErrorNote message={error} />;

  const month = new Date().toLocaleDateString("en-IN", { month: "long" });
  return (
    <>
      <PageHeader title={`Namaste${business ? `, ${business.name}` : ""}`} subtitle={`Here's how ${month} is going.`} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="You'll receive" value={inr(data.receivable)} tone="green" icon={<ArrowDownLeft className="size-4" />} sub="Across all parties" />
        <StatCard label="You'll pay" value={inr(data.payable)} tone="red" icon={<ArrowUpRight className="size-4" />} sub="Across all parties" />
        <StatCard label={`Sales in ${month}`} value={inr(data.sales_month)} tone="blue" icon={<TrendingUp className="size-4" />} sub={`${inr(data.received_month)} received`} />
        <StatCard label={`Purchases & expenses`} value={inr(data.purchases_month + data.expenses_month)} tone="amber" icon={<ShoppingCart className="size-4" />} sub={`${inr(data.expenses_month)} in expenses`} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <h2 className="font-semibold text-slate-900">Sales vs purchases</h2>
          <p className="text-xs text-slate-500">Last 6 months, including tax</p>
          <div className="mt-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.trend} barGap={4}>
                <CartesianGrid vertical={false} stroke="#e2e8f0" />
                <XAxis dataKey="month" tickLine={false} axisLine={false} fontSize={12} stroke="#64748b" />
                <YAxis tickFormatter={compact} tickLine={false} axisLine={false} fontSize={12} stroke="#64748b" width={44} />
                <Tooltip formatter={(v) => inr(Number(v))} cursor={{ fill: "#f1f5f9" }} contentStyle={{ borderRadius: 8, borderColor: "#e2e8f0", fontSize: 13 }} />
                <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="sales" name="Sales" fill="#1d4ed8" radius={[4, 4, 0, 0]} maxBarSize={28} />
                <Bar dataKey="purchases" name="Purchases" fill="#f59e0b" radius={[4, 4, 0, 0]} maxBarSize={28} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2">
            <AlertTriangle className="size-4 text-amber-500" />
            <h2 className="font-semibold text-slate-900">Low stock</h2>
          </div>
          {data.low_stock.length === 0 ? (
            <p className="mt-6 text-sm text-slate-500">All items are well stocked.</p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100">
              {data.low_stock.map((i) => (
                <li key={i.id} className="flex items-center justify-between py-2.5 text-sm">
                  <span className="truncate pr-2 text-slate-700">{i.name}</span>
                  <span className={`shrink-0 font-medium tabular-nums ${i.stock_qty <= 0 ? "text-red-600" : "text-amber-600"}`}>
                    {num(i.stock_qty)} {i.unit}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <Link to="/app/items" className="mt-3 inline-block text-sm font-medium text-brand-700 hover:underline">Manage items →</Link>
        </Card>
      </div>

      <Card className="mt-6">
        <div className="flex items-center justify-between px-5 py-4">
          <h2 className="font-semibold text-slate-900">Recent transactions</h2>
          <Link to="/app/sales" className="text-sm font-medium text-brand-700 hover:underline">View all</Link>
        </div>
        {data.recent.length === 0 ? (
          <Empty icon={<Receipt className="size-6" />} title="No transactions yet">
            <Link to="/app/sales/new" className="text-brand-700 hover:underline">Create your first invoice</Link>
          </Empty>
        ) : (
          <Table>
            <thead><tr><th>Date</th><th>Type</th><th>Number</th><th>Party</th><th className="text-right!">Total</th><th>Status</th></tr></thead>
            <tbody>
              {data.recent.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/app/invoices/${r.id}`)}>
                  <td className="whitespace-nowrap text-slate-500">{fmtDate(r.date)}</td>
                  <td>{TYPE_LABEL[r.type]}</td>
                  <td className="font-medium text-slate-900">{r.number}</td>
                  <td>{r.party_name}</td>
                  <td className="text-right tabular-nums">{inr(r.total)}</td>
                  <td><Badge tone={r.status}>{r.status}</Badge></td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </>
  );
}
