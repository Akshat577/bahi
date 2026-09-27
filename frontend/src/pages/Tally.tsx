import { Check, Copy, Download, KeyRound, Plug, Save, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, Modal, PageHeader, Select, Spinner, Table } from "../components/ui";
import { api, downloadFile } from "../lib/api";
import { useAuth } from "../lib/auth";
import { drcr, financialYear, fmtDate, isoDate, monthStart } from "../lib/format";
import { useFetch } from "../lib/hooks";
import { matchesSearch } from "../lib/search";

interface Summary { vouchers: Record<string, number>; total: number; ledgers: number }
interface Ledger { kind: string; ref_id: number; name: string; group: string; default_name: string; default_group: string; opening: number; gstin: string | null }
interface SyncKey { id: number; label: string; prefix: string; created_by: string; created_at: string; last_used_at: string | null }

function presets() {
  const now = new Date();
  const lastMonthEnd = new Date(now.getFullYear(), now.getMonth(), 0);
  return {
    fy: { label: "This financial year", ...financialYear(now) },
    last_fy: { label: "Last financial year", ...financialYear(now, -1) },
    month: { label: "This month", from: monthStart(), to: isoDate() },
    last_month: { label: "Last month", from: monthStart(lastMonthEnd), to: isoDate(lastMonthEnd) },
    all: { label: "Everything", from: "", to: "" },
    custom: { label: "Custom", from: "", to: "" },
  };
}

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-brand-100 text-xs font-semibold text-brand-800">{n}</span>
      <div className="text-sm text-slate-600"><p className="font-medium text-slate-900">{title}</p>{children}</div>
    </li>
  );
}

function Export() {
  const all = useMemo(presets, []);
  const [preset, setPreset] = useState<keyof ReturnType<typeof presets>>("fy");
  const [range, setRange] = useState({ from: all.fy.from, to: all.fy.to });
  const [company, setCompany] = useState("");
  const [openings, setOpenings] = useState(true);
  const [billwise, setBillwise] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const summary = useFetch(() => api<Summary>("/tally/summary", { query: { date_from: range.from, date_to: range.to } }), [range.from, range.to]);

  const pick = (key: keyof typeof all) => {
    setPreset(key);
    if (key !== "custom") setRange({ from: all[key].from, to: all[key].to });
  };
  const query = { date_from: range.from, date_to: range.to, company, openings: String(openings), billwise: String(billwise) };
  const download = async (part: "masters" | "vouchers") => {
    setBusy(part);
    setError(null);
    try {
      const stamp = `${range.from || "start"}_to_${range.to || isoDate()}`;
      await downloadFile("/tally/export", { part, ...query }, `Bahi_${part === "masters" ? "masters" : "transactions"}_${stamp}.xml`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card className="p-5">
      <h2 className="font-semibold text-slate-900">Export for TallyPrime</h2>
      <p className="mt-1 text-sm text-slate-500">Two XML files in Tally's own import format. Works with the free/educational TallyPrime too, no add-on needed.</p>
      <div className="mt-4 grid gap-4 sm:grid-cols-4">
        <Field label="Period">
          <Select value={preset} onChange={(e) => pick(e.target.value as keyof typeof all)}>
            {Object.entries(all).map(([k, p]) => <option key={k} value={k}>{p.label}</option>)}
          </Select>
        </Field>
        <Field label="From"><Input type="date" value={range.from} onChange={(e) => { setPreset("custom"); setRange({ ...range, from: e.target.value }); }} /></Field>
        <Field label="To"><Input type="date" value={range.to} onChange={(e) => { setPreset("custom"); setRange({ ...range, to: e.target.value }); }} /></Field>
        <Field label="Tally company name" hint="Blank = the company open in Tally">
          <Input value={company} placeholder="Company open in Tally" onChange={(e) => setCompany(e.target.value)} />
        </Field>
      </div>
      <div className="mt-3 flex flex-wrap gap-5 text-sm text-slate-700">
        <label className="flex items-center gap-2"><input type="checkbox" className="accent-brand-700" checked={openings} onChange={(e) => setOpenings(e.target.checked)} />
          Opening balances as on {range.from ? fmtDate(range.from) : "the start"}</label>
        <label className="flex items-center gap-2"><input type="checkbox" className="accent-brand-700" checked={billwise} onChange={(e) => setBillwise(e.target.checked)} />
          Bill-wise details (invoice references for outstanding)</label>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 p-3 text-sm">
        {summary.loading && !summary.data ? <span className="text-slate-400">Counting…</span> : summary.data && (
          <>
            <span className="font-medium text-slate-900">{summary.data.ledgers} ledgers · {summary.data.total} vouchers</span>
            {Object.entries(summary.data.vouchers).map(([t, n]) => <Badge key={t} tone="slate">{t} {n}</Badge>)}
          </>
        )}
        <ErrorNote message={summary.error} />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button onClick={() => download("masters")} loading={busy === "masters"}><Download className="size-4" /> 1. Masters (ledgers)</Button>
        <Button onClick={() => download("vouchers")} loading={busy === "vouchers"}><Download className="size-4" /> 2. Transactions</Button>
      </div>
      <ErrorNote message={error} />
      <ol className="mt-5 space-y-3">
        <Step n={1} title="Test in a copy first">Create a new company in TallyPrime (Alt+K → Create) or back up the real one, and do the first import there.</Step>
        <Step n={2} title="Import masters, then transactions">In TallyPrime: <b>Alt+O Import → Masters</b>, pick the masters file, choose “Combine” for existing ledgers. Then <b>Alt+O → Transactions</b> with the transactions file.</Step>
        <Step n={3} title="Re-importing is safe">Each voucher carries a fixed Bahi id, so importing the same period again alters those vouchers instead of duplicating them. Opening balances are only needed the first time; untick them on later imports.</Step>
      </ol>
    </Card>
  );
}

function Ledgers({ canEdit }: { canEdit: boolean }) {
  const { data, error, loading, reload } = useFetch(() => api<{ groups: string[]; ledgers: Ledger[] }>("/tally/ledgers"));
  const [edits, setEdits] = useState<Record<string, { name: string; group: string }>>({});
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const key = (l: Ledger) => `${l.kind}:${l.ref_id}`;
  const rows = (data?.ledgers ?? []).filter((l) => matchesSearch(search, l.name, l.group, l.default_name, l.gstin));
  const changed = Object.keys(edits).length;

  const save = async () => {
    if (!data) return;
    setSaving(true);
    setSaveError(null);
    try {
      await api("/tally/ledgers", {
        method: "PUT",
        body: data.ledgers.filter((l) => edits[key(l)]).map((l) => {
          const e = edits[key(l)];
          // Anything equal to Bahi's default is stored as "no override", so later renames in Bahi flow through.
          return { kind: l.kind, ref_id: l.ref_id, tally_name: e.name === l.default_name ? null : e.name, tally_group: e.group === l.default_group ? null : e.group };
        }),
      });
      setEdits({});
      reload();
    } catch (e) {
      setSaveError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 p-4">
        <div className="mr-auto">
          <h2 className="font-semibold text-slate-900">Ledger names in Tally</h2>
          <p className="text-sm text-slate-500">If the Tally company already has these ledgers, use the exact same names so entries land on them instead of new ones.</p>
        </div>
        <Input className="w-56" placeholder="Search ledgers" value={search} onChange={(e) => setSearch(e.target.value)} />
        {canEdit && <Button onClick={save} loading={saving} disabled={!changed}><Save className="size-4" /> Save{changed ? ` ${changed}` : ""}</Button>}
      </div>
      <ErrorNote message={saveError} />
      {loading && !data ? <Spinner /> : error ? <div className="p-4"><ErrorNote message={error} /></div> : (
        <div className="max-h-[32rem] overflow-y-auto">
          <Table>
            <thead><tr><th>In Bahi</th><th>Name in Tally</th><th>Tally group</th><th className="text-right">Opening</th></tr></thead>
            <tbody>
              {rows.map((l) => {
                const e = edits[key(l)] ?? { name: l.name, group: l.group };
                const set = (patch: Partial<typeof e>) => setEdits({ ...edits, [key(l)]: { ...e, ...patch } });
                return (
                  <tr key={key(l)}>
                    <td className="text-slate-500">{l.default_name}{l.gstin && <span className="block text-xs text-slate-400">{l.gstin}</span>}</td>
                    <td><Input disabled={!canEdit} value={e.name} onChange={(ev) => set({ name: ev.target.value })} /></td>
                    <td>
                      <Select disabled={!canEdit} value={e.group} onChange={(ev) => set({ group: ev.target.value })}>
                        {data!.groups.map((g) => <option key={g}>{g}</option>)}
                      </Select>
                    </td>
                    <td className="text-right whitespace-nowrap text-slate-600">{Math.abs(l.opening) >= 0.005 ? drcr(l.opening) : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        </div>
      )}
    </Card>
  );
}

function Connector() {
  const { data, reload } = useFetch(() => api<SyncKey[]>("/tally/keys"));
  const [label, setLabel] = useState("Office PC");
  const [fresh, setFresh] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fy = financialYear();
  const command = `powershell -ExecutionPolicy Bypass -File .\\bahi-tally.ps1 -Key ${fresh ?? "<your key>"} -From ${fy.from} -To ${fy.to}`;

  const create = async () => {
    setError(null);
    try {
      setFresh((await api<{ key: string }>("/tally/keys", { body: { label } })).key);
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const revoke = async (k: SyncKey) => {
    if (!confirm(`Revoke “${k.label}”? The connector on that PC stops working.`)) return;
    await api(`/tally/keys/${k.id}`, { method: "DELETE" }).catch((e: Error) => setError(e.message));
    reload();
  };

  return (
    <Card className="p-5">
      <h2 className="flex items-center gap-2 font-semibold text-slate-900"><Plug className="size-4" /> Push straight into TallyPrime</h2>
      <p className="mt-1 text-sm text-slate-500">
        TallyPrime runs on your Windows PC, so a website can't reach it directly. This small script runs on that PC: it fetches the same export from Bahi and posts it to Tally's built-in port. Free, nothing to install.
      </p>
      <ol className="mt-4 space-y-3">
        <Step n={1} title="Turn on Tally's connector">In TallyPrime: <b>F1 Help → Settings → Connectivity</b>, set “TallyPrime acts as” to <b>Both</b> (or Server) and port <b>9000</b>. Restart Tally and keep the company open.</Step>
        <Step n={2} title="Download the script and create a key">
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button size="sm" variant="secondary" onClick={() => downloadFile("/tally/connector.ps1", {}, "bahi-tally.ps1").catch((e: Error) => setError(e.message))}>
              <Download className="size-3.5" /> bahi-tally.ps1
            </Button>
            <Input className="w-40" value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Key label" />
            <Button size="sm" onClick={create} disabled={!label.trim()}><KeyRound className="size-3.5" /> Create key</Button>
          </div>
        </Step>
        <Step n={3} title="Run it (PowerShell, in the folder with the script)">
          <pre className="mt-2 overflow-x-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">{command}</pre>
          <p className="mt-1 text-xs">It imports masters then transactions and prints what Tally created, altered or rejected. Add <code>-NoOpenings</code> after the first run. Schedule it in Task Scheduler for a daily sync.</p>
        </Step>
      </ol>
      <ErrorNote message={error} />
      {!!data?.length && (
        <div className="mt-4">
          <p className="mb-1 text-xs font-medium text-slate-600">Active keys (each only reads this business's Tally export)</p>
          <Table>
            <tbody>
              {data.map((k) => (
                <tr key={k.id}>
                  <td className="font-medium text-slate-900">{k.label}<span className="ml-2 font-mono text-xs text-slate-400">{k.prefix}…</span></td>
                  <td className="text-xs text-slate-500">by {k.created_by} · {k.last_used_at ? `last used ${fmtDate(k.last_used_at)}` : "never used"}</td>
                  <td className="text-right">
                    <button className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label="Revoke" onClick={() => revoke(k)}><Trash2 className="size-4" /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
      <Modal open={!!fresh} onClose={() => { setFresh(null); setCopied(false); }} title="Your sync key" footer={<Button onClick={() => { setFresh(null); setCopied(false); }}>Done</Button>}>
        <p className="text-sm text-slate-600">Copy it now; it isn't shown again. Anyone with it can read this business's books, so keep it on the Tally PC only.</p>
        <pre className="mt-3 overflow-x-auto rounded-lg bg-slate-50 p-3 font-mono text-sm">{fresh}</pre>
        <Button size="sm" variant="secondary" className="mt-3" onClick={() => { navigator.clipboard?.writeText(command); setCopied(true); }}>
          {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />} {copied ? "Copied" : "Copy the full command"}
        </Button>
      </Modal>
    </Card>
  );
}

export default function Tally() {
  const { can } = useAuth();
  const canEdit = can("accounting", "write");
  return (
    <>
      <PageHeader title="Tally" subtitle="Move your books into TallyPrime: download files to import, or push them with the connector" />
      <div className="space-y-5">
        <Export />
        {canEdit && <Connector />}
        <Ledgers canEdit={canEdit} />
      </div>
    </>
  );
}
