import { CheckCheck, ListChecks, X } from "lucide-react";
import { useCallback, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { Button } from "./ui";

/** Which rows are ticked. Kept by id, so it survives filtering: search, select all, refine, act. */
export function useSelection() {
  const [set, setSet] = useState<Set<number>>(new Set());
  const toggle = useCallback((id: number) => setSet((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id);
    else n.add(id);
    return n;
  }), []);
  /** Select every id given (e.g. all search matches), or unselect them if they're all selected already. */
  const toggleAll = useCallback((ids: number[]) => setSet((s) => {
    const all = ids.length > 0 && ids.every((i) => s.has(i));
    const n = new Set(s);
    for (const i of ids) {
      if (all) n.delete(i);
      else n.add(i);
    }
    return n;
  }), []);
  const clear = useCallback(() => setSet(new Set()), []);
  return { ids: [...set], count: set.size, has: (id: number) => set.has(id), toggle, toggleAll, clear };
}
export type Selection = ReturnType<typeof useSelection>;

interface BulkResult { done: number; results: { id: number; ok: boolean; error?: string }[] }

/** Runs a bulk endpoint and turns its per-row results into one message ("2 not done: ... "). */
export function useBulk(sel: Selection, onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (path: string, body: object, verb: string) => {
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const res = await api<BulkResult>(path, { body: { ids: sel.ids, ...body } });
      const failed = res.results.filter((r) => !r.ok);
      setNotice(`${verb} ${res.done} of ${res.results.length}.`);
      if (failed.length) {
        const byReason = new Map<string, number>();
        for (const f of failed) byReason.set(f.error ?? "Failed", (byReason.get(f.error ?? "Failed") ?? 0) + 1);
        setError(`${failed.length} not done: ${[...byReason].map(([why, n]) => (n > 1 ? `${why} (×${n})` : why)).join(" · ")}`);
      }
      sel.clear();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      onDone();
    }
  };
  return { busy, notice, error, run, dismiss: () => { setNotice(null); setError(null); } };
}
export type Bulk = ReturnType<typeof useBulk>;

export function RowCheck({ sel, id }: { sel: Selection; id: number }) {
  return (
    <td className="w-8 pr-0!" onClick={(e) => e.stopPropagation()}>
      <input type="checkbox" className="size-4 accent-brand-700" checked={sel.has(id)} onChange={() => sel.toggle(id)} aria-label="Select row" />
    </td>
  );
}

/**
 * "Select all N matching" plus, once something is ticked, a bar for acting on all of it.
 * `ids` are the rows currently shown (after search/filters); `children` are the page's bulk actions.
 */
export function BulkPanel({ sel, bulk, ids, filtered, noun, children }: {
  sel: Selection; bulk: Bulk; ids: number[]; filtered: boolean; noun: string; children: ReactNode;
}) {
  const allSelected = ids.length > 0 && ids.every((i) => sel.has(i));
  return (
    <div className="space-y-2 border-b border-slate-200 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" disabled={!ids.length} onClick={() => sel.toggleAll(ids)}>
          <CheckCheck className="size-3.5" /> {allSelected ? "Unselect" : "Select"} all {ids.length}{filtered ? " matching" : ""}
        </Button>
        {!sel.count && <span className="text-xs text-slate-400">Search or filter, select all, then act on every {noun} at once.</span>}
      </div>
      {sel.count > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-brand-200 bg-brand-50 p-2.5 text-sm">
          <span className="flex items-center gap-1.5 font-medium text-brand-900"><ListChecks className="size-4" /> {sel.count} selected</span>
          {children}
          <button className="ml-auto text-xs text-slate-500 hover:text-slate-800" onClick={sel.clear}>Clear selection</button>
        </div>
      )}
      {(bulk.notice || bulk.error) && (
        <div className="flex items-start justify-between gap-3 text-sm">
          <div>
            {bulk.notice && <p className="text-emerald-700">{bulk.notice}</p>}
            {bulk.error && <p className="text-red-600">{bulk.error}</p>}
          </div>
          <button onClick={bulk.dismiss} className="text-slate-400 hover:text-slate-700" aria-label="Dismiss"><X className="size-4" /></button>
        </div>
      )}
    </div>
  );
}

/** A labelled select + Apply, for "change X on all selected". */
export function ApplyField({ label, children, onApply, disabled, busy }: {
  label: string; children: ReactNode; onApply: () => void; disabled: boolean; busy: boolean;
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="text-slate-500">{label}</span>
      {children}
      <Button size="sm" variant="secondary" onClick={onApply} disabled={disabled || busy}>Apply</Button>
    </span>
  );
}

export const divider = <span className="mx-1 h-5 w-px bg-brand-200" />;
