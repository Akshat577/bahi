import { CornerDownLeft, Keyboard, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { matchesSearch } from "../lib/search";
import {
  comboLabel, GOTO_COMBOS, GOTO_PAGES, HELP_COMBOS, isLetterCombo, matches, PAGE_ACTION_COMBOS, runPageAction, VOUCHER_KEYS,
  type Combo, type GlobalShortcut,
} from "../lib/shortcuts";
import { cx, Modal } from "./ui";

function Kbd({ combo }: { combo: Combo }) {
  return <kbd className="rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">{comboLabel(combo)}</kbd>;
}

export function Keys({ combos }: { combos: Combo[] }) {
  return <span className="inline-flex flex-wrap gap-1">{combos.map((c, i) => <Kbd key={i} combo={c} />)}</span>;
}

function isTyping(el: Element | null) {
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (el as HTMLElement).isContentEditable;
}

/** One listener for the whole app. Mounted once, in the layout. */
export default function Shortcuts() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { can } = useAuth();
  const [palette, setPalette] = useState(false);
  const [help, setHelp] = useState(false);

  const allowed = (s: GlobalShortcut) => !s.area || can(s.area, s.level ?? "read");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing) return;
      const dialog = document.querySelector('[role="dialog"]');
      // Inside an open form dialog, Ctrl+A / Ctrl+S accept it, as in Tally. Everything else is the dialog's.
      if (dialog) {
        // Voucher keys do nothing over a dialog, but mustn't fall through to the browser (Ctrl+S, Ctrl+P).
        if (VOUCHER_KEYS.some((s) => matches(e, s.combos))) {
          e.preventDefault();
          return;
        }
        if (matches(e, PAGE_ACTION_COMBOS.save)) {
          const form = dialog.querySelector("form");
          if (form) {
            e.preventDefault();
            form.requestSubmit();
          }
        }
        return;
      }
      if (matches(e, GOTO_COMBOS)) return void (e.preventDefault(), setPalette(true));
      if (matches(e, HELP_COMBOS) || (e.key === "?" && !isTyping(document.activeElement))) return void (e.preventDefault(), setHelp(true));
      const voucher = VOUCHER_KEYS.find((s) => matches(e, s.combos));
      if (voucher) {
        e.preventDefault(); // otherwise the browser saves (Ctrl+S), prints (Ctrl+P) or reloads (F5)
        if (!allowed(voucher)) return;
        // Leaving a half-filled invoice by accident would lose it, so ask first.
        if (/\/(new|edit)$/.test(pathname) && !confirm("Leave this form? Anything not saved will be lost.")) return;
        navigate(voucher.to);
        return;
      }
      for (const action of ["save", "create", "print"] as const) {
        if (matches(e, PAGE_ACTION_COMBOS[action])) {
          // Ctrl+A only means "accept" where a page offers saving; elsewhere it still selects all.
          if (runPageAction(action)) e.preventDefault();
          return;
        }
      }
      if (isTyping(document.activeElement)) {
        if (e.key === "Escape") (document.activeElement as HTMLElement).blur();
        return;
      }
      if (e.key === "/") {
        const search = document.querySelector<HTMLInputElement>('main input[placeholder^="Search"]');
        if (search) {
          e.preventDefault();
          search.focus();
        }
        return;
      }
      if (e.key === "Escape" && pathname !== "/app") {
        // Esc goes back, like quitting a screen in Tally. On a form, ask first: unsaved work would be lost.
        if (/\/(new|edit)$/.test(pathname) && !confirm("Leave this form? Anything not saved will be lost.")) return;
        navigate(-1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname, navigate, can]);

  return (
    <>
      <button type="button" onClick={() => setHelp(true)} className="hidden items-center gap-1.5 rounded-full border border-slate-200 px-2.5 py-1 text-xs text-slate-500 hover:bg-slate-50 sm:inline-flex" title="Keyboard shortcuts">
        <Keyboard className="size-3.5" /> <span>Go to</span> <Kbd combo={GOTO_COMBOS[0]} />
      </button>
      {palette && createPortal(<GoTo onClose={() => setPalette(false)} entries={[...VOUCHER_KEYS, ...GOTO_PAGES].filter(allowed)} go={(to) => { setPalette(false); navigate(to); }} />, document.body)}
      <Modal open={help} onClose={() => setHelp(false)} title="Keyboard shortcuts" wide>
        <ShortcutHelp vouchers={VOUCHER_KEYS.filter(allowed)} />
      </Modal>
    </>
  );
}

/** Tally's Alt+G: type a few letters of any screen or voucher, Enter to open it. */
function GoTo({ entries, go, onClose }: { entries: GlobalShortcut[]; go: (to: string) => void; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const list = useMemo(() => entries.filter((e) => matchesSearch(q, e.label)), [entries, q]);
  const listRef = useRef<HTMLUListElement>(null);
  useEffect(() => setActive(0), [q]);
  useEffect(() => { listRef.current?.children[active]?.scrollIntoView({ block: "nearest" }); }, [active]);

  return (
    <div className="no-print fixed inset-0 z-50 flex items-start justify-center bg-slate-900/40 p-4 pt-[12vh]" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Go to" className="w-full max-w-lg overflow-hidden rounded-xl bg-white shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-slate-200 px-4">
          <Search className="size-4 text-slate-400" />
          <input
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Go to: sales, day book, GST, party…"
            className="h-12 w-full bg-transparent text-sm outline-none"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, list.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
              else if (e.key === "Enter" && list[active]) { e.preventDefault(); go(list[active].to); }
              else if (e.key === "Escape") { e.preventDefault(); onClose(); }
            }}
          />
        </div>
        <ul ref={listRef} className="max-h-80 overflow-y-auto py-1">
          {list.length === 0 && <li className="px-4 py-6 text-center text-sm text-slate-400">Nothing matches “{q}”</li>}
          {list.map((e, i) => (
            <li key={e.id}>
              <button type="button" onMouseEnter={() => setActive(i)} onClick={() => go(e.to)}
                className={cx("flex w-full items-center justify-between gap-3 px-4 py-2 text-left text-sm", i === active ? "bg-brand-50 text-brand-900" : "text-slate-700")}>
                <span>{e.label}</span>
                <span className="flex items-center gap-2">{e.combos.length > 0 && <Keys combos={e.combos} />}{i === active && <CornerDownLeft className="size-3.5 text-slate-400" />}</span>
              </button>
            </li>
          ))}
        </ul>
        <p className="border-t border-slate-100 px-4 py-2 text-[11px] text-slate-400">↑ ↓ to move · Enter to open · Esc to close</p>
      </div>
    </div>
  );
}

function ShortcutHelp({ vouchers }: { vouchers: GlobalShortcut[] }) {
  const kbd = (label: string) => <kbd className="rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">{label}</kbd>;
  const keys = (combos: Combo[]) => combos.length ? <Keys combos={combos} /> : <span className="text-slate-300">—</span>;
  const general: [string, Combo[] | string][] = [
    ["Go to any screen or report", GOTO_COMBOS.slice(0, 2)],
    ["Save the form or dialog", PAGE_ACTION_COMBOS.save],
    ["New on this screen (party, item, expense…)", PAGE_ACTION_COMBOS.create],
    ["Print the invoice", PAGE_ACTION_COMBOS.print],
    ["Search the list on screen", "/"],
    ["Go back (asks first on a form)", "Esc"],
    ["Show this list", HELP_COMBOS],
  ];
  return (
    <div className="grid gap-6 text-sm md:grid-cols-[1.15fr_1fr]">
      <div>
        <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Open a voucher: Ctrl + its first letter</h3>
        <table className="w-full">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-wide text-slate-400">
              <th className="py-1 font-medium" />
              <th className="py-1 text-right font-medium">Shortcut</th>
              <th className="py-1 pl-3 text-right font-medium">Tally key</th>
            </tr>
          </thead>
          <tbody>
            {vouchers.map((v) => (
              <tr key={v.id} className="border-t border-slate-100">
                <td className="py-1.5 pr-3 text-slate-700">{v.label}</td>
                <td className="py-1.5 text-right">{keys(v.combos.filter(isLetterCombo))}</td>
                <td className="py-1.5 pl-3 text-right">{keys(v.combos.filter((c) => !isLetterCombo(c)))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div>
        <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Anywhere</h3>
        <table className="w-full">
          <tbody>
            {general.map(([label, k]) => (
              <tr key={label} className="border-t border-slate-100 first:border-0">
                <td className="py-1.5 pr-3 text-slate-700">{label}</td>
                <td className="py-1.5 text-right">{typeof k === "string" ? kbd(k) : <Keys combos={k} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <ul className="mt-3 space-y-1 text-xs text-slate-500">
          <li>Ctrl+P opens a purchase bill, so print with the Print button or Alt+P.</li>
          <li>On a Mac: ⌘ works for Ctrl and Option for Alt; F-keys need the fn key.</li>
        </ul>
      </div>
    </div>
  );
}
