import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import AgingView from "../components/reports/AgingView";
import CashBankView from "../components/reports/CashBankView";
import DayBookView from "../components/reports/DayBookView";
import GstView from "../components/reports/GstView";
import LedgerView from "../components/reports/LedgerView";
import { BalanceSheetView, PnlView, TrialBalanceView } from "../components/reports/Statements";
import StockView from "../components/reports/StockView";
import { cx, Input, PageHeader, Select } from "../components/ui";
import { financialYear, isoDate, monthStart } from "../lib/format";

const TABS = [
  { key: "pnl", label: "Profit & loss", dates: "period" },
  { key: "aging", label: "Aging", dates: "none" },
  { key: "bs", label: "Balance sheet", dates: "asof" },
  { key: "cash", label: "Cash & bank", dates: "period" },
  { key: "daybook", label: "Day book", dates: "period" },
  { key: "ledger", label: "Ledger", dates: "period" },
  { key: "tb", label: "Trial balance", dates: "asof" },
  { key: "gst", label: "GST summary", dates: "period" },
  { key: "stock", label: "Stock summary", dates: "none" },
] as const;
type Tab = (typeof TABS)[number]["key"];

function presets() {
  const now = new Date();
  const lastMonthEnd = new Date(now.getFullYear(), now.getMonth(), 0);
  return {
    month: { label: "This month", from: monthStart(), to: isoDate() },
    last_month: { label: "Last month", from: monthStart(lastMonthEnd), to: isoDate(lastMonthEnd) },
    fy: { label: "This financial year", ...financialYear(now) },
    last_fy: { label: "Last financial year", ...financialYear(now, -1) },
  };
}

export default function Reports() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.key === params.get("tab"))?.key ?? "pnl") as Tab;
  const dates = TABS.find((t) => t.key === tab)!.dates;
  const ranges = presets();
  const [preset, setPreset] = useState<keyof typeof ranges | "custom">("fy");
  const [from, setFrom] = useState(ranges.fy.from);
  const [to, setTo] = useState(ranges.fy.to);
  const [asOf, setAsOf] = useState(isoDate());

  const pickPreset = (key: string) => {
    setPreset(key as typeof preset);
    if (key in ranges) {
      const r = ranges[key as keyof typeof ranges];
      setFrom(r.from);
      setTo(r.to);
    }
  };
  const go = (key: Tab, extra: Record<string, string> = {}) => setParams({ tab: key, ...extra });

  return (
    <>
      <PageHeader title="Reports" subtitle="Financial statements and books of account" />
      <div className="mb-5 overflow-x-auto">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          {TABS.map((t) => (
            <button key={t.key} onClick={() => go(t.key)} className={cx("whitespace-nowrap rounded-md px-3.5 py-1.5 text-sm font-medium", tab === t.key ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-50")}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {dates !== "none" && (
        <div className="mb-5 flex flex-wrap items-center gap-2 text-sm text-slate-500">
          {dates === "period" ? (
            <>
              <Select className="w-auto" value={preset} onChange={(e) => pickPreset(e.target.value)} aria-label="Period">
                {Object.entries(ranges).map(([k, r]) => <option key={k} value={k}>{r.label}</option>)}
                <option value="custom">Custom dates</option>
              </Select>
              <Input type="date" className="w-auto" value={from} onChange={(e) => { setPreset("custom"); setFrom(e.target.value); }} aria-label="From date" /> to
              <Input type="date" className="w-auto" value={to} onChange={(e) => { setPreset("custom"); setTo(e.target.value); }} aria-label="To date" />
            </>
          ) : (
            <>As on <Input type="date" className="w-auto" value={asOf} onChange={(e) => setAsOf(e.target.value)} aria-label="As on date" /></>
          )}
        </div>
      )}

      {tab === "pnl" && <PnlView from={from} to={to} />}
      {tab === "bs" && <BalanceSheetView asOf={asOf} />}
      {tab === "tb" && <TrialBalanceView asOf={asOf} />}
      {tab === "cash" && <CashBankView from={from} to={to} />}
      {tab === "daybook" && <DayBookView from={from} to={to} />}
      {tab === "ledger" && <LedgerView from={from} to={to} accountId={params.get("account") ?? ""} onAccount={(id) => go("ledger", { account: id })} />}
      {tab === "gst" && <GstView from={from} to={to} />}
      {tab === "stock" && <StockView />}
      {tab === "aging" && <AgingView />}
    </>
  );
}
