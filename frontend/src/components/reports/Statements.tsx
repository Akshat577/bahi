import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Card, cx, Table } from "../ui";
import { api } from "../../lib/api";
import { downloadCsv, fmtDate, inr } from "../../lib/format";
import { useFetch } from "../../lib/hooks";
import { BalancedNote, Loading, ReportCard } from "./common";

interface Named { account_id: number | null; name: string; amount: number }

const ledgerLink = (id: number | null) => (id ? `/app/reports?tab=ledger&account=${id}` : null);

function Row({ label, value, to, strong, indent, muted }: { label: ReactNode; value: number; to?: string | null; strong?: boolean; indent?: boolean; muted?: boolean }) {
  return (
    <div className={cx("flex justify-between gap-4 py-2", strong && "font-semibold text-slate-900", indent && "pl-4", muted && "text-slate-500")}>
      <span>{to ? <Link to={to} className="hover:text-brand-700 hover:underline">{label}</Link> : label}</span>
      <span className="tabular-nums">{inr(value)}</span>
    </div>
  );
}

// --- Profit & loss ---

interface Pnl {
  sales: number; sales_returns: number; net_sales: number; opening_stock: number; purchases: number;
  purchase_returns: number; net_purchases: number; closing_stock: number; gross_profit: number;
  other_income: Named[]; other_income_total: number; expenses: Named[]; expense_total: number; net_profit: number;
}

export function PnlView({ from, to }: { from: string; to: string }) {
  const { data, error } = useFetch(() => api<Pnl>("/reports/pnl", { query: { date_from: from, date_to: to } }), [from, to]);
  return (
    <Loading data={data} error={error}>
      {(d) => (
        <ReportCard className="max-w-3xl" title="Profit & loss statement" subtitle={`${fmtDate(from)} to ${fmtDate(to)}`}
          onExport={() => downloadCsv(`pnl_${from}_to_${to}.csv`, [
            ["Line", "Amount"], ["Sales", d.sales], ["Sales returns", -d.sales_returns], ["Opening stock", -d.opening_stock],
            ["Purchases", -d.purchases], ["Purchase returns", d.purchase_returns],
            ["Closing stock", d.closing_stock], ["Gross profit", d.gross_profit],
            ...d.other_income.map((x) => [`Income: ${x.name}`, x.amount]), ...d.expenses.map((x) => [`Expense: ${x.name}`, -x.amount]),
            ["Net profit", d.net_profit],
          ])}>
          <div className="divide-y divide-slate-100 px-5 pb-5 text-sm">
            <p className="pb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">Trading account</p>
            <Row label="Sales (excl. GST)" value={d.sales} />
            {d.sales_returns !== 0 && <Row label="Less: sales returns" value={-d.sales_returns} indent muted />}
            <Row label="Less: opening stock" value={-d.opening_stock} indent muted />
            <Row label="Less: purchases (excl. GST)" value={-d.purchases} indent muted />
            {d.purchase_returns !== 0 && <Row label="Add: purchase returns" value={d.purchase_returns} indent muted />}
            <Row label="Add: closing stock" value={d.closing_stock} indent muted />
            <Row label={d.gross_profit >= 0 ? "Gross profit" : "Gross loss"} value={d.gross_profit} strong />
            {d.other_income.length > 0 && <p className="pt-4 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">Other income</p>}
            {d.other_income.map((x) => <Row key={x.name} label={x.name} value={x.amount} to={ledgerLink(x.account_id)} indent />)}
            <p className="pt-4 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">Indirect expenses</p>
            {d.expenses.length === 0 && <p className="py-2 pl-4 text-slate-400">None in this period</p>}
            {d.expenses.map((x) => <Row key={x.name} label={x.name} value={-x.amount} to={ledgerLink(x.account_id)} indent />)}
            <Row label="Total expenses" value={-d.expense_total} muted />
            <div className={cx("flex justify-between py-3 text-lg font-bold", d.net_profit >= 0 ? "text-emerald-700" : "text-red-600")}>
              <span>{d.net_profit >= 0 ? "Net profit" : "Net loss"}</span><span className="tabular-nums">{inr(Math.abs(d.net_profit))}</span>
            </div>
            <p className="pt-2 text-xs text-slate-500">Stock is valued at each item's purchase price. Purchases are expensed and adjusted by opening and closing stock.</p>
          </div>
        </ReportCard>
      )}
    </Loading>
  );
}

// --- Balance sheet ---

interface Group { group: string; rows: Named[]; total: number }
interface BalanceSheet { as_of: string; assets: Group[]; liabilities: Group[]; total_assets: number; total_liabilities: number; balanced: boolean }

function Side({ title, groups, total }: { title: string; groups: Group[]; total: number }) {
  return (
    <Card className="flex flex-col">
      <h3 className="border-b border-slate-200 px-5 py-3 font-semibold text-slate-900">{title}</h3>
      <div className="flex-1 space-y-4 px-5 py-4 text-sm">
        {groups.map((g) => (
          <div key={g.group}>
            <div className="flex justify-between font-medium text-slate-800"><span>{g.group}</span><span className="tabular-nums">{inr(g.total)}</span></div>
            {g.rows.map((r) => {
              const to = ledgerLink(r.account_id);
              return (
                <div key={r.name} className="flex justify-between py-1 pl-4 text-slate-500">
                  {to ? <Link to={to} className="hover:text-brand-700 hover:underline">{r.name}</Link> : <span>{r.name}</span>}
                  <span className="tabular-nums">{inr(r.amount)}</span>
                </div>
              );
            })}
          </div>
        ))}
      </div>
      <div className="flex justify-between border-t-2 border-slate-800 px-5 py-3 font-bold text-slate-900"><span>Total</span><span className="tabular-nums">{inr(total)}</span></div>
    </Card>
  );
}

export function BalanceSheetView({ asOf }: { asOf: string }) {
  const { data, error } = useFetch(() => api<BalanceSheet>("/reports/balance-sheet", { query: { as_of: asOf } }), [asOf]);
  return (
    <Loading data={data} error={error}>
      {(d) => (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-slate-600">Balance sheet as on <span className="font-medium text-slate-900">{fmtDate(d.as_of)}</span></p>
            <BalancedNote ok={d.balanced} what="Assets and liabilities" />
          </div>
          <div className="grid gap-5 lg:grid-cols-2">
            <Side title="Liabilities & capital" groups={d.liabilities} total={d.total_liabilities} />
            <Side title="Assets" groups={d.assets} total={d.total_assets} />
          </div>
          <button className="text-sm font-medium text-brand-700 hover:underline" onClick={() => downloadCsv(`balance-sheet_${d.as_of}.csv`, [
            ["Side", "Group", "Account", "Amount"],
            ...d.liabilities.flatMap((g) => g.rows.map((r) => ["Liabilities & capital", g.group, r.name, r.amount])),
            ...d.assets.flatMap((g) => g.rows.map((r) => ["Assets", g.group, r.name, r.amount])),
          ])}>Download CSV</button>
        </div>
      )}
    </Loading>
  );
}

// --- Trial balance ---

interface TrialBalance {
  as_of: string; rows: { account_id: number; name: string; type: string; debit: number; credit: number }[];
  total_debit: number; total_credit: number; balanced: boolean; closing_stock: number; opening_stock: number;
}

export function TrialBalanceView({ asOf }: { asOf: string }) {
  const { data, error } = useFetch(() => api<TrialBalance>("/reports/trial-balance", { query: { as_of: asOf } }), [asOf]);
  return (
    <Loading data={data} error={error}>
      {(d) => (
        <ReportCard title="Trial balance" subtitle={<>As on {fmtDate(d.as_of)} · <BalancedNote ok={d.balanced} what="Debits and credits" /></>}
          onExport={() => downloadCsv(`trial-balance_${d.as_of}.csv`, [["Account", "Group", "Debit", "Credit"], ...d.rows.map((r) => [r.name, r.type, r.debit || "", r.credit || ""]), ["Total", "", d.total_debit, d.total_credit]])}>
          <Table>
            <thead><tr><th>Account</th><th>Group</th><th className="text-right!">Debit</th><th className="text-right!">Credit</th></tr></thead>
            <tbody>
              {d.rows.map((r) => (
                <tr key={r.account_id} className="hover:bg-slate-50">
                  <td><Link to={ledgerLink(r.account_id)!} className="font-medium text-slate-900 hover:text-brand-700 hover:underline">{r.name}</Link></td>
                  <td className="capitalize text-slate-500">{r.type}</td>
                  <td className="text-right tabular-nums">{r.debit ? inr(r.debit) : ""}</td>
                  <td className="text-right tabular-nums">{r.credit ? inr(r.credit) : ""}</td>
                </tr>
              ))}
              <tr className="bg-slate-50 font-semibold">
                <td colSpan={2}>Total</td>
                <td className="text-right tabular-nums">{inr(d.total_debit)}</td>
                <td className="text-right tabular-nums">{inr(d.total_credit)}</td>
              </tr>
            </tbody>
          </Table>
          <p className="px-5 py-3 text-xs text-slate-500">
            Stock is valued outside the ledger: opening {inr(d.opening_stock)}, closing {inr(d.closing_stock)} (see balance sheet).
          </p>
        </ReportCard>
      )}
    </Loading>
  );
}
