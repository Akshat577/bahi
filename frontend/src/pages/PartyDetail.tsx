import { ArrowLeft, Download, MessageCircle, Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { HistoryCard } from "../components/audit";
import PartyModal from "../components/PartyModal";
import PaymentModal from "../components/PaymentModal";
import { Button, Card, Empty, ErrorNote, PageHeader, Spinner, Table } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { downloadCsv, fmtDate, inr } from "../lib/format";
import { reminderText, whatsappUrl, type DueInvoice } from "../lib/reminder";
import { useFetch } from "../lib/hooks";
import type { LedgerEntry, Party } from "../lib/types";
import { BalanceText } from "./Parties";

export default function PartyDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { business } = useAuth();
  const [editing, setEditing] = useState(false);
  const [paying, setPaying] = useState<"in" | "out" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { data, error: loadError, loading, reload } = useFetch(
    () => api<{ party: Party; entries: LedgerEntry[]; closing_balance: number }>(`/parties/${id}/ledger`),
    [id],
  );

  if (loading && !data) return <Spinner />;
  if (loadError || !data) return <ErrorNote message={loadError} />;
  const { party, entries } = data;

  const remove = async () => {
    if (!confirm(`Delete ${party.name}?`)) return;
    try {
      await api(`/parties/${party.id}`, { method: "DELETE" });
      navigate("/app/parties");
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const remind = async () => {
    // Overdue invoices come from the aging report, so the message matches what the aging tab shows.
    const aging = await api<{ rows: { party_id: number; invoices: DueInvoice[] }[] }>("/reports/aging").catch(() => null);
    const invoices = aging?.rows.find((r) => r.party_id === party.id)?.invoices ?? [];
    window.open(whatsappUrl(party.phone, reminderText(business, party.name, party.balance, invoices)), "_blank", "noopener");
    await api(`/parties/${party.id}/reminded`, { method: "POST" }).catch(() => {});
    reload();
  };

  const exportCsv = () =>
    downloadCsv(`${party.name}-statement.csv`, [
      ["Date", "Type", "Reference", "Debit", "Credit", "Balance"],
      ...entries.map((e) => [e.date, e.kind, e.ref, e.debit || "", e.credit || "", e.balance]),
    ]);

  return (
    <>
      <Link to="/app/parties" className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Parties</Link>
      <PageHeader
        title={party.name}
        subtitle={<BalanceText value={party.balance} />}
        actions={
          <>
            {party.balance > 0 && (
              <Button variant="secondary" onClick={remind} title={party.last_reminded_at ? `Last reminded ${new Date(party.last_reminded_at).toLocaleDateString("en-IN")}` : undefined}>
                <MessageCircle className="size-4 text-emerald-600" /> Remind
              </Button>
            )}
            <Button variant="secondary" onClick={() => setPaying("in")}>Receive payment</Button>
            <Button variant="secondary" onClick={() => setPaying("out")}>Make payment</Button>
            <Button variant="ghost" onClick={() => setEditing(true)} aria-label="Edit"><Pencil className="size-4" /></Button>
            <Button variant="ghost" onClick={remove} aria-label="Delete"><Trash2 className="size-4" /></Button>
          </>
        }
      />
      <ErrorNote message={error} />

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6">
        <Card className="space-y-3 p-5 text-sm">
          <h2 className="font-semibold text-slate-900">Details</h2>
          {[
            ["Type", <span className="capitalize">{party.party_type}</span>],
            ["Phone", party.phone],
            ["Email", party.email],
            ["GSTIN", party.gstin && <span className="font-mono">{party.gstin}</span>],
            ["State", party.state],
            ["Address", party.address],
            ["Opening balance", inr(party.opening_balance)],
          ].map(([k, v], i) => (
            <div key={i} className="flex justify-between gap-4">
              <span className="text-slate-500">{k}</span>
              <span className="text-right text-slate-800">{v || "—"}</span>
            </div>
          ))}
          <div className="flex flex-wrap gap-2 pt-2">
            <Link to={`/app/sales/new?party=${party.id}`} className="text-sm font-medium text-brand-700 hover:underline">New sale →</Link>
            <Link to={`/app/purchases/new?party=${party.id}`} className="text-sm font-medium text-brand-700 hover:underline">New purchase →</Link>
          </div>
        </Card>
        <HistoryCard key={JSON.stringify(party)} entityType="party" entityId={party.id} />
        </div>

        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between px-5 py-4">
            <h2 className="font-semibold text-slate-900">Statement</h2>
            <Button size="sm" variant="secondary" onClick={exportCsv} disabled={!entries.length}><Download className="size-3.5" /> CSV</Button>
          </div>
          {entries.length === 0 ? <Empty title="No transactions with this party yet" /> : (
            <Table>
              <thead><tr><th>Date</th><th>Type</th><th>Ref</th><th className="text-right!">Debit</th><th className="text-right!">Credit</th><th className="text-right!">Balance</th></tr></thead>
              <tbody>
                {entries.map((e, i) => (
                  <tr key={i} className={e.invoice_id ? "cursor-pointer hover:bg-slate-50" : ""} onClick={() => e.invoice_id && navigate(`/app/invoices/${e.invoice_id}`)}>
                    <td className="whitespace-nowrap text-slate-500">{fmtDate(e.date)}</td>
                    <td>{e.kind}</td>
                    <td className="text-slate-500">{e.ref || "—"}</td>
                    <td className="text-right tabular-nums">{e.debit ? inr(e.debit) : ""}</td>
                    <td className="text-right tabular-nums">{e.credit ? inr(e.credit) : ""}</td>
                    <td className={`text-right tabular-nums font-medium ${e.balance >= 0 ? "text-emerald-700" : "text-red-600"}`}>{inr(Math.abs(e.balance))}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      </div>

      <PartyModal open={editing} onClose={() => setEditing(false)} onSaved={reload} party={party} />
      <PaymentModal open={paying !== null} onClose={() => setPaying(null)} onSaved={reload} direction={paying ?? "in"} partyId={party.id} parties={[party]} />
    </>
  );
}
