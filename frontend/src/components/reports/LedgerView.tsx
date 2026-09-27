import { Select, Table } from "../ui";
import { api } from "../../lib/api";
import { downloadCsv, drcr, fmtDate, inr } from "../../lib/format";
import { useFetch } from "../../lib/hooks";
import type { Account, AccountType } from "../../lib/types";
import { TYPE_LABEL } from "../AccountModal";
import { Loading, ReportCard, SourceRef } from "./common";

interface Ledger {
  account: { id: number; name: string; type: string; subtype: string | null };
  opening: number; closing: number; total_debit: number; total_credit: number;
  entries: { date: string | null; kind: string; ref: string | null; narration: string; against: string | null; party: string | null; source: string | null; source_id: number | null; debit: number; credit: number; balance: number }[];
}

export default function LedgerView({ from, to, accountId, onAccount }: { from: string; to: string; accountId: string; onAccount: (id: string) => void }) {
  const accounts = useFetch(() => api<Account[]>("/accounts"));
  const id = accountId || String(accounts.data?.find((a) => a.system_key === "cash")?.id ?? "");
  const { data, error } = useFetch(
    () => (id ? api<Ledger>(`/reports/ledger/${id}`, { query: { date_from: from, date_to: to } }) : Promise.resolve(null)),
    [id, from, to],
  );
  const types = [...new Set(accounts.data?.map((a) => a.type))] as AccountType[];

  return (
    <div className="space-y-4">
      <Select className="w-auto min-w-64" value={id} onChange={(e) => onAccount(e.target.value)} aria-label="Account">
        {types.map((t) => (
          <optgroup key={t} label={TYPE_LABEL[t]}>
            {accounts.data!.filter((a) => a.type === t).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </optgroup>
        ))}
      </Select>
      <Loading data={data && String(data.account.id) === id ? data : null} error={error}>
        {(d) => (
          <ReportCard title={`${d.account.name} ledger`} subtitle={`${fmtDate(from)} to ${fmtDate(to)} · Closing ${drcr(d.closing)}`}
            onExport={() => downloadCsv(`ledger-${d.account.name}_${from}_to_${to}.csv`, [
              ["Date", "Voucher", "Ref", "Particulars", "Debit", "Credit", "Balance"],
              ["", "", "", "Opening balance", "", "", d.opening],
              ...d.entries.map((e) => [e.date ?? "Opening", e.kind, e.ref, [e.party, e.against].filter(Boolean).join(" / ") || e.narration, e.debit || "", e.credit || "", e.balance]),
            ])}>
            <Table>
              <thead><tr><th>Date</th><th>Voucher</th><th>Particulars</th><th className="text-right!">Debit</th><th className="text-right!">Credit</th><th className="text-right!">Balance</th></tr></thead>
              <tbody>
                <tr className="bg-slate-50/70 font-medium"><td colSpan={5}>Opening balance</td><td className="text-right tabular-nums">{drcr(d.opening)}</td></tr>
                {d.entries.map((e, i) => (
                  <tr key={i} className="align-top">
                    <td className="whitespace-nowrap text-slate-500">{e.date ? fmtDate(e.date) : "Opening"}</td>
                    <td className="whitespace-nowrap">{e.kind} <SourceRef source={e.source} id={e.source_id} text={e.ref} /></td>
                    <td>
                      <p className="text-slate-800">{e.party ?? e.against ?? "—"}</p>
                      <p className="text-xs text-slate-500">{e.narration}</p>
                    </td>
                    <td className="text-right tabular-nums">{e.debit ? inr(e.debit) : ""}</td>
                    <td className="text-right tabular-nums">{e.credit ? inr(e.credit) : ""}</td>
                    <td className="whitespace-nowrap text-right tabular-nums">{drcr(e.balance)}</td>
                  </tr>
                ))}
                <tr className="bg-slate-50 font-semibold">
                  <td colSpan={3}>Closing balance</td>
                  <td className="text-right tabular-nums">{inr(d.total_debit)}</td>
                  <td className="text-right tabular-nums">{inr(d.total_credit)}</td>
                  <td className="whitespace-nowrap text-right tabular-nums">{drcr(d.closing)}</td>
                </tr>
              </tbody>
            </Table>
          </ReportCard>
        )}
      </Loading>
    </div>
  );
}
