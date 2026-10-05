import { ArrowRightLeft, Download, FileText, IndianRupee, Plus, Search, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import ScanBill from "../components/ScanBill";
import { Link, useNavigate } from "react-router-dom";
import { BulkPanel, divider, RowCheck, useBulk, useSelection } from "../components/bulk";
import { MODES } from "../components/PaymentModal";
import { Badge, Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, StatCard, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { downloadCsv, fmtDate, inr, isoDate } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Account, InvoiceSummary, InvoiceType, PaymentMode } from "../lib/types";
import { usePageAction } from "../lib/shortcuts";

/** `settles`: the document carries its own balance and takes payments (notes settle through the party). */
export const DOC = {
  sale: { title: "Sale Invoices", one: "Sale invoice", path: "/app/sales", paid: "Received", statuses: ["paid", "partial", "unpaid", "overdue"], settles: true },
  purchase: { title: "Purchase Bills", one: "Purchase bill", path: "/app/purchases", paid: "Paid", statuses: ["paid", "partial", "unpaid", "overdue"], settles: true },
  estimate: { title: "Estimates", one: "Estimate", path: "/app/estimates", paid: "", statuses: ["open", "converted"], settles: false },
  credit_note: { title: "Credit Notes", one: "Credit note", path: "/app/credit-notes", paid: "", statuses: [], settles: false },
  debit_note: { title: "Debit Notes", one: "Debit note", path: "/app/debit-notes", paid: "", statuses: [], settles: false },
} as const;

export default function InvoiceList({ type }: { type: InvoiceType }) {
  const goNew = useNavigate();
  const [scanError, setScanError] = useState<string | null>(null);
  usePageAction("create", () => goNew(`${DOC[type].path}/new`));
  const doc = DOC[type];
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const { data, error, loading, reload } = useFetch(
    () => api<InvoiceSummary[]>("/invoices", { query: { type, q, status, date_from: from, date_to: to } }),
    [type, q, status, from, to],
  );

  const rows = data ?? [];
  const total = rows.reduce((s, r) => s + r.total, 0);
  const { can } = useAuth();
  const area = type === "purchase" || type === "debit_note" ? "purchases" : "sales";
  const sel = useSelection();
  const bulk = useBulk(sel, reload);
  const clearSelection = sel.clear;
  useEffect(() => clearSelection(), [type, clearSelection]); // the same page serves every document type
  const [paidOn, setPaidOn] = useState(isoDate());
  const [payMode, setPayMode] = useState<PaymentMode>("bank");
  const [payAccount, setPayAccount] = useState("");
  const money = useFetch(() => (doc.settles && can("payments", "write") ? api<Account[]>("/accounts", { query: { kind: "cash_bank" } }) : Promise.resolve([])), [doc.settles]);
  const selectedRows = rows.filter((r) => sel.has(r.id));
  const unpaidSelected = selectedRows.filter((r) => r.balance_due > 0);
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
            {type === "purchase" && can("purchases", "write") && (
              <ScanBill onError={setScanError} onScanned={(scanned) => goNew("/app/purchases/new", { state: { scanned } })} />
            )}
            <Link to={`${doc.path}/new`}><Button><Plus className="size-4" /> New {doc.one.toLowerCase()}</Button></Link>
          </>
        }
      />
      {scanError && <div className="mb-4"><ErrorNote message={scanError} /></div>}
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
        {can(area, "write") && (
          <BulkPanel sel={sel} bulk={bulk} ids={rows.map((r) => r.id)} filtered={!!(q || status || from || to)} noun={doc.one.toLowerCase()}>
            {doc.settles && can("payments", "write") && (
              <>
                <span className="text-slate-500">Mark {unpaidSelected.length} as fully paid on</span>
                <Input type="date" className="w-auto" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} aria-label="Payment date" />
                <Select className="w-auto" value={payMode} onChange={(e) => setPayMode(e.target.value as PaymentMode)} aria-label="Payment mode">
                  {MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                </Select>
                <Select className="w-auto" value={payAccount} onChange={(e) => setPayAccount(e.target.value)} aria-label="Cash or bank account">
                  <option value="">{payMode === "cash" ? "Cash in hand" : "Main bank"} (default)</option>
                  {money.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </Select>
                <Button size="sm" disabled={bulk.busy || !unpaidSelected.length}
                  onClick={() => bulk.run("/invoices/bulk", { action: "mark_paid", paid_on: paidOn, mode: payMode, account_id: payAccount ? Number(payAccount) : null }, "Marked paid")}>
                  <IndianRupee className="size-3.5" /> Mark paid ({inr(unpaidSelected.reduce((t, r) => t + r.balance_due, 0))})
                </Button>
                {divider}
              </>
            )}
            {type === "estimate" && (
              <>
                <Button size="sm" disabled={bulk.busy} onClick={() => bulk.run("/invoices/bulk", { action: "convert" }, "Converted")}>
                  <ArrowRightLeft className="size-3.5" /> Convert to sale invoices
                </Button>
                {divider}
              </>
            )}
            <Button size="sm" variant="secondary" onClick={() => downloadCsv(`${type}-selected.csv`, [
              ["Date", "Number", "Party", "Total", "Paid", "Balance", "Status"],
              ...selectedRows.map((r) => [r.date, r.number, r.party_name, r.total, r.amount_paid, r.balance_due, r.status]),
            ])}><Download className="size-3.5" /> Export</Button>
            {can(area, "full") && (
              <Button size="sm" variant="danger" disabled={bulk.busy}
                onClick={() => confirm(`Delete ${sel.count} ${doc.title.toLowerCase()}? Their stock and payments are reversed.`) && bulk.run("/invoices/bulk", { action: "delete" }, "Deleted")}>
                <Trash2 className="size-3.5" /> Delete
              </Button>
            )}
          </BulkPanel>
        )}
        {loading && !data ? <Spinner /> : error ? <div className="p-4"><ErrorNote message={error} /></div> : rows.length === 0 ? (
          <Empty icon={<FileText className="size-6" />} title={`No ${doc.title.toLowerCase()} found`}>
            <Link to={`${doc.path}/new`} className="text-brand-700 hover:underline">Create one now</Link>
          </Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                {can(area, "write") && <th className="w-8" />}
                <th>Date</th><th>Number</th><th>Party</th>{!doc.settles && type !== "estimate" && <th>Against</th>}<th className="text-right!">Total</th>
                {doc.settles && <th className="text-right!">Balance</th>}
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/app/invoices/${r.id}`)}>
                  {can(area, "write") && <RowCheck sel={sel} id={r.id} />}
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
