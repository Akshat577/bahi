import { ChevronDown, ChevronRight, Download, History, Search, X } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ACTION_LABEL, ChangeTable, entityLabel, entityLink, fieldLabel, fmtWhen, formatValue, summarize } from "../components/audit";
import { Badge, Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, Table } from "../components/ui";
import { api } from "../lib/api";
import { addDays, downloadCsv } from "../lib/format";
import type { AuditEntry } from "../lib/types";

const PAGE = 50;
const TYPE_FILTERS = [
  { value: "", label: "All records" },
  { value: "sale", label: "Sale invoices" },
  { value: "estimate", label: "Estimates" },
  { value: "credit_note", label: "Credit notes" },
  { value: "debit_note", label: "Debit notes" },
  { value: "purchase", label: "Purchase bills" },
  { value: "payment", label: "Payments" },
  { value: "expense", label: "Expenses" },
  { value: "party", label: "Parties" },
  { value: "item", label: "Items" },
  { value: "journal", label: "Journal vouchers" },
  { value: "account", label: "Accounts" },
  { value: "business", label: "Business settings" },
  { value: "member", label: "Team members" },
];

/** Local calendar day → the UTC instant it starts at, so filters match what the user sees. */
const dayStart = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toISOString();
};

export default function AuditLog() {
  const [params, setParams] = useSearchParams();
  const entityId = params.get("id");
  const [type, setType] = useState(params.get("type") ?? "");
  const [action, setAction] = useState("");
  const [q, setQ] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [items, setItems] = useState<AuditEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<number>>(new Set());

  const query = (offset: number) => ({
    entity_type: type, entity_id: entityId, action, q,
    since: from ? dayStart(from) : undefined,
    until: to ? dayStart(addDays(to, 1)) : undefined,
    limit: PAGE, offset,
  });

  const load = async (offset: number) => {
    setLoading(true);
    setError(null);
    try {
      const page = await api<{ items: AuditEntry[]; total: number }>("/audit", { query: query(offset) });
      setItems((prev) => (offset ? [...prev, ...page.items] : page.items));
      setTotal(page.total);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setOpen(new Set());
    load(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [type, action, q, from, to, entityId]);

  const toggle = (id: number) => setOpen((s) => {
    const next = new Set(s);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  });

  const exportCsv = () =>
    downloadCsv("audit-log.csv", [
      ["When", "User", "Action", "Record type", "Record", "Field", "Before", "After"],
      ...items.flatMap((e) =>
        Object.entries(e.changes).map(([f, [b, a]]) => [
          fmtWhen(e.created_at), e.user_name, ACTION_LABEL[e.action] ?? e.action, entityLabel(e.entity_type), e.label, fieldLabel(f),
          Array.isArray(b) ? b.join("; ") : formatValue(f, b), Array.isArray(a) ? a.join("; ") : formatValue(f, a),
        ]),
      ),
    ]);

  return (
    <>
      <PageHeader
        title="Audit Log"
        subtitle="Every entry, edit and deletion, with who made it and what changed. Entries can't be edited or removed."
        actions={<Button variant="secondary" onClick={exportCsv} disabled={!items.length}><Download className="size-4" /> Export</Button>}
      />

      {entityId && (
        <div className="mb-4 flex items-center gap-2 rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-900">
          Showing history of one {type ? entityLabel(type).toLowerCase() : "record"}.
          <button className="inline-flex items-center gap-1 font-medium text-brand-700 hover:underline" onClick={() => { params.delete("id"); params.delete("type"); setParams(params); setType(""); }}>
            <X className="size-3.5" /> Show everything
          </button>
        </div>
      )}

      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 p-4">
          <div className="relative min-w-0 flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-slate-400" />
            <Input className="pl-9" placeholder="Search record or user" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select className="w-auto" value={type} onChange={(e) => setType(e.target.value)} disabled={!!entityId}>
            {TYPE_FILTERS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </Select>
          <Select className="w-auto" value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">All actions</option>
            <option value="create">Created</option>
            <option value="update">Edited</option>
            <option value="delete">Deleted</option>
          </Select>
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Input type="date" className="w-auto" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From date" /> to
            <Input type="date" className="w-auto" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To date" />
          </div>
        </div>

        {error ? <div className="p-4"><ErrorNote message={error} /></div> : loading && !items.length ? <Spinner /> : items.length === 0 ? (
          <Empty icon={<History className="size-6" />} title="No activity found">Changes you make will show up here.</Empty>
        ) : (
          <Table>
            <thead><tr><th className="w-8" /><th>When</th><th>User</th><th>Action</th><th>Record</th><th>Details</th></tr></thead>
            <tbody>
              {items.map((e) => {
                const link = entityLink(e);
                const isOpen = open.has(e.id);
                return (
                  <Fragment key={e.id}>
                    <tr className="cursor-pointer hover:bg-slate-50" onClick={() => toggle(e.id)}>
                      <td className="pr-0! text-slate-400">{isOpen ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}</td>
                      <td className="whitespace-nowrap text-slate-500">{fmtWhen(e.created_at)}</td>
                      <td className="whitespace-nowrap">{e.user_name}</td>
                      <td><Badge tone={e.action}>{ACTION_LABEL[e.action]}</Badge></td>
                      <td>
                        <p className="text-xs text-slate-500">{entityLabel(e.entity_type)}</p>
                        {link ? (
                          <Link to={link} onClick={(ev) => ev.stopPropagation()} className="font-medium text-brand-700 hover:underline">{e.label}</Link>
                        ) : (
                          <span className="font-medium text-slate-900">{e.label}{!e.exists && <span className="ml-1.5 text-xs font-normal text-slate-400">(deleted)</span>}</span>
                        )}
                      </td>
                      <td className="text-slate-600">{summarize(e)}</td>
                    </tr>
                    {isOpen && (
                      <tr className="border-t-0! bg-slate-50/60">
                        <td />
                        <td colSpan={5} className="pb-4!"><ChangeTable entry={e} /></td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </Table>
        )}
        {items.length > 0 && (
          <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm text-slate-500">
            <span>Showing {items.length} of {total}</span>
            {items.length < total && <Button variant="secondary" size="sm" loading={loading} onClick={() => load(items.length)}>Load more</Button>}
          </div>
        )}
      </Card>
    </>
  );
}
