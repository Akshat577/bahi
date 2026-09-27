import { Download, FileText, Plus, Search } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Badge, Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { downloadCsv, fmtDate, inr } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { InvoiceSummary, InvoiceType } from "../lib/types";

/** `settles`: the document carries its own balance and takes payments (notes settle through the party). */
export const DOC = {
  sale: { title: "Sale Invoices", one: "Sale invoice", path: "/app/sales", paid: "Received", statuses: ["paid", "partial", "unpaid", "overdue"], settles: true },
  purchase: { title: "Purchase Bills", one: "Purchase bill", path: "/app/purchases", paid: "Paid", statuses: ["paid", "partial", "unpaid", "overdue"], settles: true },
  estimate: { title: "Estimates", one: "Estimate", path: "/app/estimates", paid: "", statuses: ["open", "converted"], settles: false },
  credit_note: { title: "Credit Notes", one: "Credit note", path: "/app/credit-notes", paid: "", statuses: [], settles: false },
  debit_note: { title: "Debit Notes", one: "Debit note", path: "/app/debit-notes", paid: "", statuses: [], settles: false },
} as const;

export default function InvoiceList({ type }: { type: InvoiceType }) {
  const doc = DOC[type];
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const { data, error, loading } = useFetch(
    () => api<InvoiceSummary[]>("/invoices", { query: { type, q, status, date_from: from, date_to: to } }),
    [type, q, status, from, to],
  );

  const rows = data ?? [];
  const total = rows.reduce((s, r) => s + r.total, 0);
  const paid = rows.reduce((s, r) => s + r.amount_paid, 0);

  const exportCsv = () =>
    downloadCsv(`${type}-invoices.csv`, [
      ["Date", "Number", "Party", "Total", "Paid", "Balance", "Status"],
      ...rows.map((r) => [r.date, r.number, r.party_name, r.total, r.amount_paid, r.balance_due, r.status]),
    ]);

  return (
    <>
      <PageHeader
        title={doc.title}
        actions={
          <>
            <Button variant="secondary" onClick={exportCsv} disabled={!rows.length}><Download className="size-4" /> Export</Button>
            <Link to={`${doc.path}/new`}><Button><Plus className="size-4" /> New {doc.one.toLowerCase()}</Button></Link>
          </>
        }
      />
      <div className="mb-5 grid gap-4 sm:grid-cols-3">
        <StatCard label="Total" value={inr(total)} tone="blue" sub={`${rows.length} document${rows.length === 1 ? "" : "s"}`} />
        {doc.settles && (
          <>
            <StatCard label={doc.paid} value={inr(paid)} tone="green" />
            <StatCard label="Balance" value={inr(total - paid)} tone={total - paid > 0 ? "red" : "slate"} />
          </>
        )}
      </div>
      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 p-4">
          <div className="relative min-w-0 flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-slate-400" />
            <Input className="pl-9" placeholder="Search number or party" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {doc.statuses.length > 0 && <Select className="w-auto" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {doc.statuses.map((s) => <option key={s} value={s} className="capitalize">{s[0].toUpperCase() + s.slice(1)}</option>)}
          </Select>}
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Input type="date" className="w-auto" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From date" />
            to
            <Input type="date" className="w-auto" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To date" />
          </div>
        </div>
        {loading && !data ? <Spinner /> : error ? <div className="p-4"><ErrorNote message={error} /></div> : rows.length === 0 ? (
          <Empty icon={<FileText className="size-6" />} title={`No ${doc.title.toLowerCase()} found`}>
            <Link to={`${doc.path}/new`} className="text-brand-700 hover:underline">Create one now</Link>
          </Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <th>Date</th><th>Number</th><th>Party</th>{!doc.settles && type !== "estimate" && <th>Against</th>}<th className="text-right!">Total</th>
                {doc.settles && <th className="text-right!">Balance</th>}
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/app/invoices/${r.id}`)}>
                  <td className="whitespace-nowrap text-slate-500">{fmtDate(r.date)}</td>
                  <td className="font-medium text-slate-900">{r.number}</td>
                  <td>{r.party_name}</td>
                  {!doc.settles && type !== "estimate" && <td className="text-slate-500">{r.against_number ?? "—"}</td>}
                  <td className="text-right tabular-nums">{inr(r.total)}</td>
                  {doc.settles && <td className="text-right tabular-nums">{r.balance_due > 0 ? inr(r.balance_due) : "—"}</td>}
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
