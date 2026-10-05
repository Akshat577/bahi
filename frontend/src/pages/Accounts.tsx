import { BookOpen, Landmark, Pencil, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import AccountModal, { TYPE_LABEL } from "../components/AccountModal";
import JournalModal from "../components/JournalModal";
import { Button, Card, cx, Empty, ErrorNote, Input, PageHeader, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { drcr, fmtDate, inr } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Account, AccountType, JournalEntry, Party } from "../lib/types";
import { usePageAction } from "../lib/shortcuts";

const TYPES: AccountType[] = ["asset", "liability", "equity", "income", "expense"];

function KindTag({ a }: { a: Account }) {
  const label = a.subtype === "cash" ? "Cash" : a.subtype === "bank" ? "Bank" : a.is_system ? "System" : null;
  if (!label) return null;
  return <span className={cx("ml-2 rounded px-1.5 py-0.5 text-[11px] font-medium", a.subtype ? "bg-brand-50 text-brand-700" : "bg-slate-100 text-slate-500")}>{label}</span>;
}

function ChartOfAccounts({ accounts, reload }: { accounts: Account[]; reload: () => void }) {
  const [editing, setEditing] = useState<Account | null | undefined>(undefined);
  usePageAction("create", () => setEditing(null));
  const [error, setError] = useState<string | null>(null);

  const remove = async (a: Account) => {
    if (!confirm(`Delete ${a.name}?`)) return;
    try {
      await api(`/accounts/${a.id}`, { method: "DELETE" });
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const money = accounts.filter((a) => a.subtype === "cash" || a.subtype === "bank");
  return (
    <>
      <div className="mb-5 grid gap-4 sm:grid-cols-3">
        <StatCard label="Cash in hand" value={inr(money.filter((a) => a.subtype === "cash").reduce((s, a) => s + a.balance, 0))} tone="green" />
        <StatCard label="Bank balance" value={inr(money.filter((a) => a.subtype === "bank").reduce((s, a) => s + a.balance, 0))} tone="blue" sub={`${money.filter((a) => a.subtype === "bank").length} bank account(s)`} />
        <Card className="flex items-center justify-between gap-3 p-4">
          <p className="text-sm text-slate-500">Add a bank, loan, asset or expense head.</p>
          <Button onClick={() => setEditing(null)}><Plus className="size-4" /> Account</Button>
        </Card>
      </div>
      <ErrorNote message={error} />
      <div className="space-y-5">
        {TYPES.map((type) => {
          const list = accounts.filter((a) => a.type === type);
          if (!list.length) return null;
          return (
            <Card key={type}>
              <h2 className="px-5 pt-4 pb-2 font-semibold text-slate-900">{TYPE_LABEL[type]}</h2>
              <Table>
                <thead><tr><th>Account</th><th className="text-right!">Opening</th><th className="text-right!">Balance today</th><th /></tr></thead>
                <tbody>
                  {list.map((a) => (
                    <tr key={a.id} className="hover:bg-slate-50">
                      <td>
                        <Link to={`/app/reports?tab=ledger&account=${a.id}`} className="font-medium text-slate-900 hover:text-brand-700 hover:underline">{a.name}</Link>
                        <KindTag a={a} />
                        {a.details && <p className="text-xs text-slate-500">{a.details}</p>}
                      </td>
                      <td className="text-right tabular-nums text-slate-500">{a.opening_balance ? drcr(a.opening_balance) : "—"}</td>
                      <td className="text-right font-medium tabular-nums">{drcr(a.balance)}</td>
                      <td className="whitespace-nowrap text-right">
                        <Link to={`/app/reports?tab=ledger&account=${a.id}`} className="mr-1 inline-flex rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" title="Ledger" aria-label="Ledger"><BookOpen className="size-4" /></Link>
                        <button className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" onClick={() => setEditing(a)} aria-label="Edit"><Pencil className="size-4" /></button>
                        {!a.is_system && <button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => remove(a)} aria-label="Delete"><Trash2 className="size-4" /></button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </Card>
          );
        })}
      </div>
      <AccountModal open={editing !== undefined} onClose={() => setEditing(undefined)} onSaved={reload} account={editing} />
    </>
  );
}

function JournalVouchers({ accounts }: { accounts: Account[] }) {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [editing, setEditing] = useState<JournalEntry | null | undefined>(undefined);
  const [params, setParams] = useSearchParams();
  usePageAction("create", () => setEditing(null));
  // F7 (journal) and F4 (contra) arrive here with ?new=1.
  useEffect(() => {
    if (params.get("new")) {
      setEditing(null);
      setParams({ tab: "journal" }, { replace: true });
    }
  }, [params, setParams]);
  const [error, setError] = useState<string | null>(null);
  const { data, error: loadError, loading, reload } = useFetch(() => api<JournalEntry[]>("/journals", { query: { date_from: from, date_to: to } }), [from, to]);
  const parties = useFetch(() => api<Party[]>("/parties"));

  const remove = async (j: JournalEntry) => {
    if (!confirm(`Delete ${j.number}?`)) return;
    try {
      await api(`/journals/${j.id}`, { method: "DELETE" });
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <>
      <div className="mb-4 rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600">
        Sales, purchases, payments and expenses post to the books on their own. Use journal entries for everything else:
        capital introduced, cash deposited into bank, loans, depreciation, or writing off a balance.
      </div>
      <ErrorNote message={error} />
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Input type="date" className="w-auto" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From date" /> to
            <Input type="date" className="w-auto" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To date" />
          </div>
          <Button onClick={() => setEditing(null)}><Plus className="size-4" /> New journal entry</Button>
        </div>
        {loading && !data ? <Spinner /> : loadError ? <div className="p-4"><ErrorNote message={loadError} /></div> : !data?.length ? (
          <Empty icon={<Landmark className="size-6" />} title="No journal entries yet" />
        ) : (
          <Table>
            <thead><tr><th>Date</th><th>Voucher</th><th>Particulars</th><th className="text-right!">Amount</th><th /></tr></thead>
            <tbody>
              {data.map((j) => (
                <tr key={j.id} className="align-top hover:bg-slate-50">
                  <td className="whitespace-nowrap text-slate-500">{fmtDate(j.date)}</td>
                  <td className="whitespace-nowrap font-medium text-slate-900">{j.number}</td>
                  <td>
                    {j.narration && <p className="mb-1 text-slate-700">{j.narration}</p>}
                    {j.lines.map((l) => (
                      <p key={l.id} className={cx("text-xs", l.credit ? "pl-6 text-slate-500" : "text-slate-600")}>
                        {l.debit ? "Dr" : "To"} {l.account_name}{l.party_name ? ` (${l.party_name})` : ""} · {inr(l.debit || l.credit)}
                      </p>
                    ))}
                  </td>
                  <td className="text-right font-medium tabular-nums">{inr(j.total)}</td>
                  <td className="whitespace-nowrap text-right">
                    <button className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" onClick={() => setEditing(j)} aria-label="Edit"><Pencil className="size-4" /></button>
                    <button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => remove(j)} aria-label="Delete"><Trash2 className="size-4" /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <JournalModal open={editing !== undefined} onClose={() => setEditing(undefined)} onSaved={reload} entry={editing} accounts={accounts} parties={parties.data ?? []} />
    </>
  );
}

export default function Accounts() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "journal" ? "journal" : "chart";
  const { data, error, loading, reload } = useFetch(() => api<Account[]>("/accounts"));

  return (
    <>
      <PageHeader title="Accounts" subtitle="Chart of accounts, cash & bank, and journal entries" />
      <div className="mb-5 inline-flex rounded-lg border border-slate-200 bg-white p-1">
        {([["chart", "Chart of accounts"], ["journal", "Journal entries"]] as const).map(([key, label]) => (
          <button key={key} onClick={() => setParams({ tab: key })} className={cx("rounded-md px-4 py-1.5 text-sm font-medium", tab === key ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-50")}>
            {label}
          </button>
        ))}
      </div>
      {loading && !data ? <Spinner /> : error || !data ? <ErrorNote message={error} /> : tab === "chart"
        ? <ChartOfAccounts accounts={data} reload={reload} />
        : <JournalVouchers accounts={data} />}
    </>
  );
}
