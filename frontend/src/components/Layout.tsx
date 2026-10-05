import {
  BarChart3, Building2, FileCheck2, FileText, History, Landmark, LayoutDashboard, LogOut, Menu, Package, Plus, Receipt, Settings, ShoppingCart, Undo2, UserCog, Users, Lock, Wallet, X, ClipboardList, Briefcase, ArrowRightLeft, MailWarning, TrendingUp, Scale,
} from "lucide-react";
import { useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useFetch } from "../lib/hooks";
import { fmtDate } from "../lib/format";
import type { Area } from "../lib/types";
import ErrorBoundary from "./ErrorBoundary";
import Logo from "./Logo";
import { cx } from "./ui";
import Shortcuts from "./Shortcuts";
import { comboLabel, VOUCHER_KEYS } from "../lib/shortcuts";

type NavItem = { to: string; label: string; icon: typeof FileText; end?: boolean; area?: Area; clients?: boolean; tab?: string };

// The P&L and balance sheet are tabs of the Reports page with their own sidebar entries, so which entry is
// highlighted depends on the ?tab= too, not just the path.
const SHORTCUT_TABS = ["pnl", "bs"];

// Grouped like a ledger book: day-to-day billing first, then the books, then admin.
const NAV: { heading?: string; items: NavItem[] }[] = [
  { items: [
    { to: "/app/clients", label: "Clients", icon: Briefcase, clients: true },
    { to: "/app", label: "Dashboard", icon: LayoutDashboard, end: true },
    { to: "/app/parties", label: "Parties", icon: Users, area: "masters" },
    { to: "/app/items", label: "Items", icon: Package, area: "masters" },
  ] },
  { heading: "Sales", items: [
    { to: "/app/sales", label: "Sale Invoices", icon: FileText, area: "sales" },
    { to: "/app/credit-notes", label: "Credit Notes", icon: Undo2, area: "sales" },
    { to: "/app/estimates", label: "Estimates", icon: ClipboardList, area: "sales" },
  ] },
  { heading: "Purchases", items: [
    { to: "/app/purchases", label: "Purchase Bills", icon: ShoppingCart, area: "purchases" },
    { to: "/app/debit-notes", label: "Debit Notes", icon: Undo2, area: "purchases" },
    { to: "/app/expenses", label: "Expenses", icon: Receipt, area: "expenses" },
  ] },
  { heading: "Money & books", items: [
    { to: "/app/payments", label: "Payments", icon: Wallet, area: "payments" },
    { to: "/app/banking", label: "Banking", icon: Building2, area: "banking" },
    { to: "/app/accounts", label: "Accounts", icon: Landmark, area: "accounting" },
    { to: "/app/gst", label: "GST Returns", icon: FileCheck2, area: "gst" },
    { to: "/app/reports?tab=pnl", label: "Profit & Loss", icon: TrendingUp, area: "reports", tab: "pnl" },
    { to: "/app/reports?tab=bs", label: "Balance Sheet", icon: Scale, area: "reports", tab: "bs" },
    { to: "/app/reports", label: "Reports", icon: BarChart3, area: "reports" },
    { to: "/app/tally", label: "Tally", icon: ArrowRightLeft, area: "reports" },
  ] },
  { heading: "Admin", items: [
    { to: "/app/team", label: "Team", icon: UserCog, area: "team" },
    { to: "/app/audit", label: "Audit Log", icon: History, area: "audit" },
    { to: "/app/settings", label: "Settings", icon: Settings, area: "settings" },
  ] },
];

/** Until the address is confirmed, a forgotten password can't be recovered safely, so ask once per session. */
function VerifyBanner() {
  const [hidden, setHidden] = useState(() => { try { return sessionStorage.getItem("bahi_verify_hidden") === "1"; } catch { return false; } });
  const [status, setStatus] = useState<string | null>(null);
  const { data: options } = useFetch(() => api<{ email: boolean }>("/auth/options"));
  if (hidden || !options?.email) return null;
  const resend = async () => {
    setStatus("Sending…");
    try {
      await api("/auth/verify-email/resend", { method: "POST" });
      setStatus("Sent. Check your inbox (and spam).");
    } catch (e) {
      setStatus((e as Error).message);
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-900 lg:px-8">
      <MailWarning className="size-4 shrink-0" />
      <span>Please confirm your email address using the link we sent you, so you can reset your password if you ever forget it.</span>
      {status ? <span className="font-medium">{status}</span> : <button className="font-medium underline" onClick={resend}>Resend email</button>}
      <button className="ml-auto text-amber-700 hover:text-amber-900" aria-label="Hide" onClick={() => { try { sessionStorage.setItem("bahi_verify_hidden", "1"); } catch { /* storage blocked */ } setHidden(true); }}>
        <X className="size-4" />
      </button>
    </div>
  );
}

export default function Layout() {
  const { user, business, me, can, logout, switchBusiness } = useAuth();
  const [open, setOpen] = useState(false);
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  // Clients is a chartered accountant's page: only shown to someone who is the CA on some business.
  const isCa = !!me?.businesses.some((b) => b.role === "ca");
  const nav = NAV.map((g) => ({ ...g, items: g.items.filter((i) => (!i.area || can(i.area)) && (!i.clients || isCa)) })).filter((g) => g.items.length);

  const sidebar = (
    <nav className="flex h-full flex-col bg-slate-900 text-slate-300">
      <div className="flex h-16 items-center justify-between px-5">
        <Logo to="/app" light />
        <button className="lg:hidden text-slate-400" onClick={() => setOpen(false)} aria-label="Close menu">
          <X className="size-5" />
        </button>
      </div>
      <div className="mx-3 mb-3 rounded-lg bg-slate-800/70 px-3 py-2.5">
        {me && me.businesses.length > 1 ? (
          <select
            aria-label="Switch business"
            className="-ml-1 w-full truncate rounded bg-transparent text-sm font-medium text-white focus:outline-none focus:ring-1 focus:ring-slate-500"
            value={business?.id}
            onChange={async (e) => { await switchBusiness(Number(e.target.value)); setOpen(false); navigate("/app"); }}
          >
            {me.businesses.map((b) => <option key={b.id} value={b.id} className="text-slate-900">{b.name}</option>)}
          </select>
        ) : (
          <p className="truncate text-sm font-medium text-white">{business?.name}</p>
        )}
        <p className="truncate text-xs text-slate-400">{me?.role_label}{business?.gstin ? ` · ${business.gstin}` : ""}</p>
        {business?.lock_date && (
          <p className="mt-1 flex items-center gap-1 text-[11px] text-amber-300"><Lock className="size-3" /> Locked up to {fmtDate(business.lock_date)}</p>
        )}
      </div>
      <div className="flex-1 space-y-0.5 overflow-y-auto px-3">
        {nav.map((group, gi) => (
          <div key={gi} className={gi ? "pt-3" : ""}>
            {group.heading && <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{group.heading}</p>}
            {group.items.map(({ to, label, icon: Icon, end, tab }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={() => setOpen(false)}
                className={({ isActive }) => {
                  const reportTab = new URLSearchParams(search).get("tab") ?? "pnl";
                  const active = tab
                    ? isActive && reportTab === tab
                    : isActive && !(to === "/app/reports" && SHORTCUT_TABS.includes(reportTab));
                  return cx(
                    "flex items-center gap-3 rounded-lg px-3 py-1.5 text-sm transition-colors",
                    active ? "bg-brand-700 text-white" : "hover:bg-slate-800 hover:text-white",
                  );
                }}
              >
                <Icon className="size-4" />
                {label}
              </NavLink>
            ))}
          </div>
        ))}
      </div>
      <div className="border-t border-slate-800 p-3">
        <div className="flex items-center justify-between gap-2 px-2">
          <div className="min-w-0">
            <p className="truncate text-sm text-white">{user?.name}</p>
            <p className="truncate text-xs text-slate-400">{user?.email}</p>
          </div>
          <button onClick={logout} className="rounded-md p-2 text-slate-400 hover:bg-slate-800 hover:text-white" title="Log out" aria-label="Log out">
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </nav>
  );

  const isForm = /\/(new|edit)$/.test(pathname);

  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="no-print fixed inset-y-0 left-0 z-40 hidden w-60 lg:block">{sidebar}</aside>
      {open && (
        <div className="no-print fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64">{sidebar}</aside>
        </div>
      )}
      <header className="no-print sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur lg:px-8">
        <button className="lg:hidden text-slate-600" onClick={() => setOpen(true)} aria-label="Open menu">
          <Menu className="size-5" />
        </button>
        <div className="flex-1" />
        <Shortcuts />
        {!isForm && (
          <>
            {can("purchases", "write") && <Link to="/app/purchases/new" className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-slate-300 px-3.5 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <Plus className="size-4" /> Add Purchase <kbd className="ml-0.5 hidden font-mono text-[10px] text-slate-400 lg:inline">{comboLabel(VOUCHER_KEYS[1].combos[0])}</kbd>
            </Link>}
            {can("sales", "write") && <Link to="/app/sales/new" className="inline-flex items-center gap-1.5 rounded-full bg-brand-700 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-brand-800">
              <Plus className="size-4" /> Add Sale <kbd className="ml-0.5 hidden font-mono text-[10px] text-brand-200 lg:inline">{comboLabel(VOUCHER_KEYS[0].combos[0])}</kbd>
            </Link>}
          </>
        )}
      </header>
      {user && !user.email_verified && <VerifyBanner />}
      <main className="mx-auto max-w-7xl px-4 py-6 lg:px-8">
        {/* Re-mount pages when the business changes so nothing shows the previous business's data. */}
        {/* A crash on one page shows a message there, and moving to another page clears it. */}
        <ErrorBoundary key={pathname}>
          <Outlet key={business?.id} />
        </ErrorBoundary>
      </main>
    </div>
  );
}
