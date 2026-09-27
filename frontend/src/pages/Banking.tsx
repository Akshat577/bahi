import { Check, FileUp, Link2, RotateCcw, Sparkles, Trash2, Undo2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, cx, Empty, ErrorNote, Input, PageHeader, Select, Spinner, StatCard, Table } from "../components/ui";
import { api, uploadFile } from "../lib/api";
import { fmtDate, inr, isoDate } from "../lib/format";
import { useFetch } from "../lib/hooks";
import type { Account, Party } from "../lib/types";

type Kind = "receipt" | "payment" | "expense" | "transfer" | "journal";
interface Suggestion { kind: Kind; party_id?: number; account_id?: number; account_name?: string; confidence: number; source: string; reason: string }
interface Line {
  id: number; date: string; description: string; reference: string | null; amount: number; balance: number | null;
  status: "unmatched" | "matched" | "booked" | "ignored"; match_type: string | null; match_id: number | null;
  match_label: string | null; suggestion: Suggestion | null;
}
interface Draft { kind: Kind | ""; party_id: string; account_id: string; account_name: string }
interface Candidate { type: string; id: number; date: string; label: string }

const KIND_LABEL: Record<Kind, string> = { receipt: "Receipt from party", payment: "Payment to party", expense: "Expense", transfer: "Transfer (own account)", journal: "Other (journal)" };
const SOURCE_LABEL: Record<string, string> = { history: "Learned", party: "Party name", rule: "Bank rule", ai: "AI" };
const TABS = [["unmatched", "To review"], ["matched", "Matched"], ["booked", "Booked"], ["ignored", "Ignored"], ["brs", "Reconciliation"], ["statements", "Uploads"]] as const;
type Tab = (typeof TABS)[number][0];

const entryLink = (type: string | null) => (type === "payment" ? "/app/payments" : type === "expense" ? "/app/expenses" : "/app/accounts?tab=journal");

const NEW = "__new"; // account_id while the user types a new account's name

function draftFrom(s: Suggestion | null): Draft {
  return { kind: s?.kind ?? "", party_id: s?.party_id ? String(s.party_id) : "", account_id: s?.account_id ? String(s.account_id) : "", account_name: s?.account_name ?? "" };
}

function ready(d: Draft) {
  if (d.kind === "receipt" || d.kind === "payment") return !!d.party_id;
  if (d.kind === "transfer") return !!d.account_id;
  if (d.kind === "expense" || d.kind === "journal") return d.account_id === NEW ? !!d.account_name.trim() : !!(d.account_id || d.account_name.trim());
  return false;
}

function upload(accountId: string, file: File) {
  return uploadFile<{ imported: number; duplicates: number; matched: number; suggested: Record<string, number>; read_with_ai: boolean; ai_available: boolean; warnings: string[] }>(
    "/bank/import", file, { account_id: accountId },
  );
}

function Confidence({ s }: { s: Suggestion }) {
  const tone = s.confidence >= 0.8 ? "bg-emerald-50 text-emerald-700" : s.confidence >= 0.6 ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-600";
  return (
    <span title={s.reason} className={cx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium", tone)}>
      {s.source === "ai" && <Sparkles className="size-3" />}
      {SOURCE_LABEL[s.source] ?? s.source} · {Math.round(s.confidence * 100)}%
    </span>
  );
}

export default function Banking() {
  const money = useFetch(() => api<Account[]>("/accounts", { query: { kind: "cash_bank" } }));
  const [accountId, setAccountId] = useState("");
  useEffect(() => {
    if (!accountId && money.data?.length) setAccountId(String((money.data.find((a) => a.subtype === "bank") ?? money.data[0]).id));
  }, [money.data, accountId]);

  const [tab, setTab] = useState<Tab>("unmatched");
  const status = useFetch(() => api<{ ai_available: boolean }>("/bank/status"));
  const accounts = useFetch(() => api<Account[]>("/accounts"));
  const parties = useFetch(() => api<Party[]>("/parties"));
  const lines = useFetch(
    () => (accountId ? api<{ lines: Line[]; counts: Record<string, number> }>("/bank/lines", { query: { account_id: accountId } }) : Promise.resolve(null)),
    [accountId],
  );

  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [matching, setMatching] = useState<{ line: Line; options: Candidate[] } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // Seed each line's editor from its suggestion, keeping anything the user already changed.
    setDrafts((prev) => {
      const next: Record<number, Draft> = {};
      for (const l of lines.data?.lines ?? []) if (l.status === "unmatched") next[l.id] = prev[l.id] ?? draftFrom(l.suggestion);
      return next;
    });
  }, [lines.data]);

  const account = money.data?.find((a) => String(a.id) === accountId);
  const all = lines.data?.lines ?? [];
  const shown = tab === "brs" || tab === "statements" ? [] : all.filter((l) => l.status === tab);
  const counts = lines.data?.counts ?? {};

  const byType = useMemo(() => {
    const list = accounts.data ?? [];
    return {
      expense: list.filter((a) => a.type === "expense" && !["purchases", "purchase_returns", "round_off"].includes(a.system_key ?? "")),
      journal: list.filter((a) => !["cash", "bank", "receivable", "payable", "tax"].includes(a.subtype ?? "") && !["sales", "sales_returns", "purchases", "purchase_returns"].includes(a.system_key ?? "")),
      transfer: list.filter((a) => (a.subtype === "cash" || a.subtype === "bank") && String(a.id) !== accountId),
    };
  }, [accounts.data, accountId]);

  const setDraft = (id: number, patch: Partial<Draft>) => setDrafts((d) => ({ ...d, [id]: { ...d[id], ...patch } }));

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      lines.reload();
      accounts.reload();
    }
  };

  const bookLines = (ids: number[]) =>
    run(async () => {
      const items = ids.filter((id) => ready(drafts[id])).map((id) => {
        const d = drafts[id];
        return {
          line_id: id, kind: d.kind, party_id: d.party_id ? Number(d.party_id) : null,
          account_id: d.account_id && d.account_id !== NEW ? Number(d.account_id) : null,
          account_name: d.account_id && d.account_id !== NEW ? null : d.account_name.trim() || null,
        };
      });
      const res = await api<{ booked: number; results: { line_id: number; ok: boolean; error?: string }[] }>("/bank/book", { body: { items } });
      const failed = res.results.filter((r) => !r.ok);
      setSelected(new Set());
      setNotice(`Booked ${res.booked} line${res.booked === 1 ? "" : "s"}.`);
      if (failed.length) setError(failed.map((f) => `Line ${f.line_id}: ${f.error}`).join(" · "));
    });

  const onFile = (file: File | undefined) => {
    if (!file || !accountId) return;
    run(async () => {
      const r = await upload(accountId, file);
      const s = r.suggested;
      setTab("unmatched");
      setNotice(
        `Imported ${r.imported} lines${r.duplicates ? ` (${r.duplicates} already imported were skipped)` : ""}. ` +
        `${r.matched} matched to existing entries; suggestions: ${s.history} learned, ${s.party} by party name, ${s.rule} by bank rules, ${s.ai} by AI.` +
        (r.read_with_ai ? " The file was read with AI and checked against the printed running balance." : ""),
      );
      if (r.warnings.length) setError(`Checked against the running balance: ${r.warnings.join(" · ")}`);
    });
    if (fileRef.current) fileRef.current.value = "";
  };

  const confident = shown.filter((l) => l.suggestion && l.suggestion.confidence >= 0.8 && drafts[l.id] && ready(drafts[l.id])).map((l) => l.id);

  return (
    <>
      <PageHeader
        title="Banking"
        subtitle="Import bank statements, match them to your books, and book the rest in a few clicks"
        actions={
          <>
            <Select className="w-auto min-w-52" value={accountId} onChange={(e) => { setAccountId(e.target.value); setSelected(new Set()); }} aria-label="Account">
              {money.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </Select>
            <input ref={fileRef} type="file" accept=".csv,.xls,.xlsx,.pdf,.txt" hidden onChange={(e) => onFile(e.target.files?.[0])} />
            <Button onClick={() => fileRef.current?.click()} loading={busy && !matching} disabled={!accountId} title="CSV, Excel or PDF. Long PDFs take a minute or two to read.">
              <FileUp className="size-4" /> {busy && !matching ? "Reading statement…" : "Import statement"}
            </Button>
          </>
        }
      />

      {status.data && !status.data.ai_available && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-800">
          AI is off: CSV and Excel statements work, and suggestions come from your history, party names and bank rules.
          Add <code className="rounded bg-amber-100 px-1">GEMINI_API_KEY</code> to <code className="rounded bg-amber-100 px-1">backend/.env</code> to read PDF statements and get AI suggestions.
        </div>
      )}
      {notice && (
        <div className="mb-4 flex items-start justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">
          <span>{notice}</span>
          <button onClick={() => setNotice(null)} aria-label="Dismiss"><X className="size-4" /></button>
        </div>
      )}
      <div className="mb-4"><ErrorNote message={error} /></div>

      <div className="mb-5 grid gap-4 sm:grid-cols-4">
        <StatCard label="Book balance" value={inr(account?.balance)} tone="blue" />
        <StatCard label="To review" value={String(counts.unmatched ?? 0)} tone={counts.unmatched ? "amber" : "slate"} />
        <StatCard label="Matched" value={String(counts.matched ?? 0)} tone="green" sub="to existing entries" />
        <StatCard label="Booked from statement" value={String(counts.booked ?? 0)} tone="green" />
      </div>

      <div className="mb-4 overflow-x-auto">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
          {TABS.map(([key, label]) => (
            <button key={key} onClick={() => { setTab(key); setSelected(new Set()); }} className={cx("whitespace-nowrap rounded-md px-3.5 py-1.5 text-sm font-medium", tab === key ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-50")}>
              {label}{counts[key] ? <span className="ml-1.5 opacity-70">{counts[key]}</span> : null}
            </button>
          ))}
        </div>
      </div>

      {tab === "brs" ? <Reconciliation accountId={accountId} /> : tab === "statements" ? <Uploads accountId={accountId} onChange={lines.reload} /> : (
        <Card>
          {tab === "unmatched" && shown.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-3">
              <Button size="sm" variant="secondary" onClick={() => setSelected(new Set(confident))} disabled={!confident.length}>
                Select confident ({confident.length})
              </Button>
              <Button size="sm" onClick={() => bookLines([...selected])} disabled={!selected.size || busy}><Check className="size-3.5" /> Book selected ({selected.size})</Button>
              <Button size="sm" variant="ghost" onClick={() => run(() => api("/bank/suggest", { method: "POST", query: { account_id: accountId } }))} disabled={busy}>
                <RotateCcw className="size-3.5" /> Suggest again
              </Button>
            </div>
          )}
          {lines.loading && !lines.data ? <Spinner /> : shown.length === 0 ? (
            <Empty title={tab === "unmatched" ? (all.length ? "All caught up: every line is reconciled" : "No statement imported yet") : "Nothing here"}>
              {tab === "unmatched" && !all.length && "Download your statement from net banking as CSV, Excel or PDF, then click Import statement."}
            </Empty>
          ) : (
            <Table>
              <thead>
                <tr>
                  {tab === "unmatched" && <th className="w-8" />}
                  <th>Date</th><th>Narration</th><th className="text-right!">In</th><th className="text-right!">Out</th>
                  <th>{tab === "unmatched" ? "Book as" : "In books as"}</th><th />
                </tr>
              </thead>
              <tbody>
                {shown.map((l) => {
                  const d = drafts[l.id];
                  return (
                    <tr key={l.id} className="align-top">
                      {tab === "unmatched" && (
                        <td className="pr-0!">
                          <input type="checkbox" className="mt-1 size-4 accent-brand-700" checked={selected.has(l.id)} disabled={!d || !ready(d)}
                            onChange={(e) => setSelected((s) => { const n = new Set(s); if (e.target.checked) n.add(l.id); else n.delete(l.id); return n; })} aria-label="Select line" />
                        </td>
                      )}
                      <td className="whitespace-nowrap text-slate-500">{fmtDate(l.date)}</td>
                      <td className="max-w-xs">
                        <p className="break-words text-slate-800">{l.description}</p>
                        {l.reference && <p className="text-xs text-slate-400">Ref {l.reference}</p>}
                      </td>
                      <td className="whitespace-nowrap text-right tabular-nums text-emerald-700">{l.amount > 0 ? inr(l.amount) : ""}</td>
                      <td className="whitespace-nowrap text-right tabular-nums text-red-600">{l.amount < 0 ? inr(-l.amount) : ""}</td>
                      <td className="min-w-64">
                        {tab === "unmatched" && d ? (
                          <div className="space-y-1.5">
                            <Select value={d.kind} onChange={(e) => setDraft(l.id, { kind: e.target.value as Kind, party_id: "", account_id: "", account_name: "" })}>
                              <option value="">Choose…</option>
                              {(Object.keys(KIND_LABEL) as Kind[])
                                .filter((k) => !(l.amount > 0 && (k === "payment" || k === "expense")) && !(l.amount < 0 && k === "receipt"))
                                .map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
                            </Select>
                            {(d.kind === "receipt" || d.kind === "payment") && (
                              <Select value={d.party_id} onChange={(e) => setDraft(l.id, { party_id: e.target.value })}>
                                <option value="">Select party</option>
                                {parties.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                              </Select>
                            )}
                            {(d.kind === "expense" || d.kind === "journal" || d.kind === "transfer") && (
                              <Select value={d.account_id || (d.account_name ? NEW : "")} onChange={(e) => setDraft(l.id, { account_id: e.target.value, account_name: e.target.value === NEW ? d.account_name : "" })}>
                                <option value="">Select account</option>
                                {byType[d.kind].map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                                {d.kind !== "transfer" && <option value={NEW}>+ New account…</option>}
                              </Select>
                            )}
                            {(d.kind === "expense" || d.kind === "journal") && (d.account_id === NEW || (!d.account_id && d.account_name)) && (
                              <Input value={d.account_name} onChange={(e) => setDraft(l.id, { account_name: e.target.value })} placeholder="New account name" />
                            )}
                            {l.suggestion && <div className="flex flex-wrap items-center gap-1.5"><Confidence s={l.suggestion} /><span className="text-[11px] text-slate-400">{l.suggestion.reason}</span></div>}
                          </div>
                        ) : (
                          l.match_label && <Link to={entryLink(l.match_type)} className="text-brand-700 hover:underline">{l.match_label}</Link>
                        )}
                        {tab === "booked" && <Badge tone="in">booked from statement</Badge>}
                      </td>
                      <td className="whitespace-nowrap text-right">
                        {tab === "unmatched" ? (
                          <>
                            <button className="rounded p-1.5 text-emerald-600 hover:bg-emerald-50 disabled:opacity-30" title="Book" aria-label="Book" disabled={!d || !ready(d) || busy} onClick={() => bookLines([l.id])}><Check className="size-4" /></button>
                            <button className="rounded p-1.5 text-slate-500 hover:bg-slate-100" title="Match to an existing entry" aria-label="Match" disabled={busy}
                              onClick={() => run(async () => setMatching({ line: l, options: await api<Candidate[]>(`/bank/lines/${l.id}/candidates`) }))}><Link2 className="size-4" /></button>
                            <button className="rounded p-1.5 text-slate-400 hover:bg-slate-100" title="Ignore" aria-label="Ignore" disabled={busy} onClick={() => run(() => api(`/bank/lines/${l.id}/ignore`, { method: "POST" }))}><X className="size-4" /></button>
                          </>
                        ) : (
                          <button className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Undo" disabled={busy}
                            title={tab === "booked" ? "Undo: deletes the entry created from this line" : "Undo"}
                            onClick={() => (tab !== "booked" || confirm("Undo? The entry created from this line will be deleted.")) && run(() => api(`/bank/lines/${l.id}/undo`, { method: "POST" }))}>
                            <Undo2 className="size-4" />
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {matching && (
        <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-900/40 p-4 sm:pt-24" onMouseDown={() => setMatching(null)}>
          <Card className="w-full max-w-md p-5">
            <div onMouseDown={(e) => e.stopPropagation()}>
              <h2 className="font-semibold text-slate-900">Match to an existing entry</h2>
              <p className="mt-1 text-sm text-slate-500">{fmtDate(matching.line.date)} · {inr(Math.abs(matching.line.amount))} {matching.line.amount > 0 ? "in" : "out"}</p>
              {matching.options.length === 0 ? (
                <p className="mt-4 text-sm text-slate-500">No unreconciled entry on this account has the same amount within 3 days. Book it instead.</p>
              ) : (
                <ul className="mt-4 space-y-2">
                  {matching.options.map((c) => (
                    <li key={`${c.type}-${c.id}`}>
                      <button className="w-full rounded-lg border border-slate-200 p-3 text-left text-sm hover:border-brand-500 hover:bg-brand-50"
                        onClick={() => { const line = matching.line; setMatching(null); run(() => api(`/bank/lines/${line.id}/match`, { body: { type: c.type, id: c.id } })); }}>
                        <span className="font-medium text-slate-900">{c.label}</span>
                        <span className="block text-xs text-slate-500">{fmtDate(c.date)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <div className="mt-4 text-right"><Button variant="secondary" onClick={() => setMatching(null)}>Close</Button></div>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}

interface Brs {
  as_of: string; books_balance: number; bank_balance: number | null; deposits_not_in_bank: number; payments_not_in_bank: number;
  bank_entries_not_in_books: number; adjusted_books_balance: number; difference: number | null; unmatched_count: number;
  outstanding: { type: string; id: number; date: string; label: string; amount: number }[];
}

function Reconciliation({ accountId }: { accountId: string }) {
  const [asOf, setAsOf] = useState(isoDate());
  const { data, error } = useFetch(() => api<Brs>("/bank/reconciliation", { query: { account_id: accountId, as_of: asOf } }), [accountId, asOf]);
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Spinner />;
  const row = (label: string, value: number | null, strong = false) => (
    <div className={cx("flex justify-between py-2", strong && "border-t border-slate-200 font-semibold text-slate-900")}>
      <span>{label}</span><span className="tabular-nums">{value == null ? "—" : inr(value)}</span>
    </div>
  );
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card className="p-5 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold text-slate-900">Bank reconciliation statement</h2>
          <Input type="date" className="w-auto" value={asOf} onChange={(e) => setAsOf(e.target.value)} aria-label="As on" />
        </div>
        <div className="mt-3 divide-y divide-slate-100 text-slate-600">
          {row("Balance as per books", data.books_balance)}
          {row("Less: deposits recorded, not yet in bank", -data.deposits_not_in_bank)}
          {row("Add: payments recorded, not yet cleared", data.payments_not_in_bank)}
          {row("Add/less: bank entries not yet in books", data.bank_entries_not_in_books)}
          {row("Adjusted balance", data.adjusted_books_balance, true)}
          {row("Balance as per bank statement", data.bank_balance)}
        </div>
        {data.difference == null ? (
          <p className="mt-3 text-xs text-slate-500">Import a statement with a balance column to compare with the bank.</p>
        ) : data.difference === 0 ? (
          <p className="mt-3 font-medium text-emerald-600">✓ Reconciled: books and bank agree.</p>
        ) : (
          <p className="mt-3 font-medium text-red-600">Unexplained difference of {inr(data.difference)}. Check the opening balance, or entries recorded with the wrong amount or account.</p>
        )}
        {data.unmatched_count > 0 && <p className="mt-2 text-xs text-amber-700">{data.unmatched_count} statement line(s) still need review.</p>}
      </Card>
      <Card>
        <h2 className="px-5 pt-4 pb-2 font-semibold text-slate-900">In books, not yet in the bank</h2>
        {data.outstanding.length === 0 ? <p className="px-5 pb-5 text-sm text-slate-500">Nothing outstanding.</p> : (
          <Table>
            <thead><tr><th>Date</th><th>Entry</th><th className="text-right!">Amount</th></tr></thead>
            <tbody>
              {data.outstanding.map((o) => (
                <tr key={`${o.type}-${o.id}`}>
                  <td className="whitespace-nowrap text-slate-500">{fmtDate(o.date)}</td>
                  <td><Link to={entryLink(o.type)} className="text-brand-700 hover:underline">{o.label}</Link></td>
                  <td className={cx("text-right tabular-nums", o.amount < 0 && "text-red-600")}>{inr(o.amount)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </div>
  );
}

interface Upload { id: number; filename: string; source: string; period_from: string; period_to: string; uploaded_by: string; created_at: string; lines: number; counts: Record<string, number> }

function Uploads({ accountId, onChange }: { accountId: string; onChange: () => void }) {
  const { data, error, reload } = useFetch(() => api<Upload[]>("/bank/statements", { query: { account_id: accountId } }), [accountId]);
  const remove = async (u: Upload) => {
    if (!confirm(`Remove ${u.filename}? Its lines are removed from review; entries already booked from it stay in your books.`)) return;
    await api(`/bank/statements/${u.id}`, { method: "DELETE" });
    reload();
    onChange();
  };
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Spinner />;
  return (
    <Card>
      {data.length === 0 ? <Empty title="No statements uploaded for this account" /> : (
        <Table>
          <thead><tr><th>File</th><th>Period</th><th>Lines</th><th>Uploaded</th><th /></tr></thead>
          <tbody>
            {data.map((u) => (
              <tr key={u.id}>
                <td><p className="font-medium text-slate-900">{u.filename}</p><p className="text-xs uppercase text-slate-400">{u.source}</p></td>
                <td className="whitespace-nowrap text-slate-500">{fmtDate(u.period_from)} – {fmtDate(u.period_to)}</td>
                <td className="text-slate-600">{u.lines} <span className="text-xs text-slate-400">({u.counts.unmatched ?? 0} to review)</span></td>
                <td className="text-slate-500">{u.uploaded_by}<p className="text-xs">{new Date(u.created_at).toLocaleString("en-IN")}</p></td>
                <td className="text-right"><button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" onClick={() => remove(u)} aria-label="Remove upload"><Trash2 className="size-4" /></button></td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Card>
  );
}
