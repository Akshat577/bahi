import { AlertTriangle, Check, Download, FilePlus2, FileUp, Link2, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, cx, Empty, ErrorNote, Input, PageHeader, Select, Spinner, StatCard, Table } from "../components/ui";
import { api, downloadFile, uploadFile } from "../lib/api";
import { useAuth } from "../lib/auth";
import { downloadCsv, fmtDate, inr } from "../lib/format";
import { useFetch } from "../lib/hooks";

function lastMonth() {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

// --- GSTR-1 ---

interface Det { rt: number; txval: number; iamt?: number; camt?: number; samt?: number }
interface Doc { inum?: string; nt_num?: string; idt?: string; nt_dt?: string; val: number; pos?: string; itms: { itm_det: Det }[] }
interface Gstr1 {
  period: string; ready: boolean; warnings: string[];
  summary: Record<"b2b" | "b2cl" | "b2cs" | "cdnr", { count: number; value: number | null; taxable: number; tax: number }>;
  json: {
    b2b: { ctin: string; inv: Doc[] }[]; b2cl: { pos: string; inv: Doc[] }[]; cdnr: { ctin: string; nt: Doc[] }[];
    b2cs: (Det & { sply_ty: string; pos: string })[];
    hsn: { hsn_b2b: HsnRow[]; hsn_b2c: HsnRow[] };
  };
}
interface HsnRow { hsn_sc: string; uqc: string; qty: number; rt: number; txval: number; iamt: number; camt: number; samt: number }

const SECTIONS = [
  { key: "b2b", label: "B2B invoices (4A)", hint: "Sales to GST-registered buyers" },
  { key: "b2cl", label: "B2C large (5)", hint: "Inter-state sales to unregistered buyers over ₹1 lakh" },
  { key: "b2cs", label: "B2C others (7)", hint: "All other unregistered sales, by state and rate" },
  { key: "cdnr", label: "Credit notes (9B)", hint: "Credit notes to registered buyers" },
] as const;

const tax = (d: Det) => (d.iamt ?? 0) + (d.camt ?? 0) + (d.samt ?? 0);

function Gstr1View() {
  const { business } = useAuth();
  const [month, setMonth] = useState(lastMonth());
  const [error, setError] = useState<string | null>(null);
  const { data, error: loadError } = useFetch(() => api<Gstr1>("/gst/gstr1", { query: { month } }), [month]);

  const download = () =>
    downloadFile("/gst/gstr1/download", { month }, `GSTR1_${business?.gstin}_${data?.period}.json`).catch((e) => setError(e.message));

  const docRows = (d: Gstr1) => [
    ...d.json.b2b.flatMap((c) => c.inv.map((i) => ({ section: "B2B", party: c.ctin, ...i }))),
    ...d.json.b2cl.flatMap((c) => c.inv.map((i) => ({ section: "B2CL", party: `POS ${c.pos}`, ...i }))),
    ...d.json.cdnr.flatMap((c) => c.nt.map((i) => ({ section: "CDNR", party: c.ctin, ...i }))),
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm text-slate-500">
          Return period <Input type="month" className="w-auto" value={month} onChange={(e) => setMonth(e.target.value)} />
        </div>
        <div className="flex gap-2">
          {data && (
            <Button variant="secondary" onClick={() => downloadCsv(`gstr1_${data.period}.csv`, [
              ["Section", "GSTIN / POS", "Number", "Date", "Value", "Rate", "Taxable", "IGST", "CGST", "SGST"],
              ...docRows(data).flatMap((r) => r.itms.map((it) => [r.section, r.party, r.inum ?? r.nt_num, r.idt ?? r.nt_dt, r.val, it.itm_det.rt, it.itm_det.txval, it.itm_det.iamt ?? 0, it.itm_det.camt ?? 0, it.itm_det.samt ?? 0])),
              ...data.json.b2cs.map((r) => ["B2CS", `${r.sply_ty} POS ${r.pos}`, "", "", "", r.rt, r.txval, r.iamt ?? 0, r.camt ?? 0, r.samt ?? 0]),
            ])}>CSV</Button>
          )}
          <Button onClick={download} disabled={!data?.ready}><Download className="size-4" /> Download GSTR-1 JSON</Button>
        </div>
      </div>
      <ErrorNote message={error ?? loadError} />
      {!data ? <Spinner /> : (
        <>
          {!data.ready && <p className="rounded-lg bg-amber-50 px-4 py-2.5 text-sm text-amber-800">Add your GSTIN in <Link to="/app/settings" className="underline">Settings</Link> to generate the return.</p>}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {SECTIONS.map((s) => {
              const v = data.summary[s.key];
              return <StatCard key={s.key} label={s.label} value={inr(v.taxable)} sub={`${v.count} ${s.key === "b2cs" ? "rows" : "documents"} · tax ${inr(v.tax)}`} />;
            })}
          </div>
          {data.warnings.length > 0 && (
            <Card className="border-amber-200 bg-amber-50/50 p-4">
              <p className="flex items-center gap-2 font-medium text-amber-800"><AlertTriangle className="size-4" /> Fix before filing ({data.warnings.length})</p>
              <ul className="mt-2 list-disc space-y-0.5 pl-6 text-sm text-amber-900">{data.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
            </Card>
          )}
          <Card>
            <h2 className="px-5 pt-4 pb-2 font-semibold text-slate-900">Documents in this return</h2>
            {docRows(data).length === 0 && data.json.b2cs.length === 0 ? <Empty title="No sales or credit notes in this month" /> : (
              <Table>
                <thead><tr><th>Section</th><th>GSTIN / POS</th><th>Number</th><th>Date</th><th className="text-right!">Taxable</th><th className="text-right!">Tax</th><th className="text-right!">Value</th></tr></thead>
                <tbody>
                  {docRows(data).map((r, i) => (
                    <tr key={i}>
                      <td><Badge tone={r.section === "CDNR" ? "overdue" : "open"}>{r.section}</Badge></td>
                      <td className="font-mono text-xs">{r.party}</td>
                      <td>{r.inum ?? r.nt_num}</td>
                      <td className="text-slate-500">{r.idt ?? r.nt_dt}</td>
                      <td className="text-right tabular-nums">{inr(r.itms.reduce((s, it) => s + it.itm_det.txval, 0))}</td>
                      <td className="text-right tabular-nums">{inr(r.itms.reduce((s, it) => s + tax(it.itm_det), 0))}</td>
                      <td className="text-right tabular-nums">{inr(r.val)}</td>
                    </tr>
                  ))}
                  {data.json.b2cs.map((r, i) => (
                    <tr key={`cs${i}`}>
                      <td><Badge tone="unpaid">B2CS</Badge></td><td className="text-xs">{r.sply_ty === "INTER" ? "Inter-state" : "Intra-state"} · POS {r.pos}</td>
                      <td className="text-slate-400">{r.rt}% rate</td><td />
                      <td className="text-right tabular-nums">{inr(r.txval)}</td><td className="text-right tabular-nums">{inr(tax(r))}</td><td />
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
          <Card>
            <h2 className="px-5 pt-4 pb-2 font-semibold text-slate-900">HSN summary (12)</h2>
            <Table>
              <thead><tr><th>Type</th><th>HSN/SAC</th><th>UQC</th><th className="text-right!">Qty</th><th className="text-right!">Rate</th><th className="text-right!">Taxable</th><th className="text-right!">Tax</th></tr></thead>
              <tbody>
                {([["B2B", data.json.hsn.hsn_b2b], ["B2C", data.json.hsn.hsn_b2c]] as const).flatMap(([label, rows]) => rows.map((h, i) => (
                  <tr key={`${label}${i}`}>
                    <td className="text-slate-500">{label}</td>
                    <td className={cx("font-mono", !h.hsn_sc && "text-red-600")}>{h.hsn_sc || "missing"}</td>
                    <td>{h.uqc}</td><td className="text-right tabular-nums">{h.qty}</td><td className="text-right">{h.rt}%</td>
                    <td className="text-right tabular-nums">{inr(h.txval)}</td><td className="text-right tabular-nums">{inr(h.iamt + h.camt + h.samt)}</td>
                  </tr>
                )))}
              </tbody>
            </Table>
          </Card>
          <p className="text-xs text-slate-500">The JSON follows the GST offline tool format. Open it in the offline tool to validate before uploading on the portal, and have your CA review it.</p>
        </>
      )}
    </div>
  );
}

// --- GSTR-2B ---

type Status = "matched" | "mismatch" | "probable" | "missing_in_books";
interface Row2b {
  key: string; kind: string; ctin: string; trade_name: string | null; number: string; date: string; value: number;
  taxable: number; tax: number; itc_available: boolean; status: Status; invoice_id: number | null; book_number: string | null;
  differences: Record<string, [number, number]>;
}
interface Rec2b {
  id: number; period: string; rows: Row2b[]; counts: Record<string, number>; itc_2b: number; itc_matched: number; itc_not_in_books: number; itc_at_risk: number;
  missing_in_2b: { invoice_id: number; number: string; date: string; ctin: string; trade_name: string; taxable: number; tax: number }[];
}

const STATUS: Record<Status, { label: string; tone: string }> = {
  matched: { label: "Matched", tone: "paid" }, mismatch: { label: "Amount differs", tone: "overdue" },
  probable: { label: "Probable match", tone: "partial" }, missing_in_books: { label: "Not in books", tone: "unpaid" },
};

function Gstr2bView() {
  const imports = useFetch(() => api<{ id: number; period: string; filename: string; documents: number; created_at: string }[]>("/gst/2b"));
  const [id, setId] = useState<number | null>(null);
  const [filter, setFilter] = useState<Status | "">("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (id == null && imports.data?.length) setId(imports.data[0].id); }, [imports.data, id]);
  const rec = useFetch(() => (id ? api<Rec2b>(`/gst/2b/${id}`) : Promise.resolve(null)), [id]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); rec.reload(); }
  };
  const onFile = (file?: File) => {
    if (!file) return;
    run(async () => {
      const r = await uploadFile<{ id: number }>("/gst/2b/import", file);
      imports.reload();
      setId(r.id);
    });
    if (fileRef.current) fileRef.current.value = "";
  };

  const d = rec.data;
  const rows = d?.rows.filter((r) => !filter || r.status === filter) ?? [];
  const period = d ? `${d.period.slice(0, 2)}/${d.period.slice(2)}` : "";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          {!!imports.data?.length && (
            <Select className="w-auto" value={id ?? ""} onChange={(e) => setId(Number(e.target.value))} aria-label="GSTR-2B file">
              {imports.data.map((i) => <option key={i.id} value={i.id}>{i.period.slice(0, 2)}/{i.period.slice(2)} · {i.filename}</option>)}
            </Select>
          )}
          {id && <button className="rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label="Remove file" onClick={() => confirm("Remove this GSTR-2B file?") && run(async () => { await api(`/gst/2b/${id}`, { method: "DELETE" }); setId(null); imports.reload(); })}><Trash2 className="size-4" /></button>}
        </div>
        <input ref={fileRef} type="file" accept=".json,application/json" hidden onChange={(e) => onFile(e.target.files?.[0])} />
        <Button onClick={() => fileRef.current?.click()} loading={busy}><FileUp className="size-4" /> Upload GSTR-2B JSON</Button>
      </div>
      <ErrorNote message={error} />
      {!imports.data ? <Spinner /> : !imports.data.length ? (
        <Card><Empty title="Upload your GSTR-2B to check input tax credit">On the GST portal: Returns → GSTR-2B → select the month → Download JSON. Bahi then matches every supplier invoice against your purchase bills.</Empty></Card>
      ) : !d ? <Spinner /> : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard label={`Credit available in 2B (${period})`} value={inr(d.itc_2b)} tone="blue" sub={`${d.rows.length} supplier documents`} />
            <StatCard label="Matched with your books" value={inr(d.itc_matched)} tone="green" sub={`${d.counts.matched ?? 0} documents`} />
            <StatCard label="In 2B, not in your books" value={inr(d.itc_not_in_books)} tone="amber" sub="Book these to claim the credit" />
            <StatCard label="In books, not in 2B" value={inr(d.itc_at_risk)} tone="red" sub="Credit at risk: supplier hasn't filed" />
          </div>
          <Card>
            <div className="flex flex-wrap gap-2 border-b border-slate-200 p-3">
              {([["", "All", d.rows.length], ...(Object.keys(STATUS) as Status[]).map((s) => [s, STATUS[s].label, d.counts[s] ?? 0])] as [Status | "", string, number][]).map(([k, label, n]) => (
                <button key={k} onClick={() => setFilter(k)} className={cx("rounded-full px-3 py-1 text-sm", filter === k ? "bg-slate-800 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200")}>{label} {n}</button>
              ))}
            </div>
            {rows.length === 0 ? <Empty title="Nothing here" /> : (
              <Table>
                <thead><tr><th>Supplier</th><th>Document</th><th className="text-right!">Taxable</th><th className="text-right!">Tax</th><th>Status</th><th>In your books</th><th /></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.key} className="align-top">
                      <td><p className="font-medium text-slate-900">{r.trade_name ?? "—"}</p><p className="font-mono text-xs text-slate-500">{r.ctin}</p></td>
                      <td><p>{r.number}{r.kind !== "invoice" && <span className="ml-1 text-xs text-slate-500">({r.kind.replace("_", " ")})</span>}</p><p className="text-xs text-slate-500">{fmtDate(r.date)}</p></td>
                      <td className="text-right tabular-nums">{inr(r.taxable)}</td>
                      <td className="text-right tabular-nums">{inr(r.tax)}{!r.itc_available && <p className="text-[11px] text-red-600">ITC not available</p>}</td>
                      <td>
                        <Badge tone={STATUS[r.status].tone}>{STATUS[r.status].label}</Badge>
                        {Object.entries(r.differences).map(([k, [book, portal]]) => <p key={k} className="mt-1 text-xs text-red-600">{k}: books {inr(book)} vs 2B {inr(portal)}</p>)}
                      </td>
                      <td>{r.invoice_id ? <Link to={`/app/invoices/${r.invoice_id}`} className="text-brand-700 hover:underline">{r.book_number}</Link> : <span className="text-slate-400">—</span>}</td>
                      <td className="whitespace-nowrap text-right">
                        {r.status === "missing_in_books" && r.kind === "invoice" && (
                          <Button size="sm" variant="secondary" disabled={busy} onClick={() => run(() => api(`/gst/2b/${d.id}/create-bill`, { body: { key: r.key } }))}><FilePlus2 className="size-3.5" /> Create bill</Button>
                        )}
                        {r.status === "probable" && r.invoice_id && (
                          <Button size="sm" variant="secondary" disabled={busy} title={`Renumber ${r.book_number} to ${r.number}`} onClick={() => run(() => api(`/gst/2b/${d.id}/accept`, { body: { key: r.key, invoice_id: r.invoice_id } }))}><Link2 className="size-3.5" /> Accept</Button>
                        )}
                        {r.status === "matched" && <Check className="ml-auto size-4 text-emerald-600" />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
          <Card>
            <h2 className="px-5 pt-4 pb-1 font-semibold text-slate-900">In your books, not in GSTR-2B</h2>
            <p className="px-5 pb-2 text-sm text-slate-500">Bills dated {period} that the supplier hasn't reported yet. Follow up before claiming this credit.</p>
            {d.missing_in_2b.length === 0 ? <p className="px-5 pb-5 text-sm text-emerald-600">None: every bill for the month is in 2B.</p> : (
              <Table>
                <thead><tr><th>Supplier</th><th>Bill</th><th className="text-right!">Taxable</th><th className="text-right!">Tax at risk</th></tr></thead>
                <tbody>
                  {d.missing_in_2b.map((m) => (
                    <tr key={m.invoice_id}>
                      <td><p className="font-medium text-slate-900">{m.trade_name}</p><p className="font-mono text-xs text-slate-500">{m.ctin}</p></td>
                      <td><Link to={`/app/invoices/${m.invoice_id}`} className="text-brand-700 hover:underline">{m.number}</Link><p className="text-xs text-slate-500">{fmtDate(m.date)}</p></td>
                      <td className="text-right tabular-nums">{inr(m.taxable)}</td>
                      <td className="text-right tabular-nums text-red-600">{inr(m.tax)}</td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

export default function Gst() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "2b" ? "2b" : "gstr1";
  return (
    <>
      <PageHeader title="GST Returns" subtitle="Prepare GSTR-1 from your sales and check GSTR-2B against your purchases" />
      <div className="mb-5 inline-flex rounded-lg border border-slate-200 bg-white p-1">
        {([["gstr1", "GSTR-1 (sales)"], ["2b", "GSTR-2B reconciliation"]] as const).map(([k, label]) => (
          <button key={k} onClick={() => setParams({ tab: k })} className={cx("rounded-md px-4 py-1.5 text-sm font-medium", tab === k ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-50")}>{label}</button>
        ))}
      </div>
      {tab === "gstr1" ? <Gstr1View /> : <Gstr2bView />}
    </>
  );
}
