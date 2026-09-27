import { Fragment, useState } from "react";
import { Badge, Empty, Select, Table } from "../ui";
import { api } from "../../lib/api";
import { downloadCsv, fmtDate, inr } from "../../lib/format";
import { useFetch } from "../../lib/hooks";
import { Loading, ReportCard, SourceRef } from "./common";

interface Voucher {
  date: string | null; kind: string; ref: string | null; narration: string; source: string | null; source_id: number | null; total: number;
  lines: { account_id: number; account: string; party: string | null; debit: number; credit: number }[];
}
const KINDS = ["Sale", "Purchase", "Receipt", "Payment", "Expense", "Journal"];
const TONE: Record<string, string> = { Sale: "open", Purchase: "out", Receipt: "in", Payment: "partial", Expense: "overdue", Journal: "converted", Opening: "unpaid" };

export default function DayBookView({ from, to }: { from: string; to: string }) {
  const [kind, setKind] = useState("");
  const { data, error } = useFetch(() => api<Voucher[]>("/reports/day-book", { query: { date_from: from, date_to: to, kind } }), [from, to, kind]);
  return (
    <Loading data={data} error={error}>
      {(d) => (
        <ReportCard title="Day book" subtitle="Every transaction as a journal entry: what was debited and what was credited"
          onExport={() => downloadCsv(`day-book_${from}_to_${to}.csv`, [
            ["Date", "Voucher", "Ref", "Narration", "Account", "Party", "Debit", "Credit"],
            ...d.flatMap((v) => v.lines.map((l) => [v.date ?? "Opening", v.kind, v.ref, v.narration, l.account, l.party, l.debit || "", l.credit || ""])),
          ])}>
          <div className="px-5 pb-3">
            <Select className="w-auto" value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">All vouchers</option>
              {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
            </Select>
          </div>
          {d.length === 0 ? <Empty title="No entries in this period" /> : (
            <Table>
              <thead><tr><th>Date</th><th>Voucher</th><th>Particulars</th><th className="text-right!">Debit</th><th className="text-right!">Credit</th></tr></thead>
              <tbody>
                {d.map((v, i) => (
                  <Fragment key={i}>
                    <tr className="bg-slate-50/70">
                      <td className="whitespace-nowrap text-slate-500">{v.date ? fmtDate(v.date) : "Opening"}</td>
                      <td className="whitespace-nowrap"><Badge tone={TONE[v.kind] ?? "unpaid"}>{v.kind}</Badge> <SourceRef source={v.source} id={v.source_id} text={v.ref} /></td>
                      <td className="text-slate-600" colSpan={3}>{v.narration}</td>
                    </tr>
                    {v.lines.map((l, j) => (
                      <tr key={j} className="border-t-0!">
                        <td /><td />
                        <td className={l.credit ? "pl-10! text-slate-600" : "text-slate-800"}>
                          {l.credit ? "To " : ""}{l.account}{l.party && <span className="text-slate-400"> · {l.party}</span>}
                        </td>
                        <td className="text-right tabular-nums">{l.debit ? inr(l.debit) : ""}</td>
                        <td className="text-right tabular-nums">{l.credit ? inr(l.credit) : ""}</td>
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </Table>
          )}
        </ReportCard>
      )}
    </Loading>
  );
}
